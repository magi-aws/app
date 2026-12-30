"""Exercise the real intake graph and count durable runs, including before confirmation."""
import sqlite3
import unittest

import test_assistant
from iac_studio.contracts import RequestError


class SurveyTests(unittest.TestCase):
    setUp = test_assistant.AssistantTests.setUp
    tearDown = test_assistant.AssistantTests.tearDown

    def count(self):
        with sqlite3.connect(self.path) as db:
            return db.execute('SELECT count(*) FROM runs').fetchone()[0]

    def message(self, state, text, key=None):
        return self.service.message(state['conversation_id'], dict(
            text=text, expected_version=state['version'], context=[]), key)

    def chat(self, *texts):
        state = None
        for text in texts:
            state = self.message(state, text) if state else self.service.create(dict(text=text))
            self.assertEqual(0, self.count())
            self.assertIsNone(state['run'])
            state = self.service.get(state['conversation_id'])
        return state

    def test_confirmation(self):
        old = self.chat('tạo bucket S3 ở Singapore', 'ok', 'tiếp đi')
        self.assertIn('ap-southeast-1', old['card']['region'])
        new = self.message(old, 'Tokyo')
        self.assertIn('ap-northeast-1', new['card']['region'])
        with self.assertRaises(RequestError) as stale:
            self.message(old, 'Tạo code')
        self.assertEqual('STALE_CONVERSATION', stale.exception.code)
        self.assertEqual(0, self.count())
        for _ in range(2):
            self.message(new, 'Tạo code', 'confirm')
        self.assertEqual(1, self.count())

    def test_default(self):
        self.assertTrue(self.chat('Create private S3', 'default')['card'])

    def test_files(self):
        for access in ('Just me', 'Colleagues', 'Anyone with the link'):
            with self.subTest(access=access):
                state = self.chat('A place to store files', access, 'A bit inconvenient', 'Japan')
                self.assertIn('Keep previous versions', state['card']['settings'])
                self.assertEqual(access != 'Just me', bool(state['card']['notice']))
                changed = self.message(state, 'No problem, I can recreate it')
                self.assertIn('No previous versions', changed['card']['settings'])
                self.assertEqual(state['card']['region'], changed['card']['region'])

    def test_saved_and_current_vietnamese_answers(self):
        from iac_studio.assistant import design, intake, routing, topics
        from iac_studio.assistant.text import answer_key, normal

        for server, region, domain, port, default in [
            ('Máy chủ', 'khu vực', 'tên miền', 'cổng', 'MAGI chọn'),
            ('Server', 'Region', 'domain', 'port', 'chọn giúp tôi'),
        ]:
            with self.subTest(server=server):
                goal = server + ' để tự cài phần mềm'
                state = self.chat(f'{goal} · Vài chục · Hơi phiền ({default}) · Nhật Bản')
                self.assertIn('t3.small', state['card']['settings'])
                self.assertIn('Tokyo', state['card']['region'])
                self.assertEqual(['Hơi phiền'], state['intake']['steps']['survey']['defaults'])
                self.assertEqual('server', self.chat(server + ' riêng')['intake']['steps']['survey']['goal'])
                self.assertEqual('mot server, tiet kiem nhat', answer_key(f'Một {server.lower()}, tiết kiệm nhất'))
                question = normal(f'Mở {port} nào?')
                self.assertIn('không ai vào', routing.network_answer(question, {'paths': []}, True))
                delivery = 'Chuẩn bị ' + server.lower()
                draft = dict(text='website', answers=[], question=dict(fields=[
                    dict(id=key, options=[]) for key in ('website_delivery', 'website_region', 'website_size')]))
                answers = design.form_inputs(draft, f'{delivery} ở {region} Tokyo')['answers']
                self.assertEqual(['Prepare server', 'ap-northeast-1'], [a['value'] for a in answers])
                self.assertIn('Khách của bạn', intake.plain_question(region + ' nào?', 'vi'))
                self.assertIn('chạy thử', intake.plain_question('backend?', 'vi', delivery + ' để đăng nhập'))
                self.assertEqual('add', topics.identify(f'Thêm {server.lower()} vào đây thế nào?'))
                self.assertEqual('domain', topics.identify(f'Gắn {domain} riêng được không?'))

    def test_server(self):
        for traffic, size in [('Vài người','micro'), ('Vài chục','small'), ('Vài trăm trở lên','medium'), ('Chưa đoán được','micro')]:
            with self.subTest(traffic=traffic):
                state = self.chat('Máy chủ để tự cài phần mềm', 'Không được phép mất', 'Châu Âu', traffic)
                self.assertIn('t3.' + size, state['card']['settings'])
                self.assertIn('eu-central-1', state['card']['region'])

    def test_unsupported(self):
        for need in ('Có tài khoản riêng', 'Đặt hàng, đặt lịch', 'Để lại lời nhắn, số điện thoại', 'Gửi ảnh hoặc file lên'):
            with self.subTest(need=need):
                state = self.chat('App hoặc cửa hàng online', 'Xem thông tin rồi đi · ' + need, 'Hơi phiền', 'Nhật Bản')
                self.assertNotIn('read_only', state['intake']['steps']['need']['ids'])
                self.assertEqual('app', state['messages'][-1]['question']['id'])
                self.assertIsNone(state['card'])
        state = self.chat('Trang giới thiệu (quán, công ty, cá nhân)', 'Xem thông tin rồi đi', 'Việt Nam, Đông Nam Á')
        self.assertEqual(['Amazon CloudFront', 'Amazon S3'], state['card']['services'])
        self.assertIn('Singapore', state['card']['region'])
        self.assertFalse(state['card']['cloudformation'])

    def test_idea_skip_and_typed_details(self):
        self.assertEqual('idea', self.chat('Mới có ý tưởng thôi')['intake']['steps']['survey']['next'])
        state = self.chat('Chỗ cất file', 'Chỉ mình tôi ở Nhật Bản, cần khôi phục')
        self.assertIn('ap-northeast-1', state['card']['region'])
        self.assertNotIn('survey', self.chat('Chỗ cất file', 'Bỏ qua, để mình gõ')['intake']['steps'])

    def test_english_and_back(self):
        state = self.chat('A server for installing my own software', 'A bit inconvenient', 'Europe',
                          'A few dozen', 'Japan')
        self.assertIn('t3.small', state['card']['settings'])
        self.assertIn('ap-northeast-1', state['card']['region'])
        self.assertIn('recovery', state['card']['notice'])
        state = self.chat('An information site for a cafe, business or myself',
                          'Read the information and leave', 'Japan')
        self.assertIn('Amazon CloudFront', state['card']['services'])
        self.assertIn('ap-northeast-1', state['card']['region'])

    def test_other_region_and_changes(self):
        state = self.chat('Chỗ cất file', 'Chỉ mình tôi', 'Không được phép mất', 'Nơi khác')
        self.assertIsNone(state['card'])
        self.assertEqual('region', state['intake']['readiness']['question']['id'])
        state = self.message(state, 'Oregon')
        self.assertIn('us-west-2', state['card']['region'])
        self.assertIn('Giữ bản cũ', state['card']['settings'])
        state = self.message(state, 'giờ muốn trang web chỉ xem')
        self.assertIn('Amazon CloudFront', state['card']['services'])
        self.assertEqual('static', state['intake']['steps']['choice']['id'])
        self.assertEqual(0, self.count())

    def test_second_request(self):
        first = self.chat('Create private S3 in Tokyo')
        done = test_assistant.AssistantTests.settle(self, first)
        self.assertEqual('SUCCEEDED', done['run']['status'])
        second = self.message(done, 'Create a new private S3 bucket in Singapore')
        self.assertIn('ap-southeast-1', second['card']['region'])
        self.assertEqual(1, self.count())
        self.message(second, 'create the code')
        self.assertEqual(2, self.count())

    def test_saved_region_and_typed_answer(self):
        from unittest.mock import Mock
        self.service.memory = Mock()
        self.service.memory.for_context.return_value = dict(
            available=True, preferences=dict(preferred_regions=['ap-northeast-1']))
        state = self.chat('Chỗ cất file', 'Chỉ tôi', 'Hơi phiền')
        self.assertIsNone(state['card'])
        self.assertEqual(['region'], state['intake']['steps']['missing'])
        state = self.message(state, 'Nhật Bản')
        self.assertIn('ap-northeast-1', state['card']['region'])
        self.assertEqual(['start', 'access', 'recovery', 'region'], state['intake']['steps']['survey']['history'])
        state = self.message(state, 'Châu Âu')
        self.assertIn('eu-central-1', state['card']['region'])
        self.assertEqual(0, self.count())

    def test_concurrent_confirmation(self):
        from concurrent.futures import ThreadPoolExecutor
        state = self.chat('Create private S3 in Tokyo')
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.message, state, 'create the code', key) for key in ('left', 'right')]
        for future in futures:
            if error := future.exception():
                self.assertIsInstance(error, RequestError)
                self.assertIn(error.code, ('STALE_CONVERSATION', 'TURN_IN_PROGRESS'))
        self.assertEqual(1, self.count())

    def test_atomic_form_and_conflict(self):
        old = self.chat('Chỗ cất file')
        self.assertEqual(['access', 'recovery', 'region'], old['intake']['steps']['missing'])
        text = 'Chỉ mình tôi · Hơi phiền (MAGI chọn) · Oregon'
        state = self.message(old, text, 'form')
        self.assertEqual(state['version'], self.message(old, text, 'form')['version'])
        self.assertEqual(['Hơi phiền'], state['intake']['steps']['survey']['defaults'])
        self.assertIn('us-west-2', state['card']['region'])
        with self.assertRaises(RequestError) as stale:
            self.message(old, 'Châu Âu', 'other')
        self.assertEqual(409, stale.exception.status)
        state = self.message(state, 'ok')
        self.assertTrue(state['card'])
        self.assertIn('Tạo code', state['messages'][-1]['text'])
        for text in ('Tokyo and Singapore', 'Tạo code'):
            state = self.message(state, text)
            self.assertEqual(['region'], state['intake']['steps']['missing'])
            self.assertIsNone(state['card'])
        self.assertTrue(self.message(state, 'Japan')['card'])
        self.assertEqual(0, self.count())

    def test_grouped_paths(self):
        for goal, answers in [
            ('Chỗ cất file', dict(access='Đồng nghiệp', recovery='Hơi phiền', region='Nhật Bản')),
            ('Máy chủ để tự cài phần mềm', dict(traffic='Vài chục', recovery='Hơi phiền', region='Nhật Bản')),
        ]:
            for missing, value in answers.items():
                with self.subTest(goal=goal, missing=missing):
                    state = self.chat(' · '.join([goal] + [v for k, v in answers.items() if k != missing]))
                    self.assertIsNone(state['card'])
                    self.assertEqual([missing], state['intake']['steps']['missing'])
                    self.assertTrue(self.message(state, value)['card'])
        state = self.chat('App hoặc cửa hàng online · Có tài khoản riêng · Nhật Bản')
        self.assertEqual(['recovery'], state['intake']['steps']['missing'])
        self.assertIsNone(state['card'])

    def test_catalog_requires_inputs_even_for_typed_confirmation(self):
        for request, design in [('Create a private S3 bucket', 'private_s3'),
                                ('Create a VPC', 'isolated_network'), ('Create isolated EC2', 'isolated_ec2'),
                                ('Create a server for my website', 'web_server')]:
            with self.subTest(design=design):
                state = self.chat(request)
                self.assertEqual(design, state['intake']['steps']['choice']['id'])
                while state['intake']['steps']['missing']:
                    missing = state['intake']['steps']['missing']
                    self.assertIsNone(state['card'])
                    state = self.message(state, 'Create the code')
                    self.assertEqual(missing, state['intake']['steps']['missing'])
                    self.assertIsNone(state['card'])
                    answer = {'region': 'Tokyo', 'website_application': 'WordPress', 'website_region': 'Tokyo',
                              'website_size': 't3.small', 'website_delivery': 'Prepare server'}[missing[0]]
                    state = self.message(state, answer)
                    self.assertNotIn(missing[0], state['intake']['steps']['missing'])
                self.assertIsNotNone(state['card'])
                self.assertEqual(0, self.count())

    def test_website_form(self):
        state = self.chat('Create a server for my website')
        self.assertEqual(['website_region', 'website_size', 'website_delivery'],
                         state['intake']['steps']['missing'])
        state = self.message(state, 'WordPress · Tokyo · t3.small · Prepare server')
        self.assertIn('t3.small', state['card']['settings'])
        self.assertIn('Tokyo', state['card']['region'])
        self.assertEqual(0, self.count())

    def test_typed_website_fields(self):
        state = self.chat('Create a server for my website', 'WordPress in Tokyo on t3.small')
        self.assertEqual(['website_delivery'], state['intake']['steps']['missing'])
        self.assertIsNone(state['card'])
        self.assertTrue(self.message(state, 'Prepare server')['card'])

    def test_conflicting_region_reopens_catalog_question(self):
        state = self.chat('Create a private S3 bucket in Tokyo', 'Change region to Tokyo or Singapore')
        for text in ('Create the code', 'Singapore'):
            self.assertIsNone(state['card'])
            self.assertEqual(['region'], state['intake']['steps']['missing'])
            state = self.message(state, text)
        self.assertIn('Singapore', state['card']['region'])
        self.assertEqual(0, self.count())

    def test_server_access(self):
        for reach in ['unknown', 'internal', 'public']:
            answers = dict(start='server', reach=reach, region='ap-northeast-1', traffic='t3.micro')
            state = self.service.create(dict(text='Máy chủ riêng · Nhật Bản · Vài người', answers=[
                dict(field=k, ids=[v], custom='', chosen_by_magi=False) for k, v in answers.items()]))
            self.assertEqual(reach == 'public', 'HTTP' in str(state['card']['settings']))

    def test_country_and_app_details(self):
        for country, region in [('Germany', 'Frankfurt'), ('Nhật Bản', 'Tokyo'), ('Mỹ', 'Virginia'), ('Vietnam', 'Singapore')]:
            state = self.chat('Personal blog, plain HTML files, readers mostly in ' + country, 'Only read')
            self.assertIn(region, state['card']['region'])
        state = self.chat('Shop thời trang, khách bấm mua rồi trả tiền trên web')
        self.assertEqual('app', state['messages'][-1]['question']['id'])
        state = self.chat('Web đặt lịch khám, ngưng là bệnh nhân không đặt được')
        self.assertEqual('must', state['intake']['steps']['app']['uptime'])
