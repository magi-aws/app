"""Dialogue invariants independent of the offline evaluation corpus."""
import unittest
from unittest.mock import Mock

import test_assistant
from iac_studio.assistant.understanding import RequestUnderstanding
from iac_studio.tracing import sanitize


class StepTests(unittest.TestCase):
    setUp = test_assistant.AssistantTests.setUp
    tearDown = test_assistant.AssistantTests.tearDown
    send = test_assistant.AssistantTests.send
    settle = test_assistant.AssistantTests.settle

    def say(self, state, text):
        # Unlike send, this never presses the create button for the person.
        self.service.message(state['conversation_id'], {'text': text, 'context': [], 'expected_version': state['version']})
        return self.service.get(state['conversation_id'])

    def assertSite(self, state):
        self.assertIn('Amazon CloudFront', state['card']['services'])
        self.assertIsNone(state['run'])

    def test_need_gate_and_replacement(self):
        state = self.service.create({'text': 'Tôi muốn làm website ở Singapore'})
        state = self.say(state, 'Dùng mặc định cho phần còn lại')
        self.assertIsNone(state['run'])
        self.assertFalse(any(o.get('recommended') for o in state['messages'][-1]['question']['options']))
        state = self.say(state, 'chỉ xem')
        self.assertEqual('static', state['intake']['steps']['choice']['id'])
        state = self.say(state, 'khách cần đăng nhập nữa')
        steps = state['intake']['steps']
        self.assertEqual('magi.assistant-steps.v1', steps['schema'])
        self.assertTrue(all(steps['check'].values()))
        self.assertEqual('dynamic', steps['choice']['id'])
        facts = [f for f in steps['facts'] if f['name'] == 'need']
        self.assertEqual(facts[0]['replaced_by'], facts[1]['id'])
        self.assertEqual(facts[0]['id'], facts[1]['replaces'])
        self.assertEqual('khách cần đăng nhập nữa', facts[1]['quote'])
        self.assertIsNone(state['run'])

    def test_unattached_review_is_scoped_and_never_applied(self):
        state = self.settle(self.service.create({'text': 'Tạo S3 riêng tư ở Singapore'}))
        for message, proposal in [('bật versioning luôn', {'versioning': True}),
                                  ('đổi sang Tokyo', {'region': 'ap-northeast-1'})]:
            response = self.service.message(state['conversation_id'], {
                'text': message, 'context': [], 'expected_version': state['version']})
            self.assertEqual(proposal, response['proposal']['changes'])
            self.assertEqual('aws_s3_bucket.app', response['proposal']['scope'])
            self.assertEqual(state['run']['run_version'], response['run']['run_version'])
            self.assertIn('→', response['messages'][-1]['text'])
            state = response
        self.assertEqual(['ap-northeast-1'], state['brief']['regions'])
        self.assertEqual('ap-southeast-1', state['run']['requirements']['spec']['region'])

    def test_reference_and_pending_question(self):
        state = self.service.create({'text': 'I want a website'})
        state = self.say(state, 'switch to that')
        self.assertIsNone(state['intake']['steps']['turn']['reference'])
        self.assertIn('Only read', state['messages'][-1]['text'])
        state = self.say(state, 'Is S3 cheaper?')
        self.assertIn('EC2', state['messages'][-1]['text'])
        state = self.say(state, 'switch to that')
        self.assertEqual('static', state['intake']['steps']['turn']['reference'])
        self.assertIsNone(state['run'])

    def test_model_cannot_supply_support_and_retries_once(self):
        model = Mock()
        self.service.understanding = RequestUnderstanding(model)
        text = 'Host my website for reading only'
        option = dict(id='static', fits='files', does_not_fit='forms')
        valid = dict(turn=dict(kind='new_goal', reference=None),
                     facts=[dict(name='need', value='reading only', source_turn=1, replaces=None)],
                     need='read_only', constraints=[], options=[option, dict(option, id='web_server')],
                     choice=dict(id='static', reason='Only files', rejected=['No server needed.']), gap=None,
                     scope='in_scope', intent='advise', goal_change='new', goal_source_turn=1,
                     normalized_request=text, language='en', missing_information=[],
                     assessment=dict(workload='website', profile=None, blocking_questions=[],
                                     capability_gaps=['Static website hosting'], assumptions=[]),
                     response='Use S3 and CloudFront.')
        model.generate.side_effect = [dict(valid, options=[dict(option, supported=False)]), valid]
        state = self.service.create({'text': text})
        self.assertEqual(2, model.generate.call_count)
        self.assertEqual('model', state['understanding']['source'])
        self.assertTrue(state['intake']['steps']['options'][0]['supported'])
        self.assertIsNone(state['run'])

    def test_trace_removes_private_fields_and_quoted_secrets(self):
        for name in ('chain_of_thought', 'private_reasoning', 'secret'):
            self.assertNotIn('hidden', str(sanitize({name: 'hidden', 'facts': [{'name': name, 'quote': 'hidden'}]})))

    def test_declining_server_retires_old_size_question(self):
        state = self.settle(self.service.create({'text': 'Create a server for my company website in Tokyo'}))
        self.assertEqual('website_size', state['intake']['steps']['gap'])
        state = self.say(state, 'thôi không cần máy chủ')
        self.assertIsNone(state['run'])
        self.assertEqual('website_need', state['intake']['steps']['gap'])
        state = self.say(state, 'chỉ xem')
        self.assertIsNone(state['run'])
        self.assertSite(state)

    def test_activity_set_changes(self):
        state = self.service.create({'text': 'Show opening hours for our salon'})
        self.assertSite(state)
        for text, ids, fragment in [
            ('Let customers book appointments too', ['booking'], 'booking'),
            ('thêm thanh toán nha', ['booking', 'payment'], 'payments'),
            ('bo thanh toan giup minh', ['booking'], 'Removed payments'),
            ('Collect registrations as well', ['booking', 'registration'], 'registration'),
            ('forget the booking', ['registration'], 'Removed booking'),
            ('remove registration', [], 'CloudFront'),
        ]:
            state = self.say(state, text)
            steps = state['intake']['steps']
            self.assertEqual(set(ids + ['read_only']), set(steps['need']['ids']))
            self.assertEqual('dynamic' if ids else 'static', steps['choice']['id'])
            if ids:
                self.assertIn(fragment, state['messages'][-1]['text'])
                self.assertIsNone(state['card'])
            else:
                self.assertSite(state)
            self.assertIsNone(state['run'])

    def test_before_generation(self):
        state = self.service.create({'text': 'Cho khách xem giờ mở cửa quán'})
        for text, expected in [
            ('moi thang ton bao nhieu vay', 'Chưa có báo giá'),
            ('How secure is that?', 'mã hoá (HTTPS)'), ('Who can see this?', 'Ai có địa chỉ'),
            ('Có làm được không?', 'Mình thiết kế'), ('what next?', 'tải code về'),
            ('Bạn làm được gì?', 'Terraform'),
        ]:
            state = self.say(state, text)
            self.assertIn(expected, state['messages'][-1]['text'])
            self.assertIsNone(state['run'])

    def test_repeat_repair_and_privacy(self):
        state = self.service.create({'text': 'A read only site for visitors'})
        state = self.say(state, 'purple elephants')
        self.assertEqual('assistant', state['messages'][-1]['role'])
        self.assertTrue(all(state['intake']['steps']['check'].values()))
        self.assertSite(state)
        for text in ['A staff-only static website', 'web tĩnh chỉ cho nhân viên', 'trang web noi bo']:
            state = self.service.create({'text': text})
            self.assertEqual('restricted', state['intake']['steps']['choice']['id'])
            self.assertNotIn('CloudFront', state['messages'][-1]['text'])
            self.assertIsNone(state['run'])

    def test_service_requests_and_region(self):
        for text, region in [('bucket', None), ('chia sẻ tài liệu', None),
                             ('kho chua file o Tokyo', 'ap-northeast-1'),
                             ('Private storage for receipts in Frankfurt', 'eu-central-1')]:
            state = self.settle(self.service.create({'text': text}))
            if region:
                self.assertEqual(region, state['run']['requirements']['spec']['region'])
            else:
                self.assertEqual('region', state['messages'][-1]['question']['id'])
                state = self.send(state, 'who can open these files?')
                self.assertIn('authorized' if text == 'bucket' else 'cấp quyền', state['messages'][-1]['text'])
                self.assertNotIn('page' if text == 'bucket' else 'trang', state['messages'][-1]['text'])
        state = self.settle(self.service.create({'text': 'máy chủ EC2 chạy WordPress ở Frankfurt'}))
        self.assertEqual('website_size', state['messages'][-1]['question']['id'])
        state = self.send(state, 't3.small')
        state = self.send(state, 'prepare server')
        for text, expected in [('Cỡ máy là gì?', 't3.small'), ('where is it?', 'eu-central-1')]:
            state = self.send(state, text)
            self.assertIn(expected, state['messages'][-1]['text'])

    def test_insist_on_server(self):
        state = self.service.create({'text': 'A static website in Tokyo'})
        state = self.send(state, 'vẫn dùng máy chủ đi')
        question = state['messages'][-1]['question']
        self.assertEqual('website_size', question['id'])
        self.assertIn('EC2', question['prompt'])
        self.assertIn('CloudFront', question['prompt'])

    def test_accepted_bucket_and_feature_reference(self):
        state = self.settle(self.service.create({'text': 'Private storage for invoices in Tokyo'}))
        for text, expected in [('Who gets to see my documents?', 'authorized'),
                               ('Is this public?', 'blocks public'),
                               ('nằm ở đâu vậy?', 'ap-northeast-1'),
                               ('Lỡ tay xóa mất thì sao?', 'versioning is off')]:
            state = self.send(state, text)
            self.assertIn(expected, state['messages'][-1]['text'])
        result = self.service.message(state['conversation_id'], {
            'text': 'turn that on', 'context': [], 'expected_version': state['version']})
        self.assertEqual({'versioning': True}, result['proposal']['changes'])
        self.assertFalse(result['run']['requirements']['spec']['versioning'])

        state = self.send(result, 'Is versioning enabled now?')
        self.assertIn('off', state['messages'][-1]['text'])
        state = self.settle(self.service.create({'text': 'Create S3 in Tokyo with versioning'}))
        state = self.send(state, 'Can I recover deleted files?')
        self.assertIn('versioning is on', state['messages'][-1]['text'])

    def test_required_input_explains_why_default_cannot_apply(self):
        state = self.settle(self.service.create({
            'text': 'Create a server for a company website using a public Docker image'}))
        state = self.send(state, 'Use defaults for the rest')
        first = state['messages'][-1]['question']
        state = self.send(state, 'default')
        second = state['messages'][-1]['question']
        self.assertEqual('website_image', second['id'])
        self.assertIn('no default', second['prompt'])
        self.assertIn(first['prompt'], second['prompt'])
        self.assertNotEqual(first['prompt'], second['prompt'])

    def test_activity_in_question_and_follow_up_server(self):
        state = self.service.create({'text': 'Can you build a booking system in Frankfurt?'})
        self.assertIsNone(state['run'])
        self.assertEqual(['uptime'], state['intake']['steps']['missing'])
        self.assertEqual('eu-central-1', state['intake']['steps']['app']['region'])
        state = self.send(state, 'How expensive is that?')
        self.assertIn('API requests', state['messages'][-1]['text'])
        state = self.send(state, 'Just give me a server anyway')
        card = state['messages'][-1]['question']
        self.assertEqual('website_size', card['id'])
        self.assertIn('EC2', card['prompt'])
        self.assertIn('application', card['prompt'])

    def test_static_and_staff_scope_across_turns(self):
        state = self.service.create({'text': 'lam web tinh'})
        self.assertSite(state)
        state = self.say(state, 'co lam dc ko')
        self.assertIn('Mình thiết kế', state['messages'][-1]['text'])
        state = self.say(state, 'cho nhân viên thôi nha')
        self.assertIsNone(state['card'])
        self.assertEqual('restricted', state['intake']['steps']['choice']['id'])
        self.assertIn('chưa viết code được', state['messages'][-1]['text'])
        state = self.say(state, 'Who can view this?')
        self.assertIn('nhân viên đã đăng nhập và được cấp quyền', state['messages'][-1]['text'])
        self.assertNotIn('công khai', state['messages'][-1]['text'])
        self.assertIsNone(state['run'])

    def test_unrelated_detail_after_a_question(self):
        state = self.service.create({'text': 'I need a site'})
        state = self.say(state, "It's static")
        self.assertSite(state)
        state = self.say(state, 'monthly bill?')
        self.assertIn('no verified', state['messages'][-1]['text'])
        state = self.say(state, 'velvet orchids')
        self.assertEqual('assistant', state['messages'][-1]['role'])
        self.assertSite(state)

    def test_document_sharing_and_accidental_deletion(self):
        state = self.settle(self.service.create({'text': 'Share our documents in Tokyo'}))
        self.assertEqual('ap-northeast-1', state['run']['requirements']['spec']['region'])
        state = self.send(state, 'What if one of us deletes a document?')
        self.assertIn('versioning is off', state['messages'][-1]['text'])
        state = self.send(state, 'bật cái đó lên đi')
        self.assertIn('off → on', state['messages'][-1]['text'])
        self.assertFalse(state['run']['requirements']['spec']['versioning'])

    def test_remove_coordinated_needs_keeps_other_activity(self):
        state = self.service.create({'text': 'Bookings, payments and registrations'})
        state = self.send(state, 'drop booking and payments')
        self.assertEqual(['registration'], state['intake']['steps']['need']['ids'])
        self.assertIn('Removed booking, payments', state['messages'][-1]['text'])
        self.assertIn('registration', state['messages'][-1]['text'])
        self.assertIsNone(state['run'])

    def test_no_repeat_after_tool_result(self):
        state = self.settle(self.service.create({'text': 'Private bucket in Frankfurt'}))
        first = self.send(state, 'Monthly cost?')
        second = self.send(first, 'What is the price per month?')
        self.assertNotEqual(first['messages'][-1]['text'], second['messages'][-1]['text'])
        self.assertIn('price per month', second['messages'][-1]['text'])
        self.assertIn('distinct_reply', second['intake']['steps']['repair'])
