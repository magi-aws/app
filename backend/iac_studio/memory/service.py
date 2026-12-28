"""Explicit per-account preferences, shared by SQLite and PostgreSQL adapters."""

from contextlib import closing, contextmanager
import json
import re

from ..contracts import RequestError, normalize_input
from ..identity import current_actor

FIELDS = {
    "preferred_language",
    "preferred_regions",
    "communication_style",
    "project_context",
}


def validate_preferences(value):
    if not isinstance(value, dict) or set(value) - FIELDS:
        raise RequestError(
            400, "INVALID_MEMORY", "Use the supported memory preference fields."
        )
    result = dict(value)
    if "preferred_language" in value and (
        not isinstance(value["preferred_language"], str)
        or value["preferred_language"] not in {"en", "vi"}
    ):
        raise RequestError(400, "INVALID_MEMORY", "Choose English or Vietnamese.")
    if "communication_style" in value and (
        not isinstance(value["communication_style"], str)
        or value["communication_style"] not in {"concise", "detailed"}
    ):
        raise RequestError(400, "INVALID_MEMORY", "Choose concise or detailed replies.")
    if "preferred_regions" in value:
        regions = value["preferred_regions"]
        if (
            not isinstance(regions, list)
            or len(regions) > 4
            or any(
                not isinstance(item, str)
                or not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-\d", item)
                for item in regions
            )
            or len(set(regions)) != len(regions)
        ):
            raise RequestError(
                400, "INVALID_MEMORY", "Provide up to four distinct AWS region codes."
            )
    if "project_context" in value:
        if value["project_context"] == "":
            result.pop("project_context")
        else:
            result["project_context"] = normalize_input(value["project_context"], 8000)
    return result


class UserMemory:
    def __init__(self, conversations):
        self.conversations = conversations
        with self.connection() as db, db:
            if not getattr(conversations, "initialize_schema", True):
                db.execute("SELECT owner_id, version, payload FROM user_memory LIMIT 0")
                return
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS user_memory (
                owner_id TEXT PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL
            )""")

    @contextmanager
    def connection(self, owner="schema"):
        try:
            with closing(self.conversations.connect("memory:" + owner)) as db:
                yield db
        except RequestError:
            raise
        except Exception:
            raise RequestError(
                503,
                "MEMORY_UNAVAILABLE",
                "Saved preferences are temporarily unavailable.",
            ) from None

    @staticmethod
    def owner():
        # Even an admin sees only their own profile. No anonymous/shared-token profile.
        owner = current_actor.get().id
        if not owner:
            raise RequestError(
                401,
                "MEMORY_REQUIRES_ACCOUNT",
                "Sign in to save preferences across conversations.",
            )
        return owner

    @staticmethod
    def _read(db, owner):
        row = db.execute(
            "SELECT version,payload FROM user_memory WHERE owner_id=?", (owner,)
        ).fetchone()
        return (
            {"version": row[0], **json.loads(row[1])}
            if row
            else {"version": 0, "enabled": True, "preferences": {}}
        )

    def get(self):
        owner = self.owner()
        with self.connection(owner) as db:
            return self._read(db, owner)

    def for_context(self):
        if not current_actor.get().id:
            return {"available": False, "reason": "ACCOUNT_REQUIRED", "preferences": {}}
        try:
            profile = self.get()
            return {
                "available": True,
                "version": profile["version"],
                "enabled": profile["enabled"],
                "preferences": profile["preferences"] if profile["enabled"] else {},
            }
        except RequestError:
            return {
                "available": False,
                "reason": "MEMORY_UNAVAILABLE",
                "preferences": {},
            }

    def save(self, body):
        owner = self.owner()
        if (
            not isinstance(body, dict)
            or set(body) != {"expected_version", "enabled", "preferences"}
            or type(body["expected_version"]) is not int
            or body["expected_version"] < 0
            or type(body["enabled"]) is not bool
        ):
            raise RequestError(
                400,
                "INVALID_MEMORY",
                "Provide the current memory version, enabled flag and preferences.",
            )
        preferences = validate_preferences(body["preferences"])
        with self.connection(owner) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = self._read(db, owner)
            if previous["version"] != body["expected_version"]:
                raise RequestError(
                    409, "STALE_MEMORY", "Preferences changed. Reload before saving."
                )
            result = {
                "version": previous["version"] + 1,
                "enabled": body["enabled"],
                "preferences": preferences,
            }
            payload = json.dumps(
                {"enabled": result["enabled"], "preferences": preferences},
                ensure_ascii=False,
            )
            db.execute(
                """INSERT INTO user_memory(owner_id,version,payload) VALUES(?,?,?)
                ON CONFLICT(owner_id) DO UPDATE SET version=excluded.version,payload=excluded.payload""",
                (owner, result["version"], payload),
            )
            return result

    def clear(self, body):
        if not isinstance(body, dict) or set(body) != {"expected_version"}:
            raise RequestError(
                400, "INVALID_MEMORY", "Provide the current memory version."
            )
        # Keep an empty versioned tombstone so an old browser cannot resurrect deleted preferences.
        return self.save(
            {
                "expected_version": body["expected_version"],
                "enabled": False,
                "preferences": {},
            }
        )
