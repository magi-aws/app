"""Private feedback, shared announcements and per-owner read receipts."""

from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from ..assistant.repository import digest
from ..contracts import RequestError
from ..identity import current_actor


TABLES = {
    "support_feedback": """id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, type TEXT NOT NULL,
        message TEXT NOT NULL, conversation_id TEXT, status TEXT NOT NULL, reply TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL""",
    "support_notifications": """id TEXT PRIMARY KEY, recipient TEXT, title TEXT, message TEXT NOT NULL,
        feedback_id TEXT REFERENCES support_feedback(id), created_at TEXT NOT NULL, withdrawn_at TEXT""",
    "support_reads": """notification_id TEXT REFERENCES support_notifications(id),
        owner_id TEXT NOT NULL, PRIMARY KEY(notification_id, owner_id)""",
    "support_commands": """scope TEXT NOT NULL, command_key TEXT NOT NULL, request_hash TEXT NOT NULL,
        result_id TEXT NOT NULL, PRIMARY KEY(scope, command_key)""",
}
TYPES = ("problem", "idea", "question")
STATUSES = ("new", "answered", "closed")
VISIBLE = """n.withdrawn_at IS NULL AND
    (n.recipient=? OR (n.recipient IS NULL AND n.created_at>=?))"""


def owner():
    # Verified actors have UUIDs. NULL recipients are reserved for broadcasts.
    return current_actor.get().id or "local"


