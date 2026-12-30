"""The reported enterprise transcript must not become a small successful template."""

import copy
from pathlib import Path
import unittest
from unittest.mock import Mock
from iac_studio.assistant.repository import ConversationRepository
from iac_studio.assistant.routing import Decision, IntentRouter
from iac_studio.assistant.service import AssistantService
import test_assistant as assistant_tests

REQUEST = (
    (Path(__file__).parent / "fixtures/multi-region-request.txt").read_text().strip()
)


class ConversationContextTests(unittest.TestCase):
    setUp = assistant_tests.AssistantTests.setUp
    tearDown = assistant_tests.AssistantTests.tearDown
    send = assistant_tests.AssistantTests.send
    settle = assistant_tests.AssistantTests.settle

    def test_reported_transcript_keeps_both_regions_and_does_not_generate_a_substitute(
        self,
    ):
        self.tools.delegate = Mock(
            side_effect=AssertionError("No unsupported delegation")
        )
        state = self.service.create({"text": REQUEST})
        for text in [
            "customer của chúng tôi",
            "xây dựng thôi",
            "tôi muốn dựng hạ tầng của tôi như tôi yêu cầu đó",
            REQUEST[:1000],
            "Singapore",
            "Máy cô lập, không inbound, không NAT",
        ]:
            state = self.send(state, text)
            self.assertIsNone(state["run"])
            self.assertEqual([], state["run_ids"])
            self.assertEqual(REQUEST, state["brief"]["objective"])
            self.assertEqual(
                ["ap-southeast-1", "eu-central-1"], state["brief"]["regions"]
            )
            self.assertNotIn(
                "What would you like to build", state["messages"][-1]["text"]
            )
        self.assertIn("customer", state["brief"]["decisions"]["audience"]["value"])
        self.assertEqual("15 minutes", state["brief"]["decisions"]["rto"]["value"])
        self.assertEqual("1 minute", state["brief"]["decisions"]["rpo"]["value"])
        self.tools.delegate.assert_not_called()

    def test_long_conversation_and_restart_keep_goal_outside_recent_model_window(self):
        state = self.service.create({"text": REQUEST})
        for _ in range(14):
            state = self.send(state, "Tiếp tục lập kế hoạch.")
        self.service = AssistantService(
            ConversationRepository(self.path), self.tools, IntentRouter()
        )
        state = self.service.get(state["conversation_id"])
        seen = []
        model = Mock()

        def decide(_prompt, context):
            seen.append(copy.deepcopy(context))
            return {
                "action": "generate",
                "task_request": "Create a private S3 bucket in Singapore.",
            }

        model.generate.side_effect = decide
        self.service.router = IntentRouter(model)
        state = self.send(state, "Làm tiếp như yêu cầu ban đầu.")
        self.assertEqual(REQUEST, seen[0]["brief"]["objective"])
        self.assertFalse(any(REQUEST == m.get("text") for m in seen[0]["conversation"]))
        self.assertIsNone(state["run"])
        self.assertEqual("advise", state["routes"][-1]["action"])

    def test_enterprise_restatement_is_not_an_answer_to_a_pending_small_task(self):
        # Adopt an existing pre-upgrade run that is already waiting for input.
        run = self.runs.create({"text": "Create a private S3 bucket."}, None)
        saved, _ = self.service.repository.create({}, None, dict(active_run_id=run['run_id'], runs=[run['run_id']]))
        state = self.settle(saved)
        run_id = state["run"]["run_id"]
        questions = state["run"]["question_set"]
        state = self.send(state, REQUEST)
        self.assertEqual(run_id, state["run"]["run_id"])
        self.assertEqual(questions, state["run"]["question_set"])
        self.assertEqual([], self.runs.store.get(run_id)["answers"])
        self.assertTrue(state["output_scope_mismatch"])
        # Even a custom/model router cannot reinterpret an option as permission to drop the goal.
        self.service.router = Mock()
        self.service.router.decide.return_value = Decision("answer")
        state = self.send(state, "Singapore")
        self.assertEqual([], self.runs.store.get(run_id)["answers"])
        self.assertEqual("design_only", state["brief"]["mode"])

    def test_explicit_new_separate_task_is_allowed_after_enterprise_design(self):
        state = self.service.create({"text": REQUEST})
        state = self.send(
            state,
            "New separate task: Create a private S3 bucket with versioning in Tokyo.",
        )
        self.assertEqual("SUCCEEDED", state["run"]["status"])
        self.assertEqual("supported_generation", state["brief"]["mode"])
        self.assertEqual(["ap-northeast-1"], state["brief"]["regions"])
        self.assertEqual(REQUEST, state["messages"][0]["text"])

    def test_diagram_corrections_are_acknowledged_and_remembered_without_claiming_a_fix(
        self,
    ):
        state = self.settle(
            self.service.create({"text": "Create a private S3 bucket in Singapore."})
        )
        run_id = state["run"]["run_id"]
        correction = "Cần sửa sơ đồ: Route Table phải associate với Subnet; Security Group gắn ENI của EC2. S3 ở ngoài VPC; truy cập private cần S3 Gateway VPC Endpoint."
        state = self.send(state, correction)
        reply = state["messages"][-1]["text"]
        for term in ["route table", "ENI", "S3", "Endpoint", "haven’t changed"]:
            self.assertIn(term, reply)
        self.assertEqual([correction], state["brief"]["updates"])
        self.assertEqual(run_id, state["run"]["run_id"])
        self.assertEqual(1, len(state["run_ids"]))
        self.assertTrue(state["output_scope_mismatch"])

    def test_fresh_conversation_does_not_inherit_another_conversations_goal(self):
        first = self.service.create({"text": REQUEST})
        other = self.settle(
            self.service.create({"text": "Create a private S3 bucket in Tokyo."})
        )
        self.assertNotEqual(first["conversation_id"], other["conversation_id"])
        self.assertEqual("SUCCEEDED", other["run"]["status"])
        self.assertEqual(["ap-northeast-1"], other["brief"]["regions"])
