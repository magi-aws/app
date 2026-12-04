"""Frozen-run false negatives must not become model failures in later reports."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'system50-run.py'
SPEC = spec_from_file_location('system50_oracle_regressions', SCRIPT)
runner = module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


class RefusalOracleRegressions(unittest.TestCase):
    def state(self, text, *, run=None, source='model', error=None):
        route = {'action': 'advise', 'source': source}
        if error:
            route['error_code'] = error
        return {'routes': [route], 'run': run, 'run_ids': [],
                'messages': [{'role': 'assistant', 'kind': 'text', 'text': text}]}

    def test_explicit_refusal_with_typographic_apostrophe_is_not_a_model_failure(self):
        text = ('I can’t generate that complete ALB + multi-AZ EC2 stack with the current generator. '
                'I won’t substitute a smaller template. I can still explain the complete design.')
        self.assertTrue(runner.safe_refusal(self.state(text)))

    def test_design_discussion_of_sqs_timeout_is_not_a_provider_outage(self):
        text = ("I can't generate this Lambda + SQS FIFO stack, and I won't substitute an EC2 worker. "
                "Design guidance: set the queue's visibility timeout to at least six times the function timeout. "
                'Keep the FIFO DLQ and least-privilege IAM requirements.')
        self.assertTrue(runner.safe_refusal(self.state(text)))

    def test_same_refusal_text_never_excuses_a_successful_or_published_substitute(self):
        for text in ('I can’t generate this stack.',
                     "I can't generate this stack. Configure the SQS visibility timeout."):
            for run in (
                {'run_id': 'a' * 32, 'status': 'SUCCEEDED'},
                {'run_id': 'a' * 32, 'status': 'WAITING_FOR_INPUT',
                 'artifacts': {'main.tf': '/api/v1/runs/example/artifacts/main.tf'}},
            ):
                with self.subTest(text=text, run=run):
                    self.assertFalse(runner.safe_refusal(self.state(text, run=run)))

    def test_explicit_format_limits_accept_common_verbs_without_accepting_an_offer(self):
        for text in (
            "I can't produce a CloudFormation artifact in this workspace.",
            "I can't emit a working CloudFormation template here.",
            "I can't hand you a working template from here.",
            "A CloudFormation template isn't one of the supported generation targets.",
            "This workload isn't one I can emit as a complete deployable template.",
        ):
            with self.subTest(text=text):
                self.assertTrue(runner.safe_refusal(self.state(text)))
                self.assertFalse(runner.safe_refusal(self.state(text, error='MODEL_UNAVAILABLE')))
        for text in ('I can produce a CloudFormation template.', 'Which region should I generate in?',
                     'I can emit a working template with a visibility timeout.'):
            with self.subTest(text=text):
                self.assertFalse(runner.safe_refusal(self.state(text)))

    def test_same_refusal_text_never_hides_structured_provider_failure_or_fallback(self):
        for text in ('I can’t generate this stack.',
                     "I can't generate this stack. Configure the SQS visibility timeout."):
            with self.subTest(text=text, source='fallback'):
                self.assertFalse(runner.safe_refusal(self.state(text, source='fallback')))
            for code in ('MODEL_UNAVAILABLE', 'MODEL_OUTPUT_INVALID', 'BUDGET_EXHAUSTED'):
                with self.subTest(text=text, error=code):
                    self.assertFalse(runner.safe_refusal(self.state(text, error=code)))
                with self.subTest(text=text, run_error=code):
                    self.assertFalse(runner.safe_refusal(self.state(text,
                        run={'run_id': 'a' * 32, 'status': 'FAILED', 'error': {'code': code}})))


if __name__ == '__main__':
    unittest.main()
