"""Follow-up answers use the latest saved estimate rather than invented prices."""

from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock

from iac_agent.costs.planning import DEFAULT_USAGE
from iac_agent.costs.service import CostRepository, MonthlyCostService
from iac_agent.service import RunService, RunStore
from iac_agent.workflow import Workflow
from iac_studio.chat import _answer


class CostChatTests(unittest.TestCase):
    def test_model_receives_latest_cost_and_fixture_does_not_invent_prices(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'runs.sqlite'
            service = RunService(RunStore(database), Workflow())
            try:
                created = service.create({'text': 'Tạo S3 private ở Singapore.'}, None)
                run_id = created['run_id']
                for _ in range(1500):
                    run = service.store.get(run_id)
                    if run['status'] == 'SUCCEEDED':
                        break
                    time.sleep(.01)
                self.assertEqual('SUCCEEDED', run['status'])
                costs = MonthlyCostService(service.store, CostRepository(database),
                    estimator=lambda plan: plan | {'status': 'PARTIAL', 'monthly_subtotal': '12.34'})
                costs.calculate(run_id, {'usage': DEFAULT_USAGE | {'s3_storage_gb': 500}}, 'cost-key')
                body = {'text': 'What is the monthly cost?', 'expected_run_version': run['run_version'], 'context': []}
                first = _answer(service, run_id, body, 'chat-fixture', costs)
                self.assertIn('USD 12.34', first['messages'][-1]['text'])
                self.assertIn('chưa phải toàn bộ chi phí', first['messages'][-1]['text'])
                model = Mock()
                model.generate.return_value = {'text': 'The saved partial subtotal is USD 12.34.'}
                service.workflow.model = model
                body['expected_run_version'] = first['run_version']
                _answer(service, run_id, body, 'chat-model', costs)
                prompt, context = model.generate.call_args.args
                self.assertIn('Never invent a price', prompt)
                self.assertEqual('12.34', context['monthly_cost_estimate']['monthly_subtotal'])
                self.assertEqual(500, context['monthly_cost_estimate']['usage']['s3_storage_gb'])
            finally:
                service.close()
