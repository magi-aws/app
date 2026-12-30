import unittest
import test_survey
from iac_studio.assistant import design, forms
from iac_studio.contracts import RequestError


class CopyTests(unittest.TestCase):
    setUp = test_survey.SurveyTests.setUp
    tearDown = test_survey.SurveyTests.tearDown
    chat = test_survey.SurveyTests.chat
    count = test_survey.SurveyTests.count
    message = test_survey.SurveyTests.message

    def test_open(self):
        state = self.chat('Chỗ cất file')
        for text, expected in [('S3 là gì?', 'chỗ cất file'), ('có tốn tiền không?', 'dung lượng')]:
            new = self.message(state, text)
            self.assertIn(expected, new['messages'][-1]['text'])
            self.assertEqual(state['intake']['steps']['survey'], new['intake']['steps']['survey'])
            state = new

    def test_negation(self):
        draft = dict(text='x', answers=[], question=dict(fields=[dict(id=k, options=[]) for k in
            ('website_application', 'website_size', 'website_region', 'website_delivery')]))
        for text in ('no WordPress', 'không dùng WordPress'):
            result = design.form_inputs(draft, text + ', Tokyo, t3.small')
            self.assertEqual(['t3.small', 'ap-northeast-1'], [x['value'] for x in result['answers']])

    def test_bakery(self):
        state = self.chat('Mình có tiệm bánh ở Đà Nẵng, khách xem menu rồi đặt bánh')
        self.assertEqual('app', state['messages'][-1]['question']['id'])
        self.assertEqual('ap-southeast-1', state['intake']['steps']['app']['region'])
        self.assertEqual(['data'], state['intake']['steps']['app']['explicit']['needs'])
        self.assertEqual(['accounts', 'data'], state['intake']['steps']['app']['needs'])

    def test_cancel(self):
        state = self.chat('tạo bucket S3 ở Singapore', 'thôi không cần nữa')
        self.assertIsNone(state['card'])
        self.assertIn('đoạn chat mới', state['messages'][-1]['text'])

    def test_wire(self):
        def row(field, value):
            return dict(field=field, ids=[value], custom='', chosen_by_magi=False)
        with self.assertRaises(RequestError):
            forms.validate([row('start', 'wrong')], {})
        state = self.service.create(dict(text='Kho lưu file · bất kỳ · chữ', answers=[
            row('start', 'files'), row('access', 'private'), row('region', 'us-east-1'), row('recovery', 'prefer')]))
        self.assertIn('us-east-1', state['card']['region'])
        # The question stays with its answer in storage.
        saved = self.service.repository.get(state['conversation_id'])['messages'][0]['answers']
        self.assertEqual(['start', 'access', 'region', 'recovery'], [row['field'] for row in saved])
        self.assertEqual({'answers': [{'field': 'size', 'question': 'Bạn muốn máy mạnh cỡ nào?', 'ids': ['small'],
                                       'labels': ['Nhỏ'], 'custom': ''}]},
                         forms.answered([row('size', 'small')], {'question': {'fields': [
                             {'id': 'size', 'prompt': 'Bạn muốn máy mạnh cỡ nào?', 'options': [{'value': 'small', 'label': 'Nhỏ'}]}]}}))

    def test_pages(self):
        repo = self.service.repository
        ids = [repo.create({'text': str(i)}, None)[0]['conversation_id'] for i in range(24)]
        first = repo.history_page()
        self.assertEqual(ids[::-1][:20], [r['id'] for r in first['conversations']])
        repo.delete(ids[4])
        self.assertEqual(ids[3::-1], [r['id'] for r in repo.history_page(first['cursor'])['conversations']])
        self.message(self.service.get(ids[0]), 'S3 là gì?')
        self.assertEqual(ids[0], repo.list_owned()[0]['id'])
        repo.rename(ids[1], 'Trang quán cà phê')
        rows = {row['id']: row for row in repo.list_owned() + repo.history_page(first['cursor'])['conversations']}
        self.assertEqual('Trang quán cà phê', rows[ids[1]]['title'])
        self.assertEqual(ids[0], repo.list_owned()[0]['id'])
        self.assertTrue(rows[ids[1]]['updated_at'])
        repo.record_version(ids[2], 'a' * 40)
        self.assertEqual(ids[0], repo.list_owned()[0]['id'])

    def test_chips(self):
        from iac_studio.assistant import topics
        from test_assistant import AssistantTests
        for opening, expected in [
            ('Create private S3 in Tokyo', 'loss'), ('Create isolated EC2 in Tokyo', 'login'),
            ('Create a VPC in Tokyo', 'network'), ('Create a server for my website', 'https'),
            ('Tạo S3 riêng tư ở Tokyo', 'loss'), ('Tạo VPC ở Tokyo', 'network')]:
            with self.subTest(opening=opening):
                state = self.service.create(dict(text=opening))
                if expected == 'https':
                    state = self.message(state, 'WordPress · Tokyo · t3.small · Prepare server')
                self.assertEqual(['cost', 'safe'], [row['id'] for row in state['suggestions']][:2])
                state = AssistantTests.settle(self, state)
                seen = set()
                while True:
                    chips = [row for row in state['suggestions'] if row['group'] == 'chat']
                    self.assertLessEqual(len(chips), 3)
                    if not chips:
                        break
                    row = chips[0]
                    if row['id'] not in topics.ACTIONS:
                        self.assertEqual(row['id'], topics.identify(row['label']))
                    if not seen:
                        self.assertEqual(expected, row['id'])
                    self.assertNotIn(row['id'], seen)
                    seen.add(row['id'])
                    state = self.message(state, row['label'])
                    if row['id'] != 'keep_old':
                        self.assertEqual('cost' if row['id'] in topics.ACTIONS else row['id'],
                                         state['routes'][-1].get('topic'))
                    self.assertEqual('assistant', state['messages'][-1]['role'])
                self.assertIn(expected, seen)

    def test_answers_lead_to_the_next_question(self):
        from test_assistant import AssistantTests
        state = AssistantTests.settle(self, self.service.create(dict(text='Tạo S3 riêng tư ở Singapore, không bật versioning')))
        first = lambda: [r['id'] for r in state['suggestions'] if r['group'] == 'chat'][0]
        state = self.message(state, 'Lỡ xoá file thì sao?')
        self.assertEqual('keep_old', first())
        self.assertIn('không lấy lại được', state['messages'][-1]['text'])
        state = self.message(state, 'Ai xem được file của mình?')
        self.assertEqual('share', first())
        state = self.message(state, 'Bật giữ bản cũ')
        self.assertNotIn('keep_old', [r['id'] for r in state['suggestions']])
        self.assertNotIn('ap-southeast-1', state['messages'][-1]['text'])

    def test_cost_uses_real_prices_and_understands_an_amount(self):
        from unittest.mock import patch
        from test_assistant import AssistantTests
        state = AssistantTests.settle(self, self.service.create(dict(text='Tạo S3 riêng tư ở Singapore')))
        asked = []
        def price(run, changes, key):
            asked.append(changes)
            gb = changes.get('s3_storage_gb', 100)
            return dict(monthly_subtotal=str(gb * .025), usage=dict(s3_storage_gb=gb, monthly_hours=730), has_s3=True)
        with patch.object(self.service.tools, 'price', price):
            state = self.message(state, 'Mỗi tháng tốn khoảng bao nhiêu?')
            self.assertIn('2,50 USD mỗi tháng nếu bạn lưu 100 GB ở Singapore', state['messages'][-1]['text'])
            self.assertEqual('cost_more', state['suggestions'][0]['id'])
            state = self.message(state, '50 GB')
            self.assertIn('1,25 USD', state['messages'][-1]['text'])
            state = self.message(state, 'Nếu lưu 500 GB thì bao nhiêu tiền?')
            self.assertIn('12,50 USD', state['messages'][-1]['text'])
        self.assertEqual([{}, dict(s3_storage_gb=50), dict(s3_storage_gb=500)], asked)
        # Without a price the reply explains how charging works and never invents a number.
        state = self.message(state, 'Mỗi tháng tốn bao nhiêu tiền?')
        self.assertNotIn('USD', state['messages'][-1]['text'])

    def test_amounts_do_not_capture_edits(self):
        from iac_studio.assistant import topics
        self.assertEqual({'monthly_hours': 240}, topics.amounts('Chỉ bật máy 8 tiếng mỗi ngày'))
        self.assertEqual({'s3_storage_gb': 1024}, topics.amounts('1 TB'))
        for text, previous, expected in [('100 GB', 'cost', True), ('100 GB', 'loss', False),
                                         ('đổi ổ đĩa thành 40 GB', 'cost', False),
                                         ('Create a server with 40 GB disk', 'cost', False)]:
            self.assertEqual(expected, topics.cost_asked(text, previous), text)

    def test_paths(self):
        from q1c_openings import OPENINGS
        from iac_studio.assistant.packs import questions
        paths = set()
        for text, expected in OPENINGS:
            with self.subTest(text=text):
                state = self.chat(text)
                if text in ('Online store in Japan', 'Company page in Europe', 'Lớp học ở Hà Nội'):
                    app = state['intake']['steps']['app']
                    region, needs = {
                        'Online store in Japan': ('ap-northeast-1', ['accounts', 'data']),
                        'Company page in Europe': ('eu-central-1', ['pages']),
                        'Lớp học ở Hà Nội': ('ap-southeast-1', ['accounts', 'data', 'uploads']),
                    }[text]
                    self.assertEqual(region, app['region'])
                    self.assertEqual(needs, app['needs'])
                    self.assertEqual([] if needs == ['pages'] else ['uptime'], state['intake']['steps']['missing'])
                    paths.add((text, region, tuple(needs)))
                    continue
                if expected == 'app':
                    self.assertEqual('app', state['messages'][-1]['question']['id'])
                    facts = state['intake']['steps']['app']
                    self.assertEqual('ap-southeast-1', facts['region'])
                    self.assertIn('data', facts['needs'])
                    paths.add((text, facts['region'], tuple(facts['needs'])))
                    continue
                survey = state['intake']['steps']['survey']
                self.assertEqual(expected, survey['missing'])
                if expected:
                    self.assertEqual([], state['suggestions'])
                paths.add((survey['noun'], survey.get('region'), tuple(row['prompt'] for row in survey['questions'])))
        self.assertGreaterEqual(len(paths), 12)
        fallback = questions(['region'], [], 'food')
        self.assertEqual(fallback, questions(['region'], [], 'food', lambda *_: [
            dict(field='region', ids=['bad'], prompt='Location?')]))

    def test_component_values_and_checks(self):
        from iac_studio.assistant import topics
        spec = dict(instance_type='t3.small', region='eu-central-1', delivery='prepare',
                    http_source='10.0.0.0/8', disk_size=40)
        checks = [dict(id=k, status='PASS') for k in ('web.http_only', 'web.ssm_access', 'web.instance')]
        run = dict(status='SUCCEEDED', requirements=dict(spec=spec), report=dict(checks=checks))
        for vi in (True, False):
            state = dict(messages=[])
            rows = topics.suggest(state, run, vi)
            for group, expected in [('security_group', '10.0.0.0/8'), ('iam_role', 'AmazonSSMManagedInstanceCore'),
                                    ('ebs', '40 GB')]:
                row = next(r for r in rows if r['group'] == group)
                self.assertIn(expected, topics.answers(state, run, vi)[topics.identify(row['label'])])
                self.assertGreater(row['parts']['component'], 0)
        checks[0]['status'] = 'FAIL'
        self.assertNotIn('https', [r['id'] for r in topics.suggest(state, run, False)])
        self.assertNotIn('connections', topics.answers(state, run, False))

    def test_typed_variants_and_custom_separator(self):
        from iac_studio.assistant import topics
        for text, key in [('thang ton nhieu', 'cost'), ('có bị hack không', 'safe'), ('roi sao nua', 'next'),
                          ('thoi giu nhu cu', 'keep'), ('vi sao chon cai nay', 'why')]:
            self.assertEqual(key, topics.identify(text))
        draft = dict(text='website', answers=[], question=dict(fields=[dict(id='website_application', options=[])]))
        form = forms.validate([dict(field='website_application', ids=[], custom='Café · Menu', chosen_by_magi=False)], draft)
        self.assertEqual('Café · Menu', design.form_inputs(draft, 'new wording', form)['answers'][0]['value'])
