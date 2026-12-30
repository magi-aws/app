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
                self.assertIn('chưa có mẫu', state['messages'][-1]['text'])
                self.assertIsNone(state['card'])
        state = self.chat('Trang giới thiệu (quán, công ty, cá nhân)', 'Xem thông tin rồi đi', 'Việt Nam, Đông Nam Á')
        self.assertIn('CloudFront', state['messages'][-1]['text'])
        self.assertIsNone(state['card'])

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
        self.assertIn('no template', state['messages'][-1]['text'])

    def test_other_region_and_changes(self):
        state = self.chat('Chỗ cất file', 'Chỉ mình tôi', 'Không được phép mất', 'Nơi khác')
        self.assertIsNone(state['card'])
        self.assertEqual('region', state['intake']['readiness']['question']['id'])
        state = self.message(state, 'Oregon')
        self.assertIn('us-west-2', state['card']['region'])
        self.assertIn('Giữ bản cũ', state['card']['settings'])
        state = self.message(state, 'giờ muốn trang web chỉ xem')
        self.assertIsNone(state['card'])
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
        self.assertIn('ap-northeast-1', state['card']['region'])
        self.assertEqual(['start', 'access', 'recovery'], state['intake']['steps']['survey']['history'])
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
