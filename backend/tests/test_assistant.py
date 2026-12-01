"""App orchestration boundaries: routing, generation handoff, context, concurrency and replay."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock

from iac_agent.costs.service import CostRepository, MonthlyCostService
from iac_agent.projects.repository import SQLiteProjectRepository
from iac_agent.projects.service import ProjectService
from iac_agent.service import RunService, RunStore
from iac_agent.workflow import Workflow
from iac_studio.assistant.repository import ConversationRepository
from iac_studio.assistant.routing import Decision, IntentRouter, parse
from iac_studio.assistant.service import AssistantService
from iac_studio.assistant.tools import AssistantTools
from iac_studio.contracts import AgentError, RequestError
from iac_studio.engine.embedded import EmbeddedEngine


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / 'test.sqlite'
        self.runs = RunService(RunStore(self.path), Workflow())
        self.tools = AssistantTools(EmbeddedEngine(self.runs, ProjectService(SQLiteProjectRepository(self.path)),
                                    MonthlyCostService(self.runs.store, CostRepository(self.path))))
        self.service = AssistantService(ConversationRepository(self.path), self.tools, IntentRouter())

    def tearDown(self):
        self.runs.close()
        self.temporary.cleanup()

    def settle(self, state):
        for _ in range(100):
            state = self.service.get(state['conversation_id'])
            if not state['run'] or state['run']['status'] in ('SUCCEEDED', 'FAILED', 'WAITING_FOR_INPUT'):
                return state
            time.sleep(.01)
        self.fail('Generation did not settle')

    def send(self, state, text, key=None):
        return self.settle(self.service.message(state['conversation_id'], {'text': text, 'context': [],
                                            'expected_version': state['version']}, key))

    def test_advice_never_calls_the_terraform_subsystem(self):
        self.runs.create = Mock(side_effect=AssertionError('No generation for a knowledge question'))
        state = self.service.create({'text': 'EC2 và ECS khác nhau thế nào?'}, 'knowledge')
        self.assertIsNone(state['run'])
        self.assertEqual('advise', state['routes'][-1]['action'])
        self.assertIn('ECS', state['messages'][-1]['text'])
        self.runs.create.assert_not_called()

    def test_clarification_advice_preserves_pending_question_and_resumes(self):
        state = self.settle(self.service.create({'text': 'Tạo S3 private.'}, 's3'))
        run_id = state['run']['run_id']
        questions = state['run']['question_set']
        state = self.send(state, 'AWS region là gì?')
        self.assertEqual('advise', state['routes'][-1]['action'])
        self.assertEqual(questions, state['run']['question_set'])
        self.assertEqual([], self.runs.store.get(run_id)['answers'])
        state = self.send(state, 'Singapore')
        self.assertEqual('answer', state['routes'][-1]['action'])
        self.assertEqual(run_id, state['run']['run_id'])
        self.assertEqual('SUCCEEDED', state['run']['status'])
        self.assertEqual(1, sum(m.get('kind') == 'result' for m in state['messages']))

    def test_inspection_calls_project_tools_and_returns_symbolic_graph(self):
        state = self.service.create({'text': 'Read this Terraform:\n```hcl\nresource "aws_vpc" "main" { cidr_block = "10.0.0.0/16" }\n```'})
        self.assertEqual('inspect', state['routes'][-1]['action'])
        self.assertIsNone(state['run'])
        self.assertEqual(['aws_vpc.main'], state['project']['nodes'])
        self.assertTrue(state['project']['parsed'])
        self.assertIn('draft.zip', state['project']['artifacts'])

    def test_source_cost_tags_and_command_comments_are_data_for_inspection(self):
        text = '# Run terraform apply after review\nresource "aws_vpc" "main" { tags = { cost = "internal" } }'
        state = self.service.create({'text': text})
        self.assertEqual('inspect', state['routes'][-1]['action'])
        self.assertEqual(['aws_vpc.main'], state['project']['nodes'])
        self.assertIsNone(state['run'])

    def test_conversation_and_child_results_survive_repository_restart(self):
        state = self.settle(self.service.create({'text': 'Tạo S3 private ở Singapore.'}))
        other = AssistantService(ConversationRepository(self.path), self.tools, IntentRouter())
        restored = other.get(state['conversation_id'])
        self.assertEqual(state['messages'], restored['messages'])
        self.assertEqual(state['run']['artifacts'], restored['run']['artifacts'])

    def test_run_status_cannot_finish_before_its_result_is_synchronized(self):
        state = self.settle(self.service.create({'text': 'Tạo S3 private ở Singapore.'}))
        complete = self.runs.store.get(state['run']['run_id'])
        seed = {'messages': complete['messages'][:1], 'runs': [complete['run_id']],
                'active_run_id': complete['run_id'], 'run_cursor': 1}
        fresh, _ = self.service.repository.create({'test': 'read consistency'}, None, seed)
        pending = {**complete, 'status': 'GENERATING', 'stage': 'GENERATING', 'messages': complete['messages'][:1]}
        self.tools.active_run = Mock(side_effect=[pending, complete])
        first = self.service.get(fresh['conversation_id'])
        self.assertEqual('GENERATING', first['run']['status'])
        self.assertFalse(any(m.get('kind') == 'result' for m in first['messages']))
        second = self.service.get(fresh['conversation_id'])
        self.assertEqual('SUCCEEDED', second['run']['status'])
        self.assertTrue(any(m.get('kind') == 'result' for m in second['messages']))

    def test_idempotent_create_message_and_stale_version(self):
        first = self.service.create({'text': 'S3 là gì?'}, 'create-key')
        replay = self.service.create({'text': 'S3 là gì?'}, 'create-key')
        self.assertEqual(first['conversation_id'], replay['conversation_id'])
        body = {'text': 'EC2 và ECS khác nhau thế nào?', 'context': [], 'expected_version': first['version']}
        latest = self.service.message(first['conversation_id'], body, 'message-key')
        replay = self.service.message(first['conversation_id'], body, 'message-key')
        self.assertEqual(latest['messages'], replay['messages'])
        with self.assertRaises(RequestError) as error:
            self.service.message(first['conversation_id'], body, 'new-key')
        self.assertEqual('STALE_CONVERSATION', error.exception.code)
        with self.assertRaises(RequestError) as error:
            self.service.create({'text': 'different'}, 'create-key')
        self.assertEqual('IDEMPOTENCY_CONFLICT', error.exception.code)

    def test_concurrent_messages_have_one_owner_and_do_not_duplicate_model_calls(self):
        state = self.service.create({'text': 'S3 là gì?'})
        started, release = threading.Event(), threading.Event()
        router = Mock()
        def decide(*_args):
            started.set()
            release.wait(timeout=3)
            return Decision('advise', 'One response')
        router.decide.side_effect = decide
        self.service.router = router
        body = {'text': 'Explain more', 'context': [], 'expected_version': state['version']}
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(self.service.message, state['conversation_id'], body, 'slow')
            self.assertTrue(started.wait(timeout=2))
            try:
                with self.assertRaises(RequestError) as error:
                    self.service.message(state['conversation_id'], body, 'other')
                self.assertIn(error.exception.code, ('STALE_CONVERSATION', 'TURN_IN_PROGRESS'))
            finally:
                release.set()
            latest = future.result(timeout=3)
        self.assertEqual(1, router.decide.call_count)
        self.assertFalse(latest['busy'])

    def test_expired_turn_is_reported_instead_of_polling_forever_or_retrying_it(self):
        state = self.service.create({'text': 'S3 là gì?'})
        repository = self.service.repository
        claimed, _ = repository.claim(state['conversation_id'], state['version'], {'text': 'Explain more'}, 'interrupted')
        claimed['pending']['expires_at'] = '2000-01-01T00:00:00+00:00'
        with repository.connect() as db:
            db.execute('UPDATE assistant_conversations SET payload=? WHERE id=?',
                       (json.dumps(claimed), state['conversation_id']))
        self.service.router = Mock()
        with self.assertRaises(RequestError) as error:
            self.service.get(state['conversation_id'])
        self.assertEqual('TURN_INTERRUPTED', error.exception.code)
        self.service.router.decide.assert_not_called()

    def test_model_failure_releases_turn_and_never_assumes_generation_success(self):
        model = Mock()
        model.generate.side_effect = AgentError('MODEL_UNAVAILABLE', 'Model unavailable', retryable=False)
        self.service.router = IntentRouter(model)
        state = self.service.create({'text': 'Explain EC2'})
        self.assertIsNone(state['run'])
        self.assertFalse(state['busy'])
        self.assertEqual('MODEL_UNAVAILABLE', state['messages'][-1]['error']['code'])

    def test_invalid_router_decisions_only_fall_back_to_clarification(self):
        model = Mock()
        model.generate.return_value = {'action': 'shell', 'response': '', 'task_request': 'anything'}
        self.service.router = IntentRouter(model)
        state = self.service.create({'text': 'Please create infrastructure'})
        self.assertIsNone(state['run'])
        self.assertFalse(state['busy'])
        self.assertEqual(2, model.generate.call_count)
        self.assertEqual('fallback', state['routes'][-1]['source'])
        self.assertEqual('MODEL_OUTPUT_INVALID', state['routes'][-1]['warning_code'])

    def test_first_generation_preserves_verbatim_user_intent_and_language(self):
        model = Mock()
        model.generate.return_value = {'action': 'generate', 'response': '', 'task_request': 'Create a web server.'}
        self.service.router = IntentRouter(model)
        original = 'gio toi muon co 1 cai server de chay cai website cua toi'
        state = self.settle(self.service.create({'text': original}))
        self.assertEqual(original, self.runs.store.get(state['run']['run_id'])['text'])
        self.assertEqual('website_application', state['run']['question_set']['questions'][0]['id'])

    def test_ambiguous_addition_is_clarified_before_a_model_can_replace_the_run(self):
        state = self.settle(self.service.create({'text': 'Tạo S3 private ở Singapore.'}))
        previous = state['run']['run_id']
        model = Mock()
        model.generate.return_value = {'action': 'generate', 'task_request': 'Create private S3 in Tokyo.'}
        self.service.router = IntentRouter(model)
        latest = self.send(state, 'Tạo thêm một S3 private ở Tokyo.')
        self.assertEqual('advise', latest['routes'][-1]['action'])
        self.assertEqual([previous], latest['run_ids'])
        self.assertEqual(previous, latest['run']['run_id'])
        model.generate.assert_not_called()

    def test_router_uses_context_for_generation_and_rejects_arbitrary_tool_names(self):
        model = Mock()
        model.generate.return_value = {'action': 'generate', 'response': '', 'task_request': 'Create private S3 in Tokyo.'}
        self.service.router = IntentRouter(model)
        state = self.settle(self.service.create({'text': 'Create private S3 in Tokyo.'}))
        self.assertEqual('SUCCEEDED', state['run']['status'])
        self.assertIn('pending_question', model.generate.call_args.args[1])
        with self.assertRaises(AgentError):
            parse({'action': 'shell', 'response': '', 'task_request': 'rm -rf anything'})

    def test_router_only_defaults_unused_fields_and_keeps_operational_fields_required(self):
        self.assertEqual(Decision('advise', 'EC2 is a VM', source='model'),
                         parse({'action': 'advise', 'response': 'EC2 is a VM'}))
        self.assertEqual('Create S3', parse({'action': 'generate', 'task_request': 'Create S3'}).task_request)
        for invalid in ({'action': 'generate'}, {'action': 'advise'},
                        {'action': 'inspect', 'shell': 'arbitrary'},
                        {'action': 'advise', 'response': 'Hello', 'task_request': 'run something'}):
            with self.assertRaises(AgentError):
                parse(invalid)

    def test_router_repair_uses_specific_schema_feedback_without_running_bad_tasks(self):
        model = Mock()
        model.generate.side_effect = [
            {'action': 'generate', 'response': '', 'task_request': {'s3': True}},
            {'action': 'generate', 'response': '', 'task_request': 'Tạo S3 private ở Tokyo.'},
        ]
        decision = IntentRouter(model).decide('Tạo S3 private ở Tokyo.', {})
        self.assertEqual('generate', decision.action)
        self.assertEqual(2, model.generate.call_count)
        self.assertIn('nonempty plain STRING, not an object', model.generate.call_args.args[0])

    def test_existing_run_is_adopted_without_losing_chat_or_restarting_it(self):
        run = self.runs.create({'text': 'Tạo S3 private ở Singapore.'}, 'legacy')
        for _ in range(100):
            legacy = self.runs.store.get(run['run_id'])
            if legacy['status'] == 'SUCCEEDED': break
            time.sleep(.01)
        state = self.service.create({'text': 'Chi phí tháng bao nhiêu?', 'run_id': run['run_id'], 'context': []})
        self.assertEqual([run['run_id']], state['run_ids'])
        self.assertEqual('cost', state['routes'][-1]['action'])
        self.assertEqual('Tạo S3 private ở Singapore.', state['messages'][0]['text'])
        self.assertIn('Chưa có số tiền', state['messages'][-1]['text'])


if __name__ == '__main__':
    unittest.main()
