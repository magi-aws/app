"""Same conversation contract on an actual PostgreSQL database (Docker in local test stack)."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from test_engine_integration import confirmation
from unittest.mock import patch
import uuid

from iac_studio.assistant.postgres import PostgresConversationRepository
from iac_studio.contracts import RequestError
from iac_studio.identity import Actor, current_actor
from iac_studio.web import create_web_app
from test_engine_integration import call, serve

DSN = os.getenv("IAC_TEST_POSTGRES_URL")
ALICE = "11111111-1111-4111-8111-111111111111"
BOB = "22222222-2222-4222-8222-222222222222"


@unittest.skipUnless(
    DSN, "Set IAC_TEST_POSTGRES_URL for real PostgreSQL integration tests."
)
class PostgresTests(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql

        self.driver = psycopg
        self.schema = "test_" + uuid.uuid4().hex
        with psycopg.connect(DSN, autocommit=True) as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
        self.dsn = psycopg.conninfo.make_conninfo(
            DSN, options="-csearch_path=" + self.schema
        )
        self.repository = PostgresConversationRepository(self.dsn)
        self.context = current_actor.set(Actor(ALICE, "user"))

    def tearDown(self):
        from psycopg import sql

        current_actor.reset(self.context)
        with self.driver.connect(DSN, autocommit=True) as db:
            db.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(self.schema))
            )

    def test_runtime_schema_checks_issue_no_ddl_and_tls_cannot_downgrade(self):
        from iac_studio.memory import UserMemory
        from iac_studio.assistant.postgres import Connection

        UserMemory(self.repository)
        statements = []
        execute = Connection.execute

        def record(connection, query, parameters=()):
            statements.append(query)
            return execute(connection, query, parameters)

        with patch.object(Connection, "execute", record):
            UserMemory(PostgresConversationRepository(self.dsn, initialize_schema=False))
        self.assertEqual(3, len(statements))
        self.assertTrue(all(sql.startswith("SELECT") for sql in statements))
        for dsn in ["host=db user=app sslmode=require", "host=db user=app sslmode=verify-full",
                    "host=db user=magiadmin sslmode=verify-full sslrootcert=/test.crt"]:
            with self.assertRaises(ValueError):
                PostgresConversationRepository(dsn, initialize_schema=False, require_tls=True)

    def test_ten_owners_generate_replay_and_reopen_after_restart(self):
        self._ten_owners("")

    def test_ten_owners_with_postgres_engine(self):
        from iac_agent.migrate import migrate
        engine = self.schema + "_engine"
        with self.driver.connect(DSN) as db:
            db.execute(self.driver.sql.SQL("CREATE SCHEMA {}").format(self.driver.sql.Identifier(engine)))
        try:
            dsn = self.driver.conninfo.make_conninfo(DSN, options="-csearch_path=" + engine)
            migrate(dsn, require_tls=False)
            self._ten_owners(dsn)
        finally:
            with self.driver.connect(DSN) as db:
                db.execute(self.driver.sql.SQL("DROP SCHEMA {} CASCADE").format(self.driver.sql.Identifier(engine)))

    def _ten_owners(self, engine):
        from iac_studio.identity.context import Actor
        from iac_studio.identity.cognito import CognitoAuth

        owners = [str(uuid.uuid4()) for _ in range(10)]
        body = {"text": "Create a private S3 bucket with versioning in Tokyo."}
        chats = "/api/v1/conversations"
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "IAC_CONVERSATION_DATABASE_URL": self.dsn, "IAC_LLM_PROVIDER": "fixture",
            "IAC_ENGINE_DATABASE_URL": engine,
            "IAC_ENGINE_MODE": "embedded", "IAC_DEPLOYMENT_ENABLED": "0", "IAC_COST_PROVIDER": "disabled",
            "IAC_AUTH_PROVIDER": "cognito", "IAC_COGNITO_POOL_ID": "us-east-1_Test",
            "IAC_COGNITO_CLIENT_ID": "testclient", "IAC_COGNITO_DOMAIN_PREFIX": "magi-test",
        }, clear=True), patch.object(CognitoAuth, "authenticate", lambda _, token: Actor(token, "user")):
            database = Path(directory) / "test.sqlite"

            def generate(owner):
                status, state = call(base, chats, body, token=owner, key="same-key")
                self.assertIn(status, (200, 201, 202), state.get("error"))
                path = chats + "/" + state["conversation_id"]
                call(base, path + '/messages', confirmation(state), token=owner)
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline:
                    status, current = call(base, path, token=owner)
                    self.assertEqual(200, status)
                    if current.get("run") and current["run"]["status"] in {"SUCCEEDED", "FAILED"}:
                        break
                    time.sleep(.1)
                self.assertEqual("SUCCEEDED", current["run"]["status"])
                return state["conversation_id"], current["run"]["run_id"]

            with serve(create_web_app(database, None)) as base, ThreadPoolExecutor(max_workers=10) as workers:
                results = list(workers.map(generate, owners))
                self.assertEqual(10, len({conversation for conversation, _ in results}))
                self.assertEqual(10, len({run for _, run in results}))
                self.assertEqual(not engine, database.exists())

            with serve(create_web_app(database, None)) as base:
                for i, (conversation, run) in enumerate(results):
                    owner, other = owners[i], owners[(i + 1) % len(owners)]
                    _, replay = call(base, chats, body, token=owner, key="same-key")
                    self.assertEqual(conversation, replay["conversation_id"])
                    self.assertEqual(run, replay["run"]["run_id"])
                    zip_path = "/api/v1/runs/" + run + "/artifacts/terraform.zip"
                    self.assertEqual(200, call(base, zip_path, token=owner, raw=True)[0])
                    self.assertEqual(404, call(base, zip_path, token=other, raw=True)[0])
                    for name in ("cloudformation.zip", "template.yaml", "cfn-lint.json"):
                        path = zip_path.replace("terraform.zip", name)
                        self.assertEqual(200, call(base, path, token=owner, raw=True)[0])
                        self.assertEqual(404, call(base, path, token=other, raw=True)[0])
                    self.assertEqual(404, call(base, chats + "/" + conversation, token=other)[0])

    def test_prepared_generation_receipt_and_budget_recover_transactionally(self):
        from iac_studio.assistant.repository import digest
        state, _ = self.repository.create({'text': 'S3'}, 'receipt-create')
        identifier = state['conversation_id']
        body = {'text': 'S3', 'context': [], 'expected_version': state['version']}
        state, token = self.repository.claim(identifier, state['version'], body, 'receipt-turn')
        self.repository.save_turn_budget(identifier, token, {'used': {'model_calls': 1}})
        receipt = self.repository.prepare_generation(identifier, token, 'private S3', 'engine-command')
        accepted = {'run_id': 'a' * 32, 'request_sha256': digest('private S3')}
        result = self.repository.recover_generation(identifier, receipt, accepted)
        self.assertIsNone(result['pending'])
        self.assertEqual(['a' * 32], result['runs'])
        self.assertEqual(1, result['execution_budget']['used']['model_calls'])
        self.assertEqual(result, self.repository.replay(identifier, 'receipt-turn', body))
        self.assertEqual(result, self.repository.recover_generation(identifier, receipt, accepted))

    def test_owned_reads_writes_replay_and_parameterized_user_text(self):
        repo = self.repository
        state, created = repo.create({"text": "What's in S3?"}, "same-key")
        self.assertTrue(created)
        duplicate, created = repo.create({"text": "What's in S3?"}, "same-key")
        self.assertFalse(created)
        self.assertEqual(state["conversation_id"], duplicate["conversation_id"])
        body = {
            "text": "Explain S3?",
            "context": [],
            "expected_version": state["version"],
        }
        claimed, lease = repo.claim(
            state["conversation_id"], state["version"], body, "message-key"
        )
        result = repo.finish(
            state["conversation_id"],
            lease,
            {},
            [{"role": "assistant", "kind": "text", "text": "S3 stores objects."}],
            {
                "at": "2026-12-01T00:00:00Z",
                "action": "advice",
                "source": "fixture",
                "elapsed_ms": 10,
            },
        )
        self.assertEqual(
            result, repo.replay(state["conversation_id"], "message-key", body)
        )
        self.assertEqual("Explain S3?", repo.list_owned()[0]["prompt"])
        self.assertEqual(1, repo.activity_overview()["summary"]["decisions"])
        token = current_actor.set(Actor(BOB, "user"))
        try:
            self.assertEqual([], repo.list_owned())
            for operation in [
                lambda: repo.get(state["conversation_id"]),
                lambda: repo.replay(state["conversation_id"], "message-key", body),
            ]:
                with self.assertRaises(RequestError) as error:
                    operation()
                self.assertEqual(404, error.exception.status)
            foreign, _ = repo.create({"text": "Bob work"}, "same-key")
        finally:
            current_actor.reset(token)
        with closing(repo.connect()) as db, db:
            with self.assertRaises(RequestError):
                repo._save(db, {**state, "conversation_id": foreign["conversation_id"]})
        repo.check_health()

    def test_concurrent_idempotent_creates_and_message_claims_have_one_owner(self):
        repo = self.repository

        def create(_):
            context = current_actor.set(Actor(ALICE, "user"))
            try:
                return repo.create({"text": "Concurrent request"}, "concurrent-key")
            finally:
                current_actor.reset(context)

        with ThreadPoolExecutor(max_workers=6) as pool:
            values = list(pool.map(create, range(6)))
        self.assertEqual(1, sum(created for _, created in values))
        self.assertEqual(1, len({value["conversation_id"] for value, _ in values}))
        state = values[0][0]

        def claim(index):
            context = current_actor.set(Actor(ALICE, "user"))
            try:
                try:
                    return repo.claim(
                        state["conversation_id"],
                        state["version"],
                        {"text": "One turn", "context": []},
                        f"key-{index}",
                    )[1]
                except RequestError as error:
                    self.assertEqual(409, error.status)
                    return None
            finally:
                current_actor.reset(context)

        with ThreadPoolExecutor(max_workers=6) as pool:
            leases = list(pool.map(claim, range(6)))
        self.assertEqual(1, sum(lease is not None for lease in leases))

    def test_engine_reference_scope_and_metadata_only_activity(self):
        repo = self.repository
        state, _ = repo.create(
            {"text": "Private request"},
            None,
            {"runs": ["a" * 32, "b" * 32], "project": {"project_id": "c" * 32}},
        )
        for kind, key in [
            ("runs", "a" * 32),
            ("runs", "b" * 32),
            ("projects", "c" * 32),
        ]:
            repo.authorize_engine(kind, key)
        token = current_actor.set(Actor(BOB, "user"))
        try:
            with self.assertRaises(RequestError):
                repo.authorize_engine("runs", "a" * 32)
        finally:
            current_actor.reset(token)
        claimed, lease = repo.claim(
            state["conversation_id"],
            1,
            {"text": "Private prompt", "context": []},
            "turn",
        )
        repo.finish(
            state["conversation_id"],
            lease,
            {},
            [],
            {
                "at": "2026-12-01T00:00:00Z",
                "action": "advice",
                "source": "fixture",
                "elapsed_ms": 5,
                "prompt": "must-not-return",
            },
        )
        overview = repo.activity_overview()
        self.assertEqual(1, overview["summary"]["conversations"])
        self.assertNotIn("must-not-return", json.dumps(overview))

    def test_account_memory_uses_postgres_and_preserves_ownership_revisions_and_clear(
        self,
    ):
        from iac_studio.memory import UserMemory

        memory = UserMemory(self.repository)
        saved = memory.save(
            {
                "expected_version": 0,
                "enabled": True,
                "preferences": {
                    "project_context": "What's in this project?",
                    "preferred_language": "vi",
                },
            }
        )
        self.assertEqual(1, saved["version"])
        token = current_actor.set(Actor(BOB, "admin"))
        try:
            self.assertEqual({}, memory.get()["preferences"])
            memory.save(
                {
                    "expected_version": 0,
                    "enabled": True,
                    "preferences": {"preferred_language": "en"},
                }
            )
        finally:
            current_actor.reset(token)
        self.assertEqual(
            "vi", UserMemory(self.repository).get()["preferences"]["preferred_language"]
        )
        memory.clear({"expected_version": 1})
        with self.assertRaises(RequestError):
            memory.save({"expected_version": 1, "enabled": True, "preferences": {}})
        self.assertEqual({}, memory.for_context()["preferences"])

    def test_generation_and_git_history_survive_application_restart_with_postgres(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(
                os.environ,
                {
                    "IAC_CONVERSATION_DATABASE_URL": self.dsn,
                    "IAC_ENGINE_MODE": "embedded",
                    "IAC_LLM_PROVIDER": "fixture",
                    "IAC_VALIDATION": "catalog",
                    "IAC_WORKFLOW": "python",
                    "IAC_COST_PROVIDER": "disabled",
                    "IAC_API_TOKEN": "app-test-token",
                    "IAC_AUTH_PROVIDER": "disabled",
                    "IAC_ADMIN_API_TOKEN": "",
                },
                clear=True,
            ),
        ):
            database = Path(directory) / "engine.sqlite"
            with serve(create_web_app(database, None)) as base:
                _, value = call(
                    base,
                    "/api/v1/conversations",
                    {"text": "Create a private S3 bucket with versioning in Tokyo."},
                )
                path = "/api/v1/conversations/" + value["conversation_id"]
                call(base, path + '/messages', confirmation(value))
                for _ in range(1500):
                    _, value = call(base, path)
                    if value["run"] and value["run"]["status"] == "SUCCEEDED":
                        break
                    time.sleep(0.02)
                self.assertEqual("SUCCEEDED", value["run"]["status"])
                commit = call(base, path + "/versions")[1]["versions"][0]["commit"]
                self.assertEqual(
                    200, call(base, value["run"]["artifacts"]["main.tf"], raw=True)[0]
                )
            with serve(create_web_app(database, None)) as base:
                self.assertEqual("SUCCEEDED", call(base, path)[1]["run"]["status"])
                self.assertEqual(
                    commit, call(base, path + "/versions")[1]["versions"][0]["commit"]
                )
                self.assertEqual(
                    value["conversation_id"],
                    call(base, "/api/v1/conversations")[1]["conversations"][0]["id"],
                )
