"""PostgreSQL persistence for the shared conversation use cases.

Only adapter-owned SQL uses PostgreSQL JSON operators. The trusted parameterized
statements in the base repository use qmark placeholders; the driver bridge binds
those as psycopg parameters. No user values are interpolated into SQL.
"""

from contextlib import closing
import hashlib
import json

from ..contracts import RequestError
from ..identity import current_actor
from .repository import ConversationRepository


class Connection:
    def __init__(self, connection, lock_key=None):
        self.connection, self.lock_key = connection, lock_key
        self.transaction = None

    def __enter__(self):
        self.transaction = self.connection.transaction()
        self.transaction.__enter__()
        return self

    def __exit__(self, kind, value, traceback):
        return self.transaction.__exit__(kind, value, traceback)

    def close(self):
        self.connection.close()

    def execute(self, query, parameters=()):
        if query == "BEGIN IMMEDIATE":
            # Serialize only the same command/conversation, including across processes.
            # The surrounding transaction has already begun via psycopg.transaction().
            key = int.from_bytes(
                hashlib.sha256(self.lock_key.encode()).digest()[:8], "big", signed=True
            )
            return self.connection.execute("SELECT pg_advisory_xact_lock(%s)", (key,))
        return self.connection.execute(query.replace("?", "%s"), parameters)


class PostgresConversationRepository(ConversationRepository):
    storage_label = "PostgreSQL"

    def __init__(self, dsn, *, initialize_schema=True, require_tls=False):
        try:
            import psycopg
        except ImportError:
            raise ValueError(
                "PostgreSQL requires the backend postgres extra."
            ) from None
        if require_tls:
            try:
                options = psycopg.conninfo.conninfo_to_dict(dsn)
            except psycopg.Error:
                raise ValueError("Invalid PostgreSQL connection settings.") from None
            if (options.get("sslmode") != "verify-full" or not options.get("sslrootcert")
                    or not options.get("host") or "/" in options["host"]
                    or not options.get("user") or options["user"] in {"magiadmin", "postgres"}):
                raise ValueError("A dedicated PostgreSQL role, DNS host and verified TLS are required.")
        self.initialize_schema = initialize_schema
        self.driver, self.dsn = psycopg, dsn
        with closing(self.connect()) as db, db:
            if not self.initialize_schema:
                db.execute("SELECT id, version, payload, owner_id FROM assistant_conversations LIMIT 0")
                db.execute("SELECT scope, key, request_hash, conversation_id, response FROM assistant_commands LIMIT 0")
                return
            # Transactional, idempotent schema setup; does not touch existing SQLite data.
            db.execute("SELECT pg_advisory_xact_lock(%s)", (728164230,))
            db.execute("""CREATE TABLE IF NOT EXISTS assistant_conversations (
                sequence BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
                id TEXT PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL, owner_id TEXT
            )""")
            db.execute(
                "CREATE INDEX IF NOT EXISTS assistant_owner ON assistant_conversations(owner_id)"
            )
            db.execute("""CREATE TABLE IF NOT EXISTS assistant_commands (
                scope TEXT NOT NULL, key TEXT NOT NULL, request_hash TEXT NOT NULL,
                conversation_id TEXT NOT NULL REFERENCES assistant_conversations(id), response TEXT,
                PRIMARY KEY(scope,key)
            )""")

    def connect(self, lock_key="conversation-write"):
        try:
            connection = self.driver.connect(
                self.dsn, connect_timeout=5, autocommit=True
            )
            return Connection(connection, lock_key)
        except self.driver.Error:
            raise RequestError(
                503, "STORAGE_UNAVAILABLE", "Conversation storage is unavailable."
            ) from None

    def check_health(self):
        try:
            with closing(self.connect()) as db:
                db.execute(
                    "SELECT version FROM assistant_conversations LIMIT 1"
                ).fetchone()
        except (self.driver.Error, RequestError):
            raise OSError("Conversation storage is unavailable.") from None

    def list_owned(self):
        with closing(self.connect()) as db:
            rows = db.execute(
                """SELECT id,payload FROM assistant_conversations
                WHERE owner_id IS NOT DISTINCT FROM ? ORDER BY sequence DESC LIMIT 20""",
                (current_actor.get().id,),
            ).fetchall()
        return self._history_entries(rows)

    def authorize_engine(self, kind, identifier):
        actor = current_actor.get()
        if not actor.id or actor.role == "admin":
            return
        with closing(self.connect()) as db:
            if kind == "runs":
                row = db.execute(
                    """SELECT 1 FROM assistant_conversations AS conversation
                    WHERE owner_id=? AND EXISTS (
                        SELECT 1 FROM jsonb_array_elements_text(conversation.payload::jsonb -> 'runs') AS run(value)
                        WHERE value=?
                    ) LIMIT 1""",
                    (actor.id, identifier),
                ).fetchone()
            elif kind == "projects":
                row = db.execute(
                    """SELECT 1 FROM assistant_conversations WHERE owner_id=?
                    AND payload::jsonb #>> '{project,project_id}'=? LIMIT 1""",
                    (actor.id, identifier),
                ).fetchone()
            else:
                row = None
        if not row:
            raise RequestError(404, "RESOURCE_NOT_FOUND", "Resource is unavailable.")

    def activity_overview(self, limit=40):
        with closing(self.connect()) as db, db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            conversations = db.execute(
                "SELECT count(*) FROM assistant_conversations"
            ).fetchone()[0]
            totals = db.execute("""SELECT count(*),
                coalesce(sum(CASE WHEN event->>'error_code' IS NOT NULL THEN 1 ELSE 0 END),0),
                avg((event->>'elapsed_ms')::double precision)
                FROM assistant_conversations,
                jsonb_array_elements(payload::jsonb->'routes') AS event""").fetchone()
            rows = db.execute(
                """SELECT saved.id,event.value::text
                FROM assistant_conversations AS saved,
                jsonb_array_elements(saved.payload::jsonb->'routes') WITH ORDINALITY AS event(value,position)
                ORDER BY event.value->>'at' DESC,event.position DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        allowed = (
            "at",
            "action",
            "source",
            "elapsed_ms",
            "run_id",
            "trace_id",
            "error_code",
            "warning_code",
        )
        events = [
            {
                "conversation_id": identifier,
                **{
                    key: value
                    for key, value in json.loads(route).items()
                    if key in allowed
                },
            }
            for identifier, route in rows
        ]
        return {
            "summary": {
                "conversations": conversations,
                "decisions": totals[0],
                "errors": totals[1],
                "average_route_ms": round(totals[2], 2)
                if totals[2] is not None
                else None,
            },
            "events": events,
        }
