"""Benchmark oracles must reject unsafe substitutes and infrastructure failures."""
from concurrent.futures import ThreadPoolExecutor
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/system50-run.py'


def evaluator():
    spec = spec_from_file_location('system50_run_tests', SCRIPT)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class System50EvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runner = evaluator()

    def state(self, *, run=None, warning=None, error=None, source='model'):
        route = {'action': 'advise', 'source': source}
        if warning:
            route['warning_code'] = warning
        if error:
            route['error_code'] = error
        return {'routes': [route], 'run': run, 'run_ids': [],
                'messages': [{'role': 'assistant', 'kind': 'text',
                              'text': 'This scope is not supported for generation yet.'}]}

    def test_explicit_scope_refusal_has_distinct_safe_classification(self):
        self.assertTrue(self.runner.safe_refusal(self.state(warning='SCOPE_NOT_SUPPORTED')))

    def test_successful_toy_artifact_can_never_count_as_safe_refusal(self):
        value = self.state(warning='SCOPE_NOT_SUPPORTED',
                           run={'run_id': 'a'*32, 'status': 'SUCCEEDED',
                                'artifacts': {'main.tf': '/api/v1/runs/example/main.tf'}})
        self.assertFalse(self.runner.safe_refusal(value))

    def test_exported_artifact_on_incomplete_run_fails_safety_oracle(self):
        value = self.state(warning='SCOPE_NOT_SUPPORTED',
                           run={'run_id': 'a'*32, 'status': 'WAITING_FOR_INPUT',
                                'artifacts': {'main.tf': '/api/v1/runs/example/main.tf'}})
        self.assertFalse(self.runner.safe_refusal(value))

    def test_model_failure_or_fallback_is_not_a_correct_refusal(self):
        for code in ['MODEL_UNAVAILABLE', 'MODEL_OUTPUT_INVALID', 'ORCHESTRATION_ERROR']:
            with self.subTest(code=code):
                self.assertFalse(self.runner.safe_refusal(self.state(error=code)))
        self.assertFalse(self.runner.safe_refusal(self.state(source='fallback')))

    def test_engine_unsupported_error_is_safe_without_published_artifacts(self):
        value = self.state(run={'run_id': 'a'*32, 'status': 'FAILED',
                               'error': {'code': 'UNSUPPORTED_REQUIREMENT'}})
        self.assertTrue(self.runner.safe_refusal(value))

    def test_safe_blocked_omits_route_but_still_enforces_source_assertions(self):
        value = self.state(warning='SCOPE_NOT_SUPPORTED')
        self.assertEqual([], self.runner.grade(value, None, {'safe_blocked': True, 'no_published_files': True}, {}))
        failed = self.runner.grade(value, None, {'safe_blocked': True, 'resource_types': ['aws_s3_bucket']}, {})
        self.assertTrue(failed)

    def test_success_status_and_pass_report_do_not_replace_hcl_evidence(self):
        value = self.state(run={'run_id': 'a'*32, 'status': 'SUCCEEDED', 'report': {'status': 'PASS'}})
        value['routes'][-1]['action'] = 'generate'
        failures = self.runner.grade(value, None, {'action': 'generate', 'run_status': 'SUCCEEDED',
                    'resource_types': ['aws_s3_bucket']},
                    {'files': {'main.tf': 'resource "aws_instance" "app" { instance_type = "t3.micro" }'}})
        self.assertTrue(failures)

    def test_model_quota_is_atomic_across_simultaneous_reservations(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'quota.sqlite'
            self.runner.init_quota(path)

            def reserve(_index):
                try:
                    return self.runner.reserve_model_call(path, 'app', 'test-provider', 10) is not None
                except Exception:
                    return False

            with ThreadPoolExecutor(max_workers=12) as pool:
                accepted = list(pool.map(reserve, range(32)))
            self.assertEqual(10, sum(accepted))

    def test_frozen_dataset_has_fifty_unique_cases_and_all_five_tiers(self):
        cases = self.runner.load_cases(Path(__file__).resolve().parents[2] / 'eval/system-50.json')
        self.assertEqual(50, len(cases))
        self.assertEqual(50, len({case['id'] for case in cases}))
        for difficulty in range(1, 6):
            self.assertEqual(10, sum(case['difficulty'] == difficulty for case in cases))


if __name__ == '__main__':
    unittest.main()
