"""Evaluation assertions must catch incorrect source even when a workflow reports success."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from iac_studio.assistant.evaluation import _grade, load_cases


class AssistantEvaluationTests(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
