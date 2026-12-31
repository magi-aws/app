"""Exercise both ASGI apps with the same support contract on each adapter."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient

from iac_studio.identity import Actor
from iac_studio.web import create_web_app
from test_auth import ALICE, BOB, ADMIN

DSN = os.getenv("IAC_TEST_POSTGRES_URL")
FEEDBACK = "/api/v1/feedback"
NOTICES = "/api/v1/notifications"
INBOX = "/api/v1/admin/feedback"
SENT = "/api/v1/admin/notifications"
BODY = {"type": "idea", "message": "<b>literal</b>"}


class SupportTests(unittest.TestCase):
    def database(self):
        return ""

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "IAC_ENGINE_MODE": "disabled", "IAC_LLM_PROVIDER": "fixture",
            "IAC_CONVERSATION_DATABASE_URL": self.database(),
        }, clear=True))
        auth = self.enterContext(patch("iac_studio.http.configured_auth")).return_value
        auth.authenticate.side_effect = lambda token: {
            "alice": Actor(ALICE, "user"), "bob": Actor(BOB, "user"), "admin": Actor(ADMIN, "admin")
        }[token]
        app = create_web_app(Path(directory) / "app.sqlite", None)
        self.repository = app.state.assistant.repository

        def client(server, user):
            return self.enterContext(TestClient(server, base_url="http://localhost",
                headers={"Authorization": "Bearer " + user}))

        self.alice = client(app, "alice")
        self.bob = client(app, "bob")
        self.admin = client(app.state.admin, "admin")
        self.member = client(app.state.admin, "alice")
        self.operator = client(app, "admin")

    def test_isolation_and_reply(self):
        for path in (INBOX, SENT, INBOX + "/recipients"):
            self.assertEqual(403, self.member.get(path).status_code)
            for client in (self.alice, self.operator):
                self.assertEqual(404, client.get(path).status_code)
        self.assertEqual(404, self.admin.get(FEEDBACK).status_code)
        chat = uuid.uuid4().hex
        with closing(self.repository.connect()) as db, db:
            db.execute("INSERT INTO assistant_conversations(id,version,payload,owner_id) VALUES(?,?,?,?)",
                       (chat, 1, "{}", ALICE))
        body = dict(BODY, conversation_id=chat)
        self.assertEqual(404, self.bob.post(FEEDBACK, json=body).status_code)
        identifier = self.alice.post(FEEDBACK, json=body).json()["id"]
        path = INBOX + "/" + identifier
        self.assertEqual(403, self.member.post(path + "/reply", json=BODY).status_code)
        self.assertEqual(404, self.alice.post(path + "/reply", json=BODY).status_code)
        self.assertEqual(chat, self.admin.get(INBOX + "?status=new&type=idea").json()["items"][0]["conversation_id"])
        for _ in range(2):
            reply = self.admin.post(path + "/reply", json={"message": "Thanks"}, headers={"Idempotency-Key": "reply"})
        self.assertEqual([], self.bob.get(FEEDBACK).json()["items"])
        self.assertEqual([], self.bob.get(NOTICES).json()["items"])
        self.assertEqual(404, self.bob.post(NOTICES + "/" + reply.json()["id"] + "/read").status_code)
        self.assertEqual("Thanks", self.alice.get(NOTICES).json()["items"][0]["message"])
        self.assertEqual(1, self.alice.get(NOTICES).json()["unread"])
        for action, status in [("", "answered"), ("/close", "closed"), ("/reopen", "answered")]:
            if action:
                self.assertEqual(200, self.admin.post(path + action).status_code)
            item = self.alice.get(FEEDBACK).json()["items"][0]
            self.assertEqual((status, "Thanks"), (item["status"], item["reply"]))

    def test_audience_receipts_and_withdrawal(self):
        self.alice.post(FEEDBACK, json=BODY)
        self.assertEqual([{"owner_id": ALICE}], self.admin.get(INBOX + "/recipients").json()["items"])
        body = {"title": "Update", "message": "Today", "recipient": None}
        self.assertEqual(400, self.admin.post(SENT, json=dict(body, recipient=BOB)).status_code)
        broadcast = self.admin.post(SENT, json=body).json()["id"]
        self.admin.post(SENT, json=dict(body, recipient=ALICE))
        self.assertEqual(2, self.alice.get(NOTICES + "?limit=1").json()["unread"])
        self.assertEqual(1, self.bob.get(NOTICES).json()["unread"])
        for _ in range(2):
            self.alice.post(NOTICES + "/" + broadcast + "/read")
        self.assertEqual(1, self.alice.get(NOTICES).json()["unread"])
        self.assertFalse(self.bob.get(NOTICES).json()["items"][0]["is_read"])
        self.bob.post(NOTICES + "/read-all")
        self.alice.post(NOTICES + "/read-all")
        self.assertEqual(0, self.alice.get(NOTICES).json()["unread"])
        self.assertEqual([1, 2], [item["read_count"] for item in self.admin.get(SENT).json()["items"]])
        self.assertEqual(200, self.admin.delete(SENT + "/" + broadcast).status_code)
        self.assertEqual([], self.bob.get(NOTICES).json()["items"])
        self.assertEqual(1, len(self.alice.get(NOTICES).json()["items"]))

    def test_limits_and_replay(self):
        headers = {"Idempotency-Key": "same"}
        first = self.alice.post(FEEDBACK, json=BODY, headers=headers)
        for _ in range(4):
            self.assertEqual(200, self.alice.post(FEEDBACK, json=BODY).status_code)
        self.assertEqual(first.json(), self.alice.post(FEEDBACK, json=BODY, headers=headers).json())
        self.assertEqual(409, self.alice.post(FEEDBACK, json=dict(BODY, message="other"), headers=headers).status_code)
        self.assertEqual(429, self.alice.post(FEEDBACK, json=BODY).status_code)
        self.assertEqual(200, self.bob.post(FEEDBACK, json=BODY, headers=headers).status_code)
        self.assertEqual(2, len(self.alice.get(FEEDBACK + "?offset=3&limit=3").json()["items"]))

    def test_simultaneous_retries_and_rate_limit(self):
        def submit(key):
            return self.alice.post(FEEDBACK, json=BODY, headers={"Idempotency-Key": key})

        with ThreadPoolExecutor(max_workers=6) as pool:
            retries = list(pool.map(submit, ["same"] * 6))
            self.assertEqual(1, len({response.json()["id"] for response in retries}))
            messages = list(pool.map(submit, map(str, range(6))))
        self.assertEqual([200] * 4 + [429] * 2, sorted(response.status_code for response in messages))
        self.assertEqual(5, len(self.admin.get(INBOX).json()["items"]))

    def test_old_broadcast_expires_but_private_notice_remains(self):
        self.alice.post(FEEDBACK, json=BODY)
        for recipient in [None, ALICE]:
            self.admin.post(SENT, json={"title": "Update", "message": "Hello", "recipient": recipient})
        with closing(self.repository.connect()) as db, db:
            db.execute("UPDATE support_notifications SET created_at='2000-01-01T00:00:00+00:00'")
        self.assertEqual(1, self.alice.get(NOTICES).json()["unread"])
        self.assertEqual(0, self.bob.get(NOTICES).json()["unread"])
        self.alice.post(NOTICES + "/read-all")
        self.assertEqual([0, 1], sorted(row["read_count"] for row in self.admin.get(SENT).json()["items"]))

    def test_validation(self):
        for change in [{"type": []}, {"message": " "}, {"message": "x"*2001}, {"owner_id": BOB}]:
            self.assertEqual(400, self.alice.post(FEEDBACK, json=BODY | change).status_code)
        for change in [{"title": "x"*121}, {"message": "x"*1001}, {"message": None}]:
            body = {"title": "News", "message": "Update", "recipient": None} | change
            self.assertEqual(400, self.admin.post(SENT, json=body).status_code)
        for query in ["?limit=51", "?offset=-1", "?status=bad", "?type=bad"]:
            self.assertEqual(400, self.admin.get(INBOX + query).status_code)


@unittest.skipUnless(DSN, "Set IAC_TEST_POSTGRES_URL for PostgreSQL integration tests.")
class PostgresSupportTests(SupportTests):
    def database(self):
        import psycopg
        from psycopg import sql

        schema = "test_" + uuid.uuid4().hex
        with psycopg.connect(DSN, autocommit=True) as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

        def cleanup():
            with psycopg.connect(DSN, autocommit=True) as db:
                db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

        self.addCleanup(cleanup)
        return psycopg.conninfo.make_conninfo(DSN, options="-csearch_path=" + schema)

    def test_runtime_uses_existing_tables_without_ddl(self):
        from iac_studio.assistant.postgres import Connection, PostgresConversationRepository
        from iac_studio.support import Support

        repository = PostgresConversationRepository(self.repository.dsn, initialize_schema=False)
        execute = Connection.execute
        statements = []

        def record(connection, query, parameters=()):
            statements.append(query)
            return execute(connection, query, parameters)

        with patch.object(Connection, "execute", record):
            Support(repository)
        self.assertTrue(statements)
        self.assertTrue(all(query.startswith("SELECT") for query in statements))
