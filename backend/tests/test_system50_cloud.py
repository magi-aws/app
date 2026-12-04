"""Offline checks for cloud evidence integrity, privacy and reported token usage."""
from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'system50-cloud.py'
SPEC = importlib.util.spec_from_file_location('system50_cloud', SCRIPT)
cloud = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cloud)


def valid_tree():
    return [
        {'id': 'root', 'name': 'assistant.turn', 'parent_run_ids': [],
         'trace_id': 'cloud-trace', 'thread_id': 'conversation'},
        {'id': 'child', 'name': 'engine.request', 'parent_run_ids': ['root'],
         'trace_id': 'cloud-trace', 'thread_id': 'conversation'},
        {'id': 'grandchild', 'name': 'mcp.call', 'parent_run_ids': ['root', 'child'],
         'trace_id': 'cloud-trace', 'thread_id': 'conversation'},
    ]


class CloudEvidenceTests(unittest.TestCase):
    def test_sanitizer_removes_configured_and_inline_secrets_but_preserves_evidence(self):
        configured_secret = 'cloud-private-configured-key'
        environment_secret = 'environment-private-token'
        with patch.dict(os.environ, {'IAC_ENGINE_TOKEN': environment_secret}, clear=True):
            sanitize = cloud.Sanitizer({'LANGSMITH_API_KEY': configured_secret,
                                       'LANGSMITH_PROJECT': 'visible-project', 'OPTIONAL': None})
            result = sanitize({
                'outputs': {'response': f'Result {configured_secret} {environment_secret}',
                            'reasoning_content': 'hidden model reasoning'},
                'facts': [{'field': 'api_key', 'value': 'private-fact-value'}],
                'authorization': 'Bearer private-header',
                'detail': 'password=inline-private-password',
                'prompt_tokens': 12,
                'project': 'visible-project',
            })
        serialized = json.dumps(result)
        for secret in (configured_secret, environment_secret, 'hidden model reasoning',
                       'private-fact-value', 'private-header', 'inline-private-password'):
            self.assertNotIn(secret, serialized)
        self.assertEqual(12, result['prompt_tokens'])
        self.assertEqual('visible-project', result['project'])
        self.assertIn('[REDACTED]', result['outputs']['response'])

    def test_single_root_child_grandchild_accepts_complete_ancestor_lists(self):
        self.assertEqual([], cloud.tree_check(valid_tree(), 'conversation'))

    def test_missing_ancestor_is_not_mistaken_for_verified_delivery(self):
        spans = valid_tree()
        spans.pop(1)
        self.assertIn('MISSING_ANCESTOR', cloud.tree_check(spans, 'conversation'))

    def test_self_parent_cycle_is_rejected_even_when_all_ids_exist(self):
        spans = valid_tree()
        spans[1]['parent_run_ids'] = ['root', 'child']
        self.assertIn('PARENT_CYCLE', cloud.tree_check(spans, 'conversation'))

    def test_thread_mismatch_and_second_root_are_rejected(self):
        spans = valid_tree()
        spans[2]['thread_id'] = 'different-conversation'
        self.assertIn('THREAD_MISMATCH', cloud.tree_check(spans, 'conversation'))
        second_root = deepcopy(spans[0])
        second_root['id'] = 'unrelated-root'
        spans = valid_tree() + [second_root]
        self.assertIn('EXPECTED_SINGLE_ASSISTANT_ROOT', cloud.tree_check(spans, 'conversation'))

    def test_only_llm_usage_is_summed_with_missing_counts_explicit(self):
        spans = [
            {'name': 'assistant.turn', 'run_type': 'chain',
             'prompt_tokens': 1200, 'completion_tokens': 800, 'total_tokens': 2000},
            {'name': 'mcp.call', 'run_type': 'tool',
             'prompt_tokens': 500, 'completion_tokens': 500, 'total_tokens': 1000},
            {'name': 'model.generate', 'run_type': 'LLM',
             'prompt_tokens': 7, 'completion_tokens': 3, 'total_tokens': 10},
            {'name': 'model.generate', 'run_type': 'llm', 'prompt_tokens': 5},
            {'name': 'model.generate', 'run_type': 'llm',
             'prompt_tokens': -1, 'completion_tokens': True, 'total_tokens': '20'},
        ]
        result = cloud.usage(spans)
        self.assertEqual(3, result['llm_spans'])
        self.assertEqual(12, result['prompt_tokens'])
        self.assertEqual(3, result['completion_tokens'])
        self.assertEqual(10, result['total_tokens'])
        self.assertEqual(1, result['llm_spans_missing_prompt_tokens'])
        self.assertEqual(2, result['llm_spans_missing_completion_tokens'])
        self.assertEqual(2, result['llm_spans_missing_total_tokens'])
        self.assertIsNone(cloud.usage(spans[:2])['total_tokens'])

    def test_decoded_and_response_evidence_preserve_actual_structured_outputs(self):
        output = {'action': 'advise', 'response': 'Ask about the required AWS region.',
                  'task_request': None}
        encoded = json.dumps(json.dumps(output))
        self.assertEqual(output, cloud.decoded(encoded))
        self.assertEqual('plain response text', cloud.decoded('plain response text'))
        self.assertIsNone(cloud.decoded(None))
        evidence = cloud.responses([
            {'id': 'model', 'name': 'model.generate', 'run_type': 'llm',
             'status': 'success', 'outputs': json.dumps(output)},
            {'id': 'router', 'name': 'router.decision', 'run_type': 'chain',
             'outputs': output},
            {'id': 'tool', 'name': 'mcp.call', 'run_type': 'tool',
             'outputs': {'text': 'Documentation evidence'}},
        ])
        self.assertEqual(output, evidence['model_outputs'][0]['outputs'])
        self.assertEqual(output, evidence['router_outputs'][0]['outputs'])
        self.assertEqual(1, len(evidence['model_outputs']))
        self.assertEqual(1, len(evidence['router_outputs']))


if __name__ == '__main__':
    unittest.main()
