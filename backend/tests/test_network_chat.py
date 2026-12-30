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

    def test_unsupported_plan_does_not_request_a_cidr(self):
        from iac_studio.assistant.brief import planning_reply
        reply = planning_reply(dict(language='vi', regions=['ap-southeast-1'], unsupported=['EKS']), 'EKS')
        self.assertIn('Singapore', reply)
        self.assertIn('EKS', reply)
        self.assertIn('VPC', reply)
        self.assertNotIn('CIDR', reply)

    def test_scope_and_region(self):
        for text, words in [
            ('How do I buy a domain?', ['cannot buy', 'HTTPS']),
            ('How do I install my app?', ['infrastructure', 'AWS']),
            ('thời tiết hôm nay', ['thời tiết', 'AWS']),
            ('Mình muốn triển khai mã nguồn ứng dụng của mình lên AWS', ['tự cài', 'máy chủ']),
            ('EC2 và ECS khác nhau thế nào?', ['docs.aws.amazon.com/AWSEC2/', 'docs.aws.amazon.com/AmazonECS/']),
            ('Upload ảnh lên S3, tự chạy Lambda để thu nhỏ rồi lưu sang bucket khác, lỗi thì gửi vào SQS',
             ['Lambda', 'S3 riêng tư', 'EC2 cùng hàng đợi SQS']),
            ('API Gateway, Lambda, DynamoDB, đăng nhập bằng Cognito ở Singapore',
             ['Lambda, Cognito, DynamoDB', 'Singapore', 'EC2']),
        ]:
            with self.subTest(text=text):
                state = self.service.create(dict(text=text))
                self.assertIsNone(state['card'])
                for word in words:
                    self.assertIn(word, state['messages'][-1]['text'])

    def test_blueprint_followups(self):
        state = self.service.create(dict(text='Public ALB with two private EC2 in 2 zones and RDS PostgreSQL in Singapore'))
        self.assertNotIn('HTTP 80', str(state['card']['services']))
        self.assertIn('HTTP 80', str(state['card']['settings']))
        state = self.settle(state)
        self.assertIn('Singapore', state['messages'][-1]['text'])
        self.assertIn('EC2', state['messages'][-1]['text'])
        self.assertIn('cost', [row['id'] for row in state['suggestions']])
        for text, part in [('Where is the RDS password?', 'Secrets Manager'), ('What if RDS fails?', 'Single-AZ'),
                           ('How can I reach this server?', 'Session Manager'), ('Does the site have HTTPS?', 'ACM')]:
            state = self.reply(state, text)
            self.assertIn(part, state['messages'][-1]['text'])
