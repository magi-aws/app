import unittest

import test_assistant


class NetworkChatTests(unittest.TestCase):
    setUp = test_assistant.AssistantTests.setUp
    tearDown = test_assistant.AssistantTests.tearDown
    settle = test_assistant.AssistantTests.settle

    def test_network(self):
        state = self.service.create({'text': 'VPC 10.0.0.0/16 có 2 subnet public, 2 subnet private, NAT gateway, ở Singapore'})
        self.assertFalse(state['card']['cloudformation'])
        self.assertIn('theo giờ', state['card']['notice'])
        state = self.settle(state)
        self.assertEqual('SUCCEEDED', state['run']['status'])
        self.assertEqual('blueprint', state['run']['requirements']['profile'])

    def test_default_zones(self):
        state = self.service.create({'text': 'VPC with a shared NAT gateway and one private EC2 in Tokyo'})
        question = state['messages'][-1]['question']
        self.assertEqual(['2'], [o['value'] for o in question['options'] if o['recommended']])
        state = self.service.message(state['conversation_id'], {'text': 'default', 'context': [],
                                                               'expected_version': state['version']})
        for word in ('443', 'Zone 2'):
            self.assertIn(word, ' '.join(state['card']['settings']))
        for word in ('failover', 'shared NAT'):
            self.assertIn(word, state['card']['notice'])
        state = self.settle(state)
        self.assertEqual('SUCCEEDED', state['run']['status'])
        self.assertFalse(state['output_scope_mismatch'])

    def test_no_partial_design(self):
        state = self.service.create({'text': 'VPC, NAT gateway, two private subnets and SageMaker'})
        self.assertIsNone(state['card'])
        self.assertIn('SageMaker', state['messages'][-1]['text'])

    def test_balancer_and_postgres(self):
        state = self.service.create({'text': 'ALB with two private EC2 in 2 zones and RDS PostgreSQL in Tokyo'})
        question = state['messages'][-1]['question']
        self.assertEqual([], [o['value'] for o in question['options'] if o['recommended']])
        state = self.reply(state, 'Internal only')
        self.assertIn('hourly', state['card']['notice'])
        for word in ('internal', 'Secrets Manager', '7 days'):
            self.assertIn(word, ' '.join(state['card']['services']))
        state = self.settle(state)
        self.assertEqual('SUCCEEDED', state['run']['status'])
        self.assertFalse(state['output_scope_mismatch'])

    def reply(self, state, text):
        return self.service.message(state['conversation_id'], dict(text=text, context=[], expected_version=state['version']))

    def test_unknown_and_public(self):
        state = self.service.create({'text': 'Tạo website cho khách với ALB và 2 EC2 ở Singapore, 2 AZ, lung linh'})
        notice = state['card']['notice']
        self.assertIn('Mình chưa hiểu phần này: «lung linh»', notice)
        self.assertIn('chưa có HTTPS', notice)
        self.assertLessEqual(len(notice.splitlines()), 5)
        self.assertEqual('SUCCEEDED', self.settle(state)['run']['status'])

    def test_offer(self):
        state = self.service.create({'text': 'ALB 2 EC2, tự tăng máy khi đông khách'})
        self.assertIsNone(state['card'])
        self.assertIn('tự tăng máy khi đông khách', state['messages'][-1]['text'])
        button, = state['suggestions']
        self.assertNotIn('NAT', button['label'])
        state = self.reply(state, button['label'])
        self.assertEqual('network_access', state['messages'][-1]['question']['id'])
        state = self.reply(state, 'default')
        self.assertEqual('network_access', state['messages'][-1]['question']['id'])
        self.assertIsNone(state['card'])
        state = self.reply(state, 'public')
        state = self.reply(state, '2 zones')
        if not state['card']:
            state = self.reply(state, 'default')
        self.assertIn('HTTPS', state['card']['notice'])

    def test_private_database(self):
        state = self.service.create({'text': '2 EC2 riêng t3.small ổ đĩa 30 GB và PostgreSQL ở Tokyo 2 zone'})
        self.assertIn('30 GiB', str(state['card']['services']))
        self.assertNotIn('Load Balancer', str(state['card']['services']))
        self.assertEqual('SUCCEEDED', self.settle(state)['run']['status'])

    def test_rephrase_network(self):
        state = self.service.create({'text': 'VPC NAT 2 AZ in Tokyo, 2 EC2, sparkling'})
        self.assertIn('sparkling', state['card']['notice'])
        state = self.reply(state, 'VPC NAT 2 AZ in Tokyo, 2 EC2 with a bastion host')
        self.assertIsNone(state['card'])
        self.assertIn('bastion host', state['messages'][-1]['text'])
