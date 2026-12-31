"""Check the offline cutover, including rows absent from a small local installation."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import sys
import tempfile
import unittest

from iac_agent.budget import Budget
from iac_agent.costs.service import CostRepository
from iac_agent.deployment import DeploymentStore
from iac_agent.projects.repository import ProjectRepository
from iac_agent.projects.service import ProjectService
from iac_agent.repository import RunStore
from iac_studio.assistant.repository import ConversationRepository
from iac_studio.identity import Actor, current_actor
from iac_studio.memory import UserMemory


@unittest.skipUnless(os.getenv("IAC_TEST_POSTGRES_URL"), "Requires disposable PostgreSQL")
class ImportTests(unittest.TestCase):
    def test_verified_copy_and_rollback(self):
        import psycopg
        import secrets
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
        self.addCleanup(sys.path.pop, 0)
        from import_sqlite import transfer
        from postgres_flow import disposable, hashes
        from postgres_setup import APP, ENGINE, setup

        token = current_actor.set(Actor("alice", "user"))
        self.addCleanup(current_actor.reset, token)
        with tempfile.TemporaryDirectory() as temp, disposable(os.environ["IAC_TEST_POSTGRES_URL"]) as (dsn, prefix):
            setup(dsn, {key: secrets.token_hex(32) for key in (APP, ENGINE)}, prefix)
            path = Path(temp) / "runs.sqlite"
            conversations = ConversationRepository(path)
            conversations.create({"text": "Tôi cần kho tệp"}, "first")
            self.assertTrue(conversations.reserve_plan_call(1, 300))
            UserMemory(conversations).save({"expected_version": 0, "enabled": True, "preferences": {}})
            store = RunStore(path)
            run = store.create("S3", "request")[0]["run_id"]
            store.trace_link(run, 1, {"trace": "123"})
            store.claim_job(run, 1, "worker", 30, Budget().snapshot())
            ProjectService(ProjectRepository(path)).create("Draft", {"main.tf": "terraform {}"}, key="project")
            CostRepository(path).save(run, "key", "hash", {"source_sha256": "abc"})
            DeploymentStore(path).create(run, "000000000000")
            original = path.read_bytes()
            with redirect_stdout(StringIO()):
                digest = transfer(path, dsn)
                with self.assertRaises(ValueError):
                    transfer(path, dsn, "wrong")
                self.assertTrue(all(count == 0 for count, _ in hashes(dsn).values()))
                self.assertEqual(digest, transfer(path, dsn, digest))
                self.assertEqual(digest, transfer(path, dsn, digest))
                self.assertTrue(all(count == 1 for count, _ in hashes(dsn).values()))
                with psycopg.connect(dsn) as db:
                    self.assertEqual(2, db.execute("SELECT nextval('magi_engine.monthly_cost_estimates_id_seq')").fetchone()[0])
                    db.execute("UPDATE magi_engine.runs SET payload='changed'")
                with self.assertRaises(ValueError):
                    transfer(path, dsn, digest)
            self.assertEqual(original, path.read_bytes())
