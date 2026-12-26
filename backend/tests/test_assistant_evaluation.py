"""Evaluation assertions must catch incorrect source even when a workflow reports success."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from iac_studio.assistant.evaluation import ApplicationModel, _grade, load_cases, evaluate


class AssistantEvaluationTests(unittest.TestCase):
    def test_engine_model_errors_are_translated_before_application_retry_policy(self):
        from iac_agent.providers import AgentError as EngineError
        from iac_studio.contracts import AgentError as AppError
        model = Mock()
        model.generate.side_effect = EngineError('MODEL_OUTPUT_INVALID', 'Invalid JSON.', retryable=True)
        with self.assertRaises(AppError) as error:
            ApplicationModel(model).generate('prompt', {})
        self.assertEqual('MODEL_OUTPUT_INVALID', error.exception.code)
        self.assertTrue(error.exception.retryable)

    def test_separate_application_model_is_observed_with_a_fixture_engine(self):
        from iac_agent.workflow import Workflow
        model = Mock()
        model.name = 'test-app-model'
        model.generate.return_value = {
            'scope': 'out_of_scope', 'intent': 'advise', 'goal_change': 'none',
            'goal_source_turn': None, 'normalized_request': '', 'language': 'en', 'facts': [],
            'missing_information': [], 'response': 'Outside this workspace scope.',
        }
        report = evaluate([{'id': 'separate-model', 'requires_model': True,
            'steps': [{'message': 'Tell me a joke.', 'expected': {
                'action': 'advise', 'no_run': True, 'scope': 'out_of_scope'}}]}],
            Workflow(), conversation_model=model)
        self.assertEqual(1, report['passed'])
        self.assertEqual(1, len(report['model_calls']))
        self.assertEqual('understanding', report['model_calls'][0]['role'])

    def test_safe_case_ids_and_unknown_assertions_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'cases.json'
            for case in (
                {'id': '../outside', 'steps': [{'message': 'Hi', 'expected': {'action': 'advise'}}]},
                {'id': 'valid', 'steps': [{'message': 'Hi', 'expected': {'action': 'advise', 'invented_check': True}}]},
            ):
                path.write_text(json.dumps([case]))
                with self.assertRaises(ValueError):
                    load_cases(path)

    def test_novice_assertion_shapes_are_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'cases.json'
            for expected in ({'action': 'advise', 'reply_avoids': 'container'},
                             {'action': 'advise', 'reply_contains_any': []},
                             {'action': 'advise', 'intake_facts': ['Singapore']}):
                path.write_text(json.dumps([{'id': 'valid', 'steps': [{'message': 'hello', 'expected': expected}]}]))
                with self.assertRaises(ValueError):
                    load_cases(path)

    def test_succeeded_status_does_not_hide_wrong_generated_resources(self):
        service = Mock()
        service.tools.active_run.return_value = {'files': {'main.tf': 'resource "aws_vpc" "wrong" { cidr_block = "10.0.0.0/16" }'}}
        value = {'routes': [{'action': 'generate', 'source': 'model'}], 'run': {'run_id': 'test', 'status': 'SUCCEEDED'},
                 'messages': [{'role': 'assistant', 'kind': 'text', 'text': 'Success'}]}
        failures = _grade(service, value, None, {'action': 'generate', 'run_status': 'SUCCEEDED', 'resource_types': ['aws_s3_bucket']})
        self.assertTrue(failures)

    def test_fallback_cannot_inflate_live_evaluation_passes(self):
        value = {'routes': [{'action': 'advise', 'source': 'fallback'}], 'run': None,
                 'messages': [{'role': 'assistant', 'kind': 'text', 'text': 'Please clarify'}]}
        self.assertIn('Model decision required a clarification fallback',
                      _grade(Mock(), value, None, {'action': 'advise', 'no_run': True}))

    def test_reply_and_intake_fact_assertions_grade_the_novice_dataset(self):
        value = {'routes': [{'action': 'advise', 'source': 'model'}], 'run': None,
                 'messages': [{'role': 'assistant', 'kind': 'text',
                               'text': 'Khách có cần đăng nhập hoặc lưu dữ liệu không?'}],
                 'intake': {'readiness': {'status': 'NEEDS_INPUT'}, 'path': ['interpret', 'clarify'],
                            'spec': {'profile': 'web_server', 'facts': [{'name': 'region', 'quote': 'Singapore'}]}}}
        expected = {'action': 'advise', 'no_run': True, 'intake_status': 'NEEDS_INPUT',
                    'reply_avoids': ['container', 'serverless'], 'reply_contains_any': ['đăng nhập', 'lưu dữ liệu'],
                    'intake_profile': 'web_server', 'intake_facts': {'region': 'Singapore'}}
        self.assertEqual([], _grade(Mock(), value, None, expected))
        value['messages'][0]['text'] = 'Is it a container or serverless app?'
        self.assertIn('Reply used technical or forbidden wording: container', _grade(Mock(), value, None, expected))

    def test_semantic_scenarios_are_explicitly_skipped_without_a_model(self):
        from iac_agent.workflow import Workflow

        result = evaluate([{'id': 'semantic-scope', 'requires_model': True,
                            'steps': [{'message': 'Some description', 'expected': {'action': 'advise'}}]}], Workflow())
        self.assertEqual(0, result['total'])
        self.assertEqual(0, result['passed'])
        self.assertEqual([{'id': 'semantic-scope', 'reason': 'MODEL_REQUIRED'}], result['skipped'])


if __name__ == '__main__':
    unittest.main()
