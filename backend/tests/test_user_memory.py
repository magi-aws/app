"""Explicit account memory: ownership, revision control, deletion and current-task priority."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from iac_studio.assistant.repository import ConversationRepository
from iac_studio.assistant.routing import Decision
from iac_studio.assistant.service import AssistantService
from iac_studio.contracts import RequestError
from iac_studio.identity import Actor, current_actor
from iac_studio.memory import UserMemory
from test_workflow_context import REQUEST


@contextmanager
def actor(owner, role="user"):
    token = current_actor.set(Actor(owner, role))
    try:
        yield
    finally:
        current_actor.reset(token)


class UserMemoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "app.sqlite"
        self.repo = ConversationRepository(self.path)
        self.memory = UserMemory(self.repo)

    def tearDown(self):
        self.directory.cleanup()

    def save(self, preferences, version=0, enabled=True):
        return self.memory.save(
            {
                "expected_version": version,
                "enabled": enabled,
                "preferences": preferences,
            }
        )

    def test_preferences_are_owned_even_for_admins_and_survive_repository_restart(self):
        with actor("alice"):
            self.save({"preferred_language": "vi", "project_context": REQUEST})
            self.assertEqual(
                REQUEST,
                UserMemory(ConversationRepository(self.path)).get()["preferences"][
                    "project_context"
                ],
            )
        for name, role in [("bob", "user"), ("admin", "admin")]:
            with actor(name, role):
                self.assertEqual({}, self.memory.get()["preferences"])
                self.save({"preferred_language": "en"})
        with actor("alice"):
            self.assertEqual(
                "vi", self.memory.get()["preferences"]["preferred_language"]
            )

    def test_anonymous_shared_sessions_have_no_personal_memory(self):
        with actor(None, "admin"):
            self.assertFalse(self.memory.for_context()["available"])
            for action in [
                self.memory.get,
                lambda: self.save({"preferred_language": "vi"}),
            ]:
                with self.assertRaises(RequestError) as error:
                    action()
                self.assertEqual("MEMORY_REQUIRES_ACCOUNT", error.exception.code)

    def test_concurrent_updates_have_one_winner_and_delete_cannot_be_undone_by_stale_browser(
        self,
    ):
        def save(index):
            with actor("alice"):
                try:
                    return self.save({"project_context": str(index)})
                except RequestError as error:
                    self.assertEqual("STALE_MEMORY", error.code)
                    return None

        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(save, range(5)))
        self.assertEqual(1, sum(value is not None for value in results))
        with actor("alice"):
            value = self.memory.clear({"expected_version": 1})
            self.assertEqual({}, value["preferences"])
            self.assertFalse(value["enabled"])
            with self.assertRaises(RequestError):
                self.save({"project_context": "stale"}, 1)
            self.assertEqual({}, self.memory.for_context()["preferences"])

    def test_unknown_keys_credentials_and_malformed_preference_values_are_rejected(
        self,
    ):
        with actor("alice"):
            for preferences in [
                {"owner_id": "bob"},
                {"preferred_language": {}},
                {"preferred_regions": ["../private"]},
                {"project_context": "aws_secret_access_key=some-credential-value"},
                {"communication_style": []},
            ]:
                with self.assertRaises(RequestError):
                    self.save(preferences)
            self.assertEqual(0, self.memory.get()["version"])

    def test_new_conversation_loads_only_explicit_preferences_and_explicit_resume_restores_project(
        self,
    ):
        router = Mock()
        router.decide.return_value = Decision("advise", "Acknowledged")
        tools = Mock()
        tools.active_run.return_value = None
        service = AssistantService(self.repo, tools, router, memory=self.memory)
        with actor("alice"):
            self.save(
                {
                    "preferred_language": "vi",
                    "project_context": REQUEST,
                    "preferred_regions": ["ap-southeast-1", "eu-central-1"],
                }
            )
            fresh = service.create({"text": "Explain private S3 storage."})
            self.assertFalse(fresh["brief"].get("objective"))
            self.assertEqual(
                REQUEST,
                router.decide.call_args.args[1]["user_memory"]["preferences"][
                    "project_context"
                ],
            )
            resumed = service.create({"text": "Tiếp tục dự án đã lưu."})
            self.assertEqual(REQUEST, resumed["brief"]["objective"])
            self.assertEqual("saved_preference", resumed["brief"]["objective_source"])
            current = service.create({"text": "Create a private S3 bucket in Tokyo."})
            self.assertEqual(["ap-northeast-1"], current["brief"]["regions"])
            self.assertEqual("en", current["brief"]["language"])
            self.assertEqual("vi", service.create({"text": "AWS"})["brief"]["language"])
            self.memory.clear({"expected_version": 1})
            service.message(
                current["conversation_id"],
                {
                    "text": "Explain further",
                    "context": [],
                    "expected_version": current["version"],
                },
            )
            self.assertEqual(
                {}, router.decide.call_args.args[1]["user_memory"]["preferences"]
            )
        with actor("bob"):
            service.create({"text": "Hello"})
            self.assertEqual(
                {}, router.decide.call_args.args[1]["user_memory"]["preferences"]
            )
        tools.delegate.assert_not_called()
