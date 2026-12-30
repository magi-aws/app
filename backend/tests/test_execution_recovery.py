"""Lost responses, interrupted commits, ownership and source evidence."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from iac_agent.costs.service import CostRepository, MonthlyCostService
from iac_agent.projects.repository import SQLiteProjectRepository
from iac_agent.projects.service import ProjectService
from iac_agent.service import RunService, RunStore
from iac_agent.workflow import Workflow
from iac_studio.assistant.repository import ConversationRepository
from iac_studio.assistant.requirements import build, with_evidence
from iac_studio.assistant.routing import IntentRouter
from iac_studio.assistant.service import AssistantService
from iac_studio.assistant.tools import AssistantTools
from iac_studio.budget import Limits
from iac_studio.contracts import RequestError
from iac_studio.engine.embedded import EmbeddedEngine
from iac_studio.identity import Actor, current_actor

REQUEST = 'Tạo S3 private ở Singapore.'


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        path = Path(self.temp.name) / 'app.sqlite'
        self.runs = RunService(RunStore(path), Workflow())
        self.addCleanup(self.runs.close)
        self.engine = EmbeddedEngine(self.runs, ProjectService(SQLiteProjectRepository(path)),
                                     MonthlyCostService(self.runs.store, CostRepository(path)))
        self.repo = ConversationRepository(path)
        self.service = AssistantService(self.repo, AssistantTools(self.engine), IntentRouter())

    def confirm(self, state):
        return self.service.message(state['conversation_id'], dict(text='tạo code', context=[],
                                                                    expected_version=state['card']['revision']))

    def test_lost_response_reads_back_receipt_without_creating_a_second_run(self):
        create = self.engine.create_run
        def lost(body, key):
            create(body, key)
            raise RequestError(503, 'ENGINE_UNAVAILABLE', 'response lost')
        self.engine.create_run = Mock(side_effect=lost)
        state = self.confirm(self.service.create({'text': REQUEST}, 'original'))
        self.assertTrue(state['action_receipt']['recovered'])
        self.assertIsNotNone(state['run'])
        self.assertEqual(1, self.engine.create_run.call_count)
        replay = self.service.create({'text': REQUEST}, 'original')
        self.assertEqual(state['run_ids'], replay['run_ids'])
        self.assertNotIn('key', state['action_receipt'])
        self.assertEqual(1, self.engine.create_run.call_count)

    def test_interrupted_app_commit_recovers_original_command_after_lease_expiry(self):
        state = self.service.create(dict(text=REQUEST))
        finish = self.repo.finish
        self.repo.finish = Mock(side_effect=OSError('interrupted commit'))
        self.engine.create_run = Mock(wraps=self.engine.create_run)
        with self.assertRaises(OSError): self.confirm(state)
        self.repo.finish = finish
        identifier = self.repo.list_owned()[0]['id']
        with self.repo.connect() as db:
            state = self.repo._read(db, identifier)
            state['pending']['expires_at'] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
            self.repo._save(db, state)
        result = self.service.get(identifier)
        self.assertFalse(result['busy'])
        self.assertTrue(result['action_receipt']['recovered'])
        self.assertEqual(1, self.engine.create_run.call_count)

    def test_absent_or_mismatched_receipt_never_replays_or_attaches_another_run(self):
        self.engine.create_run = Mock(side_effect=RequestError(503, 'ENGINE_UNAVAILABLE', 'offline'))
        state = self.confirm(self.service.create({'text': REQUEST}))
        self.assertEqual('unverified', state['action_receipt']['status'])
        self.engine.create_receipt = Mock(return_value={'action':'generate', 'status':'accepted',
            'run_id':'a'*32, 'request_sha256':'b'*64})
        state = self.service.get(state['conversation_id'])
        self.assertIsNone(state['run'])
        state = self.service.message(state['conversation_id'], {'text': REQUEST, 'context':[], 'expected_version':state['version']})
        state = self.confirm(state)
        self.assertEqual('ACTION_UNVERIFIED', state['messages'][-1]['error']['code'])
        self.assertEqual(1, self.engine.create_run.call_count)

    def test_foreign_owner_cannot_trigger_receipt_lookup(self):
        owner = current_actor.set(Actor('11111111-1111-4111-8111-111111111111', 'user'))
        try:
            self.engine.create_run = Mock(side_effect=RequestError(503, 'ENGINE_UNAVAILABLE', 'offline'))
            state = self.confirm(self.service.create({'text': REQUEST}))
        finally: current_actor.reset(owner)
        self.engine.create_receipt = Mock(side_effect=AssertionError('Foreign lookup'))
        foreign = current_actor.set(Actor('22222222-2222-4222-8222-222222222222', 'user'))
        try:
            with self.assertRaises(RequestError) as error: self.service.get(state['conversation_id'])
            self.assertEqual(404, error.exception.status)
        finally: current_actor.reset(foreign)
        self.engine.create_receipt.assert_not_called()

    def test_turn_budget_stops_model_schema_repair_before_another_call(self):
        model = Mock()
        model.generate.return_value = {'unrecognized': 'schema'}
        self.service.router = IntentRouter(model)
        self.service.budget_limits = Limits(1, 2, 60)
        state = self.service.create({'text': 'Explain AWS storage options'})
        self.assertEqual('BUDGET_EXHAUSTED', state['messages'][-1]['error']['code'])
        self.assertEqual(1, model.generate.call_count)
        self.assertEqual(1, state['execution_budget']['used']['model_calls'])


class RequirementTests(unittest.TestCase):
    def test_sources_stable_ids_and_versions_do_not_claim_implementation(self):
        messages = [{'role':'user','text':'Use Singapore'}, {'role':'assistant','text':'Use Tokyo'},
                    {'role':'user','text':'Use Frankfurt'}]
        brief = {'objective':'Use Singapore','objective_turn':1,
                 'decisions':{'region':{'value':'Singapore','source_turn':1}}}
        first = build(brief, messages)
        self.assertTrue(first['items'][0]['source_verified'])
        brief['decisions']['region'] = {'value':'Frankfurt','source_turn':2}
        second = build(brief, messages, first)
        self.assertEqual(first['items'][0]['id'], second['items'][0]['id'])
        self.assertEqual(2, second['items'][0]['version'])
        evidence = with_evidence(second, {'run_id':'a'*32,'status':'SUCCEEDED','report':{'checks':[{'id':'catalog','status':'PASS'}]}})
        self.assertEqual('NOT_EVALUATED', evidence['verification'])
        self.assertEqual('NOT_EVALUATED', evidence['items'][0]['verification'])
        brief['decisions']['region'] = {'value':'Tokyo','source_turn':1}
        self.assertFalse(build(brief, messages)['items'][0]['source_verified'])
