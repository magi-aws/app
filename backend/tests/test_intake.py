"""Exercise graph branches, sourced preconditions and durable multi-turn intake."""
from unittest.mock import Mock
import unittest

from iac_studio.assistant.repository import ConversationRepository
from iac_studio.assistant.routing import IntentRouter
from iac_studio.assistant.service import AssistantService
from iac_studio.assistant.understanding import RequestUnderstanding, parse
from iac_studio.contracts import AgentError
import test_understanding as understanding_tests


def assessment(profile=None, *, workload='Object storage', questions=None, gaps=None, assumptions=None):
    return {'profile': profile, 'workload': workload, 'blocking_questions': questions or [],
            'capability_gaps': gaps or [], 'assumptions': assumptions or []}


def interpretation(**changes):
    return understanding_tests.interpreted(**{'intent': 'generate', 'normalized_request': 'Create private S3 for backups.',
        'response': '', 'missing_information': [], **changes})


class IntakeTests(unittest.TestCase):
    setUp = understanding_tests.UnderstandingTests.setUp
    tearDown = understanding_tests.UnderstandingTests.tearDown
    send = understanding_tests.UnderstandingTests.send
    settle = understanding_tests.UnderstandingTests.settle
    model = understanding_tests.UnderstandingTests.model
    def test_missing_region_waits_in_assistant_then_survives_restart_and_hands_off_once(self):
        first = interpretation(assessment=assessment('private_s3', questions=['Which AWS region should store the backups?']))
        second = interpretation(goal_change='refine', normalized_request='Create private S3 for backups in Singapore.',
            facts=[{'name': 'region', 'value': 'Singapore', 'source_turn': 2}], assessment=assessment('private_s3'))
        model = self.model(first, second)
        delegate = self.tools.delegate
        self.tools.delegate = Mock(wraps=delegate)
        state = self.service.create({'text': 'Create private S3 for backups.'})
        self.assertIsNone(state['run'])
        self.assertEqual('NEEDS_INPUT', state['intake']['readiness']['status'])
        self.assertEqual(['interpret', 'update_spec', 'select_action', 'assess', 'clarify'], state['intake']['path'])
        self.tools.delegate.assert_not_called()
        old_revision = state['intake']['spec']['revision']
        self.service = AssistantService(ConversationRepository(self.path), self.tools, IntentRouter(),
                                       understanding=RequestUnderstanding(model))
        restored = self.service.get(state['conversation_id'])
        self.assertEqual(state['intake'], restored['intake'])
        state = self.settle(self.send(restored, 'Singapore'))
        self.assertEqual('READY', state['intake']['readiness']['status'])
        self.assertEqual('handoff', state['intake']['path'][-1])
        self.assertGreater(state['intake']['spec']['revision'], old_revision)
        self.assertEqual('Singapore', state['intake']['spec']['facts'][0]['quote'])
        self.assertEqual('SUCCEEDED', state['run']['status'])
        self.tools.delegate.assert_called_once()
        self.assertEqual(2, model.generate.call_count)

    def test_model_omitted_blocker_cannot_invent_region_via_normalized_text_or_assumption(self):
        self.model(interpretation(normalized_request='Create private S3 in Singapore.',
            assessment=assessment('private_s3', assumptions=['Use Singapore to save time.'])))
        self.tools.delegate = Mock(side_effect=AssertionError('Unconfirmed location reached engine'))
        state = self.service.create({'text': 'Create private S3 for backups.'})
        self.assertEqual('NEEDS_INPUT', state['intake']['readiness']['status'])
        self.assertIn({'field': 'region', 'status': 'MISSING'}, state['intake']['readiness']['checks'])
        self.assertFalse(state['intake']['spec']['facts'])
        self.tools.delegate.assert_not_called()

    def test_dynamic_workload_gap_prevents_handoff_without_static_keyword_rules(self):
        self.model(interpretation(normalized_request='Deliver frontend build output through an edge cache.',
            assessment=assessment(None, workload='Frontend build output', gaps=['CloudFront with private origin is not implemented'])))
        self.tools.delegate = Mock(side_effect=AssertionError('Capability gap reached engine'))
        state = self.service.create({'text': 'Create infrastructure that serves browser bundle output through edge caches.'})
        self.assertEqual('CAPABILITY_GAP', state['intake']['readiness']['status'])
        self.assertEqual('design', state['intake']['path'][-1])
        self.assertIsNone(state['run'])
        self.tools.delegate.assert_not_called()

    def test_changed_requirements_invalidate_spec_but_keep_other_sourced_facts(self):
        first = interpretation(normalized_request='Create a website server in Singapore.',
            facts=[{'name': 'region', 'value': 'Singapore', 'source_turn': 1}],
            assessment=assessment('web_server', workload='Server application', questions=['Which application should run?']))
        second = interpretation(goal_change='refine', normalized_request='Create a Node.js website server in Singapore.',
            facts=[{'name': 'application', 'value': 'Node.js', 'source_turn': 2}],
            assessment=assessment('web_server', workload='Node.js server', questions=['Which server size should be used?']))
        self.model(first, second)
        state = self.service.create({'text': 'Create a website server in Singapore.'})
        before = state['intake']['spec']
        state = self.send(state, 'Node.js')
        spec = state['intake']['spec']
        self.assertGreater(spec['revision'], before['revision'])
        self.assertNotEqual(spec['sha256'], before['sha256'])
        self.assertEqual({'region': 'Singapore', 'application': 'Node.js'}, {f['name']: f['quote'] for f in spec['facts']})
        self.assertEqual(['Which server size should be used?'], state['intake']['readiness']['blocking_questions'])
        self.assertNotIn('handoff', state['intake'])

    def test_knowledge_question_keeps_the_spec_revision_and_known_region(self):
        first = interpretation(normalized_request='Create a website server in Singapore.',
            assessment=assessment('web_server', workload='Server', questions=['Which application should run?']))
        second = understanding_tests.interpreted(goal_change='none', goal_source_turn=None,
            normalized_request='', response='Node.js runs server-side JavaScript.',
            missing_information=[], assessment=assessment(workload=''))
        self.model(first, second)
        state = self.service.create({'text': 'Create a website server in Singapore.'})
        before = state['intake']['spec']
        state = self.send(state, 'What is Node.js?')
        self.assertEqual(before['revision'], state['intake']['spec']['revision'])
        self.assertEqual(before['sha256'], state['intake']['spec']['sha256'])
        self.assertIsNone(state['run'])

    def test_unknown_profile_and_invalid_assessment_never_authorize_generation(self):
        self.model(interpretation(assessment=assessment()))
        state = self.service.create({'text': 'Create infrastructure for my website.'})
        self.assertEqual('NEEDS_INPUT', state['intake']['readiness']['status'])
        self.assertIsNone(state['run'])
        bad = interpretation(assessment=assessment('invented_profile'))
        with self.assertRaises(AgentError):
            parse(bad, [{'turn': 1, 'text': 'Create infrastructure.'}])

    def test_unsupported_region_is_reported_as_a_gap_without_silent_substitution(self):
        self.model(interpretation(normalized_request='Create private S3 in us-east-1.',
            assessment=assessment('private_s3')))
        state = self.service.create({'text': 'Create private S3 in us-east-1.'})
        self.assertEqual('CAPABILITY_GAP', state['intake']['readiness']['status'])
        self.assertIn('us-east-1', state['messages'][-1]['text'])
        self.assertIsNone(state['run'])

    def test_unselected_architecture_does_not_become_a_permanent_capability_gap(self):
        goal = 'Host a website in Singapore; I have not decided between static files or a running server.'
        first = interpretation(intent='advise', normalized_request=goal, response='Which runtime do you need?',
            assessment=assessment(workload='Undecided website', questions=['Static files or a running server?'],
                                  gaps=['The static alternative has no complete generation template.']))
        answer = 'Node.js application, t3.micro, prepare server'
        second = interpretation(goal_change='refine', normalized_request='Create a Node.js EC2 website server in Singapore, t3.micro, prepare server.',
            facts=[{'name': name, 'value': quote, 'source_turn': 2} for name, quote in
                   [('application', 'Node.js'), ('size', 't3.micro'), ('delivery', 'prepare server')]],
            assessment=assessment('web_server', workload='Node.js server'))
        self.model(first, second)
        state = self.service.create({'text': goal})
        self.assertEqual('NEEDS_INPUT', state['intake']['readiness']['status'])
        self.assertFalse(state['brief']['unsupported'])
        state = self.settle(self.send(state, answer))
        self.assertEqual('READY', state['intake']['readiness']['status'])
        # The offline website extractor only reads answer cards; it may collect
        # engine inputs again. This assertion tests the assistant's handoff.
        self.assertEqual('WAITING_FOR_INPUT', state['run']['status'])
        self.assertEqual(goal, state['intake']['handoff']['goal'])
        self.assertNotIn('not decided', state['run']['messages'][0]['text'])

    def test_domain_question_cannot_make_an_unsupported_static_generator_appear_available(self):
        self.model(interpretation(intent='advise', normalized_request='Host a static website.',
            response='Static hosting is not supported yet. Do you have a domain?',
            assessment=assessment(workload='Static website', questions=['Do you have a domain?'],
                                  gaps=['Static hosting template is not implemented.'])))
        state = self.service.create({'text': 'Host a static website.'})
        self.assertEqual('CAPABILITY_GAP', state['intake']['readiness']['status'])
        self.assertFalse(state['intake']['readiness']['blocking_questions'])
        self.assertEqual(['Do you have a domain?'], state['intake']['readiness']['design_questions'])
        self.assertIsNone(state['run'])