def visibility():
    return owner(), (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()


def invalid():
    raise RequestError(400, "INVALID_SUPPORT_REQUEST", "Check the fields and message length.")


def field(body, name, maximum):
    value = body.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or "\0" in value:
        invalid()
    return value.strip()


def page(db, query, args, limit, offset):
    if not 1 <= limit <= 50 or not 0 <= offset <= 2**31 - 1:
        invalid()
    cursor = db.execute(query + " LIMIT ? OFFSET ?", (*args, limit + 1, offset))
    names = [column[0] for column in cursor.description]
    rows = cursor.fetchall()
    return {"items": [dict(zip(names, row)) for row in rows[:limit]], "more": len(rows) > limit}


class Support:
    def __init__(self, repository):
        self.repository = repository
        initialize = getattr(repository, "initialize_schema", True)
        with self.connection("schema" if initialize else None) as db:
            for table, columns in TABLES.items():
                if initialize:
                    db.execute(f"CREATE TABLE IF NOT EXISTS {table} ({columns})")
                else:
                    db.execute(f"SELECT * FROM {table} LIMIT 0")
            if initialize:
                db.execute("CREATE INDEX IF NOT EXISTS feedback_owner_time ON support_feedback(owner_id,created_at)")
                db.execute("CREATE INDEX IF NOT EXISTS notifications_recipient_time ON support_notifications(recipient,created_at)")

    @contextmanager
    def connection(self, lock=None):
        try:
            with closing(self.repository.connect("support:" + (lock or "read"))) as db, db:
                if lock:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        except RequestError:
            raise
        except Exception:
            raise RequestError(503, "SUPPORT_UNAVAILABLE", "Support is temporarily unavailable.") from None

    def create(self, body, key, *, action="feedback", feedback_id=None):
        scope = action + ":" + owner()
        key = digest(key) if key else None
        fingerprint = digest([feedback_id, body])
        with self.connection(scope) as db:
            if key:
                row = db.execute("SELECT request_hash,result_id FROM support_commands WHERE scope=? AND command_key=?",
                                 (scope, key)).fetchone()
                if row:
                    if row[0] != fingerprint:
                        raise RequestError(409, "IDEMPOTENCY_CONFLICT", "This key was used for another message.")
                    return {"id": row[1]}
            identifier = uuid4().hex
            now = datetime.now(timezone.utc)
            if action == "feedback":
                self._submit(db, identifier, body, now)
            else:
                self._notify(db, identifier, body, feedback_id, now.isoformat())
            if key:
                db.execute("INSERT INTO support_commands VALUES(?,?,?,?)", (scope, key, fingerprint, identifier))
            return {"id": identifier}

    @staticmethod
    def _submit(db, identifier, body, now):
        if body.keys() - {"type", "message", "conversation_id"} or body.get("type") not in TYPES:
            invalid()
        message = field(body, "message", 2000)
        conversation = body.get("conversation_id")
        if conversation is not None:
            conversation = field(body, "conversation_id", 32)
            actor = current_actor.get().id
            if not db.execute("""SELECT 1 FROM assistant_conversations WHERE id=? AND
                    (owner_id=? OR (owner_id IS NULL AND CAST(? AS TEXT) IS NULL))""",
                    (conversation, actor, actor)).fetchone():
                raise RequestError(404, "CONVERSATION_NOT_FOUND", "Conversation is unavailable.")
        count = db.execute("SELECT count(*) FROM support_feedback WHERE owner_id=? AND created_at>?",
                           (owner(), (now - timedelta(hours=1)).isoformat())).fetchone()[0]
        if count >= 5:
            raise RequestError(429, "FEEDBACK_LIMIT", "You can send up to five messages per hour.")
        db.execute("""INSERT INTO support_feedback
            (id,owner_id,type,message,conversation_id,status,created_at,updated_at)
            VALUES(?,?,?,?,?,'new',?,?)""",
            (identifier, owner(), body["type"], message, conversation, now.isoformat(), now.isoformat()))

    @staticmethod
    def _notify(db, identifier, body, feedback_id, now):
        if feedback_id is not None:
            if set(body) != {"message"}:
                invalid()
            message = field(body, "message", 2000)
            row = db.execute("""UPDATE support_feedback SET reply=?,status='answered',updated_at=?
                WHERE id=? RETURNING owner_id""", (message, now, feedback_id)).fetchone()
            if not row:
                raise RequestError(404, "FEEDBACK_NOT_FOUND", "Feedback is unavailable.")
            recipient, title = row[0], None
        else:
            if set(body) != {"message", "title", "recipient"}:
                invalid()
            message, title = field(body, "message", 1000), field(body, "title", 120)
            recipient = body["recipient"]
            if recipient is not None:
                recipient = field(body, "recipient", 128)
                if not db.execute("SELECT 1 FROM support_feedback WHERE owner_id=? LIMIT 1", (recipient,)).fetchone():
                    invalid()
        db.execute("""INSERT INTO support_notifications(id,recipient,title,message,feedback_id,created_at)
            VALUES(?,?,?,?,?,?)""", (identifier, recipient, title, message, feedback_id, now))

    def feedback(self, limit, offset, *, admin=False, status=None, kind=None):
        conditions, args = ["1=1"], []
        if not admin:
            conditions.append("owner_id=?")
            args.append(owner())
        for column, value, choices in (("status", status, STATUSES), ("type", kind, TYPES)):
            if value is not None:
                if value not in choices:
                    invalid()
                conditions.append(column + "=?")
                args.append(value)
        with self.connection() as db:
            return page(db, "SELECT * FROM support_feedback WHERE " + " AND ".join(conditions)
                        + " ORDER BY created_at DESC,id DESC", args, limit, offset)

    def recipients(self, limit, offset):
        with self.connection() as db:
            return page(db, """SELECT owner_id FROM support_feedback GROUP BY owner_id
                ORDER BY max(created_at) DESC,owner_id""", (), limit, offset)

    def close(self, identifier, closed):
        with self.connection("status:" + identifier) as db:
            if not db.execute("""UPDATE support_feedback SET status=CASE WHEN ? THEN 'closed'
                    WHEN reply IS NULL THEN 'new' ELSE 'answered' END, updated_at=? WHERE id=?""",
                    (closed, datetime.now(timezone.utc).isoformat(), identifier)).rowcount:
                raise RequestError(404, "FEEDBACK_NOT_FOUND", "Feedback is unavailable.")
            return {"id": identifier}

    def notifications(self, limit, offset):
        args = (owner(), *visibility())
        source = """ FROM support_notifications n LEFT JOIN support_reads r
            ON r.notification_id=n.id AND r.owner_id=? WHERE """ + VISIBLE
        with self.connection() as db:
            result = page(db, """SELECT n.id,n.title,n.message,n.feedback_id,n.created_at,
                r.owner_id IS NOT NULL AS is_read""" + source + " ORDER BY n.created_at DESC,n.id DESC",
                args, limit, offset)
            result["unread"] = db.execute("SELECT count(*)" + source + " AND r.owner_id IS NULL", args).fetchone()[0]
            for item in result["items"]:
                item["is_read"] = bool(item["is_read"])
            return result

    def read(self, identifier=None):
        where, args = VISIBLE, visibility()
        if identifier is not None:
            where += " AND n.id=?"
            args += (identifier,)
        with self.connection("read:" + owner()) as db:
            if identifier is not None and not db.execute(
                    "SELECT 1 FROM support_notifications n WHERE " + where, args).fetchone():
                raise RequestError(404, "NOTIFICATION_NOT_FOUND", "Notification is unavailable.")
            db.execute("""INSERT INTO support_reads(notification_id,owner_id)
                SELECT n.id,? FROM support_notifications n WHERE """ + where +
                " ON CONFLICT DO NOTHING", (owner(), *args))
            return {"ok": True}

    def sent(self, limit, offset):
        with self.connection() as db:
            return page(db, """SELECT n.*, (SELECT count(*) FROM support_reads r
                WHERE r.notification_id=n.id) AS read_count FROM support_notifications n
                WHERE feedback_id IS NULL ORDER BY created_at DESC,id DESC""", (), limit, offset)

    def withdraw(self, identifier):
        with self.connection("withdraw:" + identifier) as db:
            if not db.execute("""UPDATE support_notifications SET withdrawn_at=?
                WHERE id=? AND feedback_id IS NULL AND withdrawn_at IS NULL""",
                (datetime.now(timezone.utc).isoformat(), identifier)).rowcount:
                raise RequestError(404, "NOTIFICATION_NOT_FOUND", "Notification is unavailable.")
            return {"id": identifier}
