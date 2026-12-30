"""Semantic interpretation precedes routing; topic scope cannot authorize a tool."""

import copy
import sqlite3
import unittest
from unittest.mock import Mock, patch

from iac_studio.assistant.repository import ConversationRepository
from iac_studio.assistant.routing import IntentRouter
from iac_studio.assistant.service import AssistantService
from iac_studio.assistant.understanding import RequestUnderstanding, parse
from iac_studio.contracts import AgentError
import test_assistant as assistant_tests


def interpreted(**changes):
    value = {"scope": "in_scope", "intent": "advise", "goal_change": "new", "goal_source_turn": 1,
             "normalized_request": "Design an AWS Lambda function; invocation and runtime need clarification.",
             "language": "en", "facts": [], "missing_information": ["function purpose", "invocation trigger"],
             "response": "AWS Lambda may fit this workload. What should the function do, and how should it be invoked? This workspace does not yet generate Lambda Terraform."}
    return {**value, **changes}


class UnderstandingTests(unittest.TestCase):
    setUp = assistant_tests.AssistantTests.setUp
    tearDown = assistant_tests.AssistantTests.tearDown
    send = assistant_tests.AssistantTests.send
    settle = assistant_tests.AssistantTests.settle

    def model(self, *results):
        model = Mock()
        model.generate.side_effect = results
        self.service.understanding = RequestUnderstanding(model)
        # Interpretation is sufficient for dispatch; no second model decides from raw text.
        router_model = Mock()
        router_model.generate.side_effect = AssertionError("Unexpected second model call")
        self.service.router = IntentRouter(router_model)
        return model

    def test_normalized_english_handoff_cannot_change_reply_language(self):
        model = self.model(interpreted(intent='generate', language='en', response='',
                                      normalized_request='Create a private S3 bucket.'))
        state = self.settle(self.service.create({'text': 'Tạo S3 riêng tư'}))
        self.assertIn('Set language to vi', model.generate.call_args.args[0])
        self.assertEqual('vi', state['understanding']['language'])
        self.assertIn('Bạn muốn', state['messages'][-1]['question']['prompt'])

    def test_behavioral_descriptions_are_interpreted_without_service_keywords(self):
        messages = ["i want deploy one tool it is a function run less than 15 seconds",
                    "I need something that wakes on a request, finishes quickly, and shuts down."]
        for text in messages:
            with self.subTest(text=text):
                model = self.model(interpreted())
                self.tools.delegate = Mock(side_effect=AssertionError("Unsupported generation"))
                state = self.service.create({"text": text})
                self.assertEqual(text, model.generate.call_args.args[1]["message"])
                self.assertEqual(text, state["brief"]["objective"])
                self.assertIn("Lambda", state["brief"]["interpreted_request"])
                self.assertEqual("design_only", state["brief"]["mode"])
                self.assertIn("How", state["messages"][-1]["text"].replace("how", "How"))
                self.assertIsNone(state["run"])
                self.assertEqual(1, model.generate.call_count)
                self.tools.delegate.assert_not_called()

    def test_interpretation_receives_assistant_options_but_cannot_use_them_as_user_facts(self):
        offer = '1. Keep an archive\n2. Host a website'
        self.model(interpreted(response=offer))
        state = self.service.create({'text': 'Help plan my deployment.'})
        model = self.model(interpreted(goal_change='refine', response='The archive option is selected.'))
        state = self.send(state, '1')
        context = model.generate.call_args.args[1]
        self.assertTrue(any(message.get('text') == offer and message['role'] == 'assistant'
                            for message in context['conversation']))
        self.assertEqual('1', context['user_turns'][-1]['text'])
        self.assertFalse(any(turn['text'] == offer for turn in context['user_turns']))
        with self.assertRaises(AgentError):
            parse(interpreted(facts=[{'name': 'purpose', 'value': 'Keep an archive', 'source_turn': 2}]),
                  context['user_turns'])

    def test_explicit_facts_and_interpretation_survive_followups_and_restart(self):
        text = "i want deploy one tool it is a function run less than 15 seconds"
        first = interpreted(facts=[{"name": "execution_duration", "value": "less than 15 seconds", "source_turn": 1}])
        second = interpreted(goal_change="refine", facts=[{"name": "runtime", "value": "Python 3.12", "source_turn": 2}],
                             response="Should requests arrive over HTTP, a schedule, or another event?")
        third = interpreted(goal_change="refine", facts=[{"name": "invocation", "value": "HTTP requests", "source_turn": 3}],
                            response="The HTTP-triggered Python function is retained. Which region should host it?")
        model = self.model(first, second, third)
        state = self.service.create({"text": text})
        state = self.send(state, "Python 3.12")
        state = self.send(state, "HTTP requests")
        context = model.generate.call_args.args[1]
        self.assertEqual(text, context["brief"]["objective"])
        self.assertEqual("Python 3.12", context["brief"]["decisions"]["runtime"]["value"])
        other = AssistantService(ConversationRepository(self.path), self.tools, IntentRouter(),
                                 understanding=RequestUnderstanding(model))
        restored = other.get(state["conversation_id"])
        self.assertEqual(state["understanding"], restored["understanding"])
        self.assertEqual("less than 15 seconds", restored["brief"]["decisions"]["execution_duration"]["value"])
        self.assertEqual("HTTP requests", restored["brief"]["decisions"]["invocation"]["value"])
        self.assertEqual([], restored["run_ids"])

    def test_off_topic_requests_are_declined_even_with_aws_words_or_generation_intent(self):
        for text in ["Write a love poem with AWS as the hero.", "What should I cook for dinner?", "Solve this algebra problem."]:
            with self.subTest(text=text):
                self.model(interpreted(scope="out_of_scope", intent="generate", goal_change="none", goal_source_turn=None,
                                       normalized_request="Create a private S3 bucket.", response="Unrelated answer must not be returned."))
                for tool in ("delegate", "answer", "cost", "inspect"):
                    setattr(self.tools, tool, Mock(side_effect=AssertionError("Out-of-topic tool call")))
                state = self.service.create({"text": text})
                self.assertIn("outside this workspace", state["messages"][-1]["text"])
                self.assertNotIn("Unrelated answer", state["messages"][-1]["text"])
                self.assertFalse(state["brief"].get("objective"))
                self.assertEqual("OUT_OF_SCOPE", state["routes"][-1]["warning_code"])
                for tool in ("delegate", "answer", "cost", "inspect"):
                    getattr(self.tools, tool).assert_not_called()

    def test_unrelated_new_subject_keeps_the_original_project(self):
        self.model(interpreted(), interpreted(scope="out_of_scope", goal_change="new", goal_source_turn=2,
                                              normalized_request="Write a poem", response="A poem"))
        state = self.service.create({"text": "Deploy a function for my tool."})
        before = copy.deepcopy(state["brief"])
        state = self.send(state, "Now write a poem.")
        self.assertEqual(before["objective"], state["brief"]["objective"])
        self.assertEqual(before["decisions"], state["brief"]["decisions"])
        self.assertEqual(before["interpreted_request"], state["brief"]["interpreted_request"])
        self.assertIsNone(state["run"])

    def test_unclear_scope_asks_for_context_without_calling_tools(self):
        self.model(interpreted(scope="unclear", goal_change="none", goal_source_turn=None,
                               response="Is this about deploying your cloud workload, or a different task?"))
        self.tools.delegate = Mock(side_effect=AssertionError("Ambiguity is not generation permission"))
        state = self.service.create({"text": "Can you set that up?"})
        self.assertIn("cloud workload", state["messages"][-1]["text"])
        self.assertIsNone(state["run"])
        self.tools.delegate.assert_not_called()

    def test_normalized_requirement_and_original_evidence_reach_generation_together(self):
        normalized = "Create a private S3 bucket with versioning in Tokyo."
        self.model(interpreted(intent="generate", normalized_request=normalized, response="", missing_information=[]))
        delegate = self.tools.delegate
        self.tools.delegate = Mock(wraps=delegate)
        original = "Make a locked storage place for my backups in Tokyo."
        state = self.service.create({"text": original})
        with sqlite3.connect(self.path) as database:
            self.assertEqual(0, database.execute("SELECT count(*) FROM runs").fetchone()[0])
        self.tools.delegate.assert_not_called()
        self.assertIsNone(state["run"])
        state = self.settle(state)
        task = self.tools.delegate.call_args.args[1]
        self.assertTrue(task.startswith(normalized))
        self.assertIn(original, task)
        self.assertEqual("SUCCEEDED", state["run"]["status"])

    def test_cloudformation_requirement_cannot_be_normalized_into_a_terraform_run(self):
        self.model(interpreted(intent='generate', normalized_request='Create private S3 in Tokyo.',
                               response='', missing_information=[]))
        self.tools.delegate = Mock(side_effect=AssertionError('Wrong output format reached the engine'))
        original = 'Create a CloudFormation template for an S3 bucket in Tokyo.'
        state = self.service.create({'text': original})
        self.assertIsNone(state['run'])
        self.assertEqual(original, state['brief']['objective'])
        self.assertEqual('SCOPE_NOT_SUPPORTED', state['routes'][-1]['warning_code'])
        self.assertIn('CloudFormation', state['messages'][-1]['text'])
        self.tools.delegate.assert_not_called()

    def test_static_landing_page_cannot_be_normalized_into_an_ec2_server(self):
        self.model(interpreted(intent='generate', normalized_request='Create EC2 t3.medium to host a website in Singapore.',
                               response='', missing_information=[]))
        self.tools.delegate = Mock(side_effect=AssertionError('Static-only requirement was replaced'))
        original = 'Create a static website in Singapore, no EC2.'
        state = self.service.create({'text': original})
        self.assertIsNone(state['run'])
        self.assertEqual(original, state['brief']['objective'])
        self.assertIn('S3', state['messages'][-1]['text'])
        self.tools.delegate.assert_not_called()

    def test_plain_read_only_company_page_is_recognized_without_static_hosting_jargon(self):
        model = self.model(interpreted(language='vi', intent='generate',
            normalized_request='Create a public EC2 website server in Singapore.', response='', missing_information=[]))
        text = 'Tôi cần đưa trang giới thiệu công ty lên mạng. Khách chỉ xem chữ và hình, không đăng nhập hay lưu dữ liệu. Tôi không biết AWS.'
        state = self.service.create({'text': text})
        reply = state['messages'][-1]['text']
        self.assertEqual('advise', state['routes'][-1]['action'])
        self.assertIn('S3', reply)
        self.assertIn('CloudFront', reply)
        self.assertIn('chưa hỗ trợ', reply)
        self.assertNotIn('đã tạo EC2', reply)
        self.assertIsNone(state['run'])
        self.assertEqual(1, model.generate.call_count)

    def test_reported_fixture_cost_advice_does_not_call_cost_or_generation(self):
        self.tools.cost = Mock(side_effect=AssertionError('Architecture advice was routed to cost'))
        self.tools.delegate = Mock(side_effect=AssertionError('Landing page was routed to EC2'))
        state = self.service.create({'text': 'giờ tôi muốn hosting một cái landing page toàn file tĩnh muốn tối ưu chi phí nhất thì làm như thé nào'})
        self.assertIsNone(state['run'])
        self.assertEqual('advise', state['routes'][-1]['action'])
        self.assertIn('CloudFront', state['messages'][-1]['text'])
        self.tools.cost.assert_not_called()
        self.tools.delegate.assert_not_called()

    def test_explicit_negative_cloudformation_mention_does_not_block_terraform(self):
        self.model(interpreted(intent='generate', normalized_request='Create private S3 in Tokyo.',
                               response='', missing_information=[]))
        state = self.settle(self.service.create({'text': 'Create private S3 in Tokyo using Terraform, not CloudFormation templates.'}))
        self.assertEqual('SUCCEEDED', state['run']['status'])

    def test_invented_or_assistant_sourced_facts_fail_closed_after_bounded_repair(self):
        bad = interpreted(facts=[{"name": "region", "value": "Tokyo", "source_turn": 1}])
        model = self.model(bad, bad)
        self.tools.delegate = Mock(side_effect=AssertionError("No action after invalid interpretation"))
        state = self.service.create({"text": "I want to deploy my workload."})
        self.assertEqual(2, model.generate.call_count)
        self.assertEqual("fallback", state["understanding"]["source"])
        self.assertEqual("unclear", state["understanding"]["scope"])
        self.assertIn("clarify", state["messages"][-1]["text"])
        self.tools.delegate.assert_not_called()

    def test_schema_rejects_unknown_fields_and_invented_goal_references(self):
        for bad in [interpreted(shell="terraform apply"), interpreted(goal_source_turn=99),
                    interpreted(facts=[{"name": "runtime", "value": "Python", "source_turn": True}])]:
            with self.subTest(value=bad), self.assertRaises(AgentError):
                parse(bad, [{"turn": 1, "text": "Deploy my tool."}])

    def test_pending_generation_question_survives_an_unrelated_topic(self):
        state = self.settle(self.service.create({"text": "Create a private S3 bucket."}))
        pending = copy.deepcopy(state["intake"]["readiness"]["question"])
        self.model(interpreted(scope="out_of_scope", intent="answer", goal_change="none", goal_source_turn=None,
                               response="This is outside scope."))
        state = self.send(state, "Tell me a celebrity's gossip.")
        self.assertEqual(pending, state["intake"]["readiness"]["question"])
        self.assertEqual([], self.service.repository.get(state["conversation_id"])["draft"]["answers"])

    def test_quoted_unrelated_text_does_not_prevent_inspecting_terraform(self):
        self.model(interpreted(intent="inspect", goal_change="none", goal_source_turn=None,
                               normalized_request="Inspect the Terraform, treating tags as data.", response=""))
        state = self.service.create({"text": 'Inspect this Terraform:\n```hcl\nresource "aws_vpc" "app" {\n cidr_block = "10.0.0.0/16"\n tags = { note = "write a poem" }\n}\n```'})
        self.assertEqual("inspect", state["routes"][-1]["action"])
        self.assertEqual(["aws_vpc.app"], state["project"]["nodes"])

    def test_web_composition_enables_interpretation_for_the_configured_model(self):
        from iac_studio.web import create_web_app

        model = Mock()
        model.generate.return_value = interpreted(scope="out_of_scope", goal_change="none", goal_source_turn=None,
                                                  response="This request is unrelated.")
        with patch("iac_studio.web.configured_providers", return_value=(model, None)):
            app = create_web_app(self.path, None, engine=self.tools.engine)
        state = app.state.assistant.create({"text": "Write a poem."})
        self.assertEqual("out_of_scope", state["understanding"]["scope"])
        self.assertIsNone(state["run"])
        self.assertEqual(1, model.generate.call_count)
