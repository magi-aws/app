"""App orchestration boundaries: routing, generation handoff, context, concurrency and replay."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock

from iac_agent.costs.service import CostRepository, MonthlyCostService
from iac_agent.projects.repository import SQLiteProjectRepository
from iac_agent.projects.service import ProjectService
from iac_agent.service import RunService, RunStore
from iac_agent.workflow import Workflow
from iac_studio.assistant.repository import ConversationRepository
from iac_studio.assistant.routing import Decision, IntentRouter, parse
from iac_studio.assistant.service import AssistantService
from iac_studio.assistant.tools import AssistantTools
from iac_studio.contracts import AgentError, RequestError
from iac_studio.engine.embedded import EmbeddedEngine


class AssistantTests(unittest.TestCase):
    def test_natural_needs_and_questions_offline(self):
        cases = {
            'website_size': ['Tôi cần một website giới thiệu công ty chạy trên máy chủ ở Singapore'],
            'website_need': ['I need a company website in Tokyo', 'Mình muốn có một trang web', 'Giúp mình làm web bán hàng',
                                    'Tôi cần một website', 'Mình cần website cho cửa hàng',
                                    'Giúp mình một website ở Tokyo', 'I need a website for my bakery',
                                    'We need a blog', 'Help me host a website'],
            'server': ['Tôi cần một máy chủ', 'Giúp mình một máy chủ riêng', 'Mình muốn có server',
                       'I need a server', 'We need a private server', 'Help me get a server'],
            'storage': ['Tôi cần chỗ lưu tệp', 'Mình muốn có một kho file', 'Giúp mình lưu trữ ảnh',
                        'Tôi cần kho tệp cho công ty', 'I need file storage', 'I need to store my files', 'We need to store our files',
                        'Help me save files', 'I need file storage for my website'],
            None: ['Tôi có cần máy chủ không?', 'Giúp mình so sánh website và blog',
                   'Mình muốn biết giá máy chủ', 'Tôi cần website thì chi phí bao nhiêu',
                   'Tôi không cần máy chủ', 'Mình muốn tìm hiểu về lưu trữ file',
                   'Giúp mình báo giá kho tệp', 'Do I need a server', 'I need a price for file storage',
                   'Help me compare website hosts', 'I need a server vs file storage comparison',
                   'I need to know about file storage', 'How much does a website cost?', 'What is a server?'],
        }
        for expected, sentences in cases.items():
            for text in sentences:
                with self.subTest(text=text):
                    state = self.service.create({'text': text})
                    if text in ('I need a company website in Tokyo', 'We need a blog'):
                        self.assertIn('Amazon CloudFront', state['card']['services'])
                        self.assertIsNone(state['run'])
                        continue
                    state = self.settle(state)
                    if not expected:
                        self.assertIsNone(state['run'])
                        continue
                    run = state['run']
                    if expected == 'website_need':
                        if text == 'I need a website for my bakery':
                            self.assertIsNone(run)
                            self.assertEqual(['visitors', 'region'], state['intake']['steps']['survey']['missing'])
                            continue
                        self.assertIsNone(run)
                        if text in ('Giúp mình làm web bán hàng', 'Mình cần website cho cửa hàng'):
                            self.assertEqual(['uptime'], state['intake']['steps']['missing'])
                        else:
                            self.assertEqual(expected, state['messages'][-1]['question']['id'])
                        continue
                    self.assertIsNone(run)
                    question = state['intake']['readiness']['question']['id']
                    if expected in ('server', 'storage'):
                        self.assertEqual('region', question)
                        state = self.send(state, 'Tokyo')
                        if expected == 'storage':
                            self.assertEqual('SUCCEEDED', state['run']['status'])
                        else:
                            self.assertIsNone(state['run'])
                            self.assertEqual('ec2_access', state['intake']['readiness']['question']['id'])
                    else:
                        self.assertEqual(expected, question)

    def test_descriptions_and_catalog_limits(self):
        for text in ['App của mình có CloudFront và HTTPS, Cognito để đăng nhập, EC2, RDS và SageMaker chạy LLM',
                     'My app has CloudFront and HTTPS, Cognito for login, EC2, RDS and SageMaker running an LLM']:
            state = self.service.create({'text': text})
            self.assertIsNone(state['run'])
            for part in ['CloudFront', 'HTTPS', 'Cognito', 'RDS', 'SageMaker']:
                self.assertIn(part, state['messages'][-1]['text'])
        for prefix in ['Mình cần ', 'I need ']:
            for kind in ['API', 'WordPress + database', 'production database', 'Node.js app']:
                state = self.service.create({'text': prefix + kind})
                self.assertIsNone(state['run'], kind)
                if kind == 'API':
                    self.assertEqual('api', state['intake']['steps']['app']['kind'])
                    self.assertEqual(['login', 'uptime'], state['intake']['steps']['missing'])
                else:
                    self.assertIn(kind.split()[0], state['messages'][-1]['text'])

    def test_recover_customer_records(self):
        for text in ['Chỗ lưu hồ sơ khách hàng, chỉ nhân viên xem được, lỡ xóa thì phải lấy lại được',
                     'Store customer records, staff only, recover accidentally deleted files']:
            state = self.settle(self.service.create({'text': text}))
            self.assertEqual('region', state['intake']['readiness']['question']['id'])
            state = self.send(state, 'Tokyo')
            self.assertEqual('SUCCEEDED', state['run']['status'])
            self.assertTrue(state['run']['requirements']['spec']['versioning'])

    def test_all_requested_website_parts_are_named(self):
        for text, domain in [
            ('Tạo website trên EC2 với CloudFront + HTTPS, Cognito, RDS, SageMaker và tên miền thứ hai', 'domain'),
            ('I need a website on EC2 with CloudFront, HTTPS, Cognito, RDS, SageMaker and a second domain', 'custom domain'),
        ]:
            state = self.service.create({'text': text})
            self.assertIsNone(state['run'])
            for part in ['CloudFront', 'HTTPS', 'Cognito', 'RDS', 'SageMaker', domain]:
                self.assertIn(part, state['messages'][-1]['text'])
        for text, login, admin in [
            ('Tôi cần website có đăng nhập, trang quản trị riêng, database PostgreSQL', 'đăng nhập', 'quản trị'),
            ('I need a website with login, a separate admin page and a PostgreSQL database', 'sign-in', 'admin page'),
        ]:
            state = self.settle(self.service.create({'text': text}))
            self.assertIsNone(state['run'])
            prompt = state['messages'][-1]['text']
            for part in [login, admin, 'database']:
                self.assertIn(part, prompt)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / 'test.sqlite'
        self.runs = RunService(RunStore(self.path), Workflow())
        self.tools = AssistantTools(EmbeddedEngine(self.runs, ProjectService(SQLiteProjectRepository(self.path)),
                                    MonthlyCostService(self.runs.store, CostRepository(self.path))))
        self.service = AssistantService(ConversationRepository(self.path), self.tools, IntentRouter())

    def tearDown(self):
        self.runs.close()
        self.temporary.cleanup()

    def settle(self, state):
        if state.get('card'):
            state = self.service.message(state['conversation_id'], {
                'text': 'create the code', 'context': [], 'expected_version': state['card']['revision']})
        for _ in range(1500):
            state = self.service.get(state['conversation_id'])
            if not state['run'] or state['run']['status'] in ('SUCCEEDED', 'FAILED', 'WAITING_FOR_INPUT'):
                return state
            time.sleep(.01)
        self.fail('Generation did not settle')

    def send(self, state, text, key=None):
        return self.settle(self.service.message(state['conversation_id'], {'text': text, 'context': [],
                                            'expected_version': state['version']}, key))

    def test_reply_language_follows_user_through_advice_and_one_word_answers(self):
        state = self.settle(self.service.create({'text': 'Tao S3 rieng tu'}, ui_language='en'))
        self.assertIn('Bạn muốn', state['messages'][-1]['question']['prompt'])
        state = self.send(state, 'What is S3?')
        self.assertIn('chỗ cất file', state['messages'][-1]['text'])
        state = self.send(state, 'Reply in English. What is S3?')
        self.assertIn('stores objects', state['messages'][-1]['text'])
        state = self.send(state, 'Tokyo')
        self.assertEqual(['vi', 'vi', 'en', 'en'], [m['language'] for m in state['messages'] if m['role'] == 'assistant'])
        self.assertEqual('ap-northeast-1', state['messages'][-1]['region'])
        state = self.send(state, 'Tra loi bang tieng Viet. Chi phi bao nhieu?')
        self.assertIn('chưa lấy được giá', state['messages'][-1]['text'])
        state = self.send(state, 'Reply in English. What is the monthly cost?')
        self.assertIn('No AWS estimate', state['messages'][-1]['text'])

    def test_informal_unaccented_vietnamese_is_recognized(self):
        from iac_studio.assistant.text import language
        for text in ('lam cai web server di', 'dung nodejs nha', 'cho minh xin 1 con s3', 'chay duoc roi'):
            with self.subTest(text=text):
                self.assertEqual('vi', language(text, 'en'))
        for text in ('make s3 bucket', 'Tokyo', 'use nodejs', 'can you do it in Tokyo?', 'I need a bucket named cho-minh-data'):
            with self.subTest(text=text):
                self.assertEqual('en', language(text, 'en'))

    def test_website_switch_survives_values_and_bilingual_option(self):
        state = self.settle(self.service.create({'text': 'Create a server for my website'}, ui_language='vi'))
        self.assertIn('Where should', state['messages'][-1]['question']['prompt'])
        state = self.send(state, 'Trang giới thiệu công ty dùng Node.js')
        state = self.send(state, 'Tokyo')
        self.assertIn('each day', state['messages'][-1]['question']['prompt'])
        state = self.send(state, 't3.small')
        self.assertIn('How far along is your website code?', state['messages'][-1]['question']['prompt'])
        state = self.send(state, 'What is the difference?')
        state = self.send(state, 'Chuẩn bị server trước / prepare server')
        reply = state['messages'][-1]['text']
        self.assertIn('Amazon EC2', reply)
        self.assertIn('t3.small', reply)
        self.assertNotIn('HTTP', reply)
        for text, expected in [('Who can access it?', 'Anyone'), ('Trả lời bằng tiếng Việt. Ai vào được?', 'Ai cũng'),
                               ('Có HTTPS chưa?', 'Chưa có HTTPS'), ('Reply in English. Is HTTPS configured?', 'neither HTTPS'),
                               ('Which ports are open?', '80'), ('Trả lời bằng tiếng Việt. Cổng nào đang mở?', '80'),
                               ('Bước tiếp theo là gì?', 'domain'), ('Reply in English. What is the next step?', 'domain')]:
            state = self.send(state, text)
            self.assertIn(expected, state['messages'][-1]['text'], text)

    def test_legacy_brief_uses_user_evidence_even_when_cached_language_is_wrong(self):
        messages = [{'role': 'user', 'text': 'S3 la gi?'},
                    {'role': 'assistant', 'kind': 'text', 'text': 'What would you like to create?'}]
        seed = {'messages': messages, 'brief': {'language': 'en', 'last_user_turn': 1}}
        saved, _ = self.service.repository.create({}, None, seed)
        old = self.service.get(saved['conversation_id'])
        self.assertEqual(messages, old['messages'])
        updated = self.send(old, 'Tokyo')
        self.assertEqual('vi', updated['brief']['language'])
        self.assertIn('Bạn muốn', updated['messages'][-1]['text'])

    def test_ui_fallback_and_explicit_language_request(self):
        state = self.service.create({'text': 'AWS'}, ui_language='vi')
        self.assertIn('ai sẽ dùng nó', state['messages'][-1]['text'])
        state = self.send(state, 'Trả lời bằng tiếng Anh. S3 là gì?')
        self.assertIn('stores objects', state['messages'][-1]['text'])
        state = self.send(state, 'Giai thich S3')
        self.assertIn('keep files', state['messages'][-1]['text'])
        state = self.send(state, 'Tra loi bang tieng Viet. Giai thich S3')
        self.assertIn('chỗ cất file', state['messages'][-1]['text'])
        state = self.send(state, 'registry.example.com/build/run:1')
        self.assertEqual('vi', state['brief']['language'])

    def test_error_language_and_error_code(self):
        for text, language, fragment in [('Tạo S3 public', 'vi', 'chưa hỗ trợ: S3 công khai'),
                                         ('Create S3 public', 'en', 'does not support: public S3 access')]:
            with self.subTest(text=text):
                state = self.settle(self.service.create({'text': text}))
                reply = state['messages'][-1]
                self.assertEqual(language, reply['language'])
                self.assertEqual('UNSUPPORTED_REQUIREMENT', reply['error']['code'])
                self.assertIn(fragment, reply['error']['message'])
        self.tools.delegate = Mock(side_effect=RequestError(503, 'ENGINE_UNAVAILABLE', 'upstream'))
        state = self.settle(self.service.create({'text': 'Tao S3 private o Tokyo'}))
        self.assertIn('đang tạm nghỉ', state['messages'][-1]['error']['message'])

    def test_advice_never_calls_the_terraform_subsystem(self):
        self.runs.create = Mock(side_effect=AssertionError('No generation for a knowledge question'))
        state = self.service.create({'text': 'EC2 và ECS khác nhau thế nào?'}, 'knowledge')
        self.assertIsNone(state['run'])
        self.assertEqual('advise', state['routes'][-1]['action'])
        self.assertIn('ECS', state['messages'][-1]['text'])
        self.runs.create.assert_not_called()

    def test_clarification_advice_preserves_pending_question_and_resumes(self):
        state = self.settle(self.service.create({'text': 'Tạo S3 private.'}, 's3'))
        self.assertIsNone(state['run'])
        questions = state['intake']['readiness']['question']
        state = self.send(state, 'AWS region là gì?')
        self.assertEqual('advise', state['routes'][-1]['action'])
        self.assertEqual(questions, state['intake']['readiness']['question'])
        self.assertEqual([], self.service.repository.get(state['conversation_id'])['draft']['answers'])
        state = self.send(state, 'Singapore')
        self.assertEqual('generate', state['routes'][-1]['action'])
        self.assertEqual([state['run']['run_id']], state['run_ids'])
        self.assertEqual('SUCCEEDED', state['run']['status'])
        self.assertEqual(1, sum(m.get('kind') == 'result' for m in state['messages']))

    def test_inspection_calls_project_tools_and_returns_symbolic_graph(self):
        state = self.service.create({'text': 'Read this Terraform:\n```hcl\nresource "aws_vpc" "main" { cidr_block = "10.0.0.0/16" }\n```'})
        self.assertEqual('inspect', state['routes'][-1]['action'])
        self.assertIsNone(state['run'])
        self.assertEqual(['aws_vpc.main'], state['project']['nodes'])
        self.assertTrue(state['project']['parsed'])
        self.assertIn('draft.zip', state['project']['artifacts'])

    def test_inspection_node_counts_in_english_and_vietnamese(self):
        vpc = 'resource "aws_vpc" "main" { cidr_block = "10.0.0.0/16" }'
        subnet = 'resource "aws_subnet" "app" { vpc_id = aws_vpc.main.id }'
        for prompt, one, two in [('Read this Terraform', '1 node,', '2 nodes,'),
                                 ('Đọc Terraform này', '1 nút,', '2 nút,')]:
            for source, count in [(vpc, one), (vpc + '\n' + subnet, two)]:
                with self.subTest(count=count):
                    state = self.service.create({'text': f'{prompt}:\n```hcl\n{source}\n```'})
                    self.assertIn(count, state['messages'][-1]['text'])

    def test_source_cost_tags_and_command_comments_are_data_for_inspection(self):
        text = '# Run terraform apply after review\nresource "aws_vpc" "main" { tags = { cost = "internal" } }'
        state = self.service.create({'text': text})
        self.assertEqual('inspect', state['routes'][-1]['action'])
        self.assertEqual(['aws_vpc.main'], state['project']['nodes'])
        self.assertIsNone(state['run'])

    def test_conversation_and_child_results_survive_repository_restart(self):
        state = self.settle(self.service.create({'text': 'Tạo S3 private ở Singapore.'}))
        other = AssistantService(ConversationRepository(self.path), self.tools, IntentRouter())
        restored = other.get(state['conversation_id'])
        self.assertEqual(state['messages'], restored['messages'])
        self.assertEqual(state['run']['artifacts'], restored['run']['artifacts'])

    def test_run_status_cannot_finish_before_its_result_is_synchronized(self):
        state = self.settle(self.service.create({'text': 'Tạo S3 private ở Singapore.'}))
        complete = self.runs.store.get(state['run']['run_id'])
        seed = {'messages': complete['messages'][:1], 'runs': [complete['run_id']],
                'active_run_id': complete['run_id'], 'run_cursor': 1}
        fresh, _ = self.service.repository.create({'test': 'read consistency'}, None, seed)
        pending = {**complete, 'status': 'GENERATING', 'stage': 'GENERATING', 'messages': complete['messages'][:1]}
        self.tools.active_run = Mock(side_effect=[pending, complete])
        first = self.service.get(fresh['conversation_id'])
        self.assertEqual('GENERATING', first['run']['status'])
        self.assertFalse(any(m.get('kind') == 'result' for m in first['messages']))
        second = self.service.get(fresh['conversation_id'])
        self.assertEqual('SUCCEEDED', second['run']['status'])
        self.assertTrue(any(m.get('kind') == 'result' for m in second['messages']))

    def test_idempotent_create_message_and_stale_version(self):
        first = self.service.create({'text': 'S3 là gì?'}, 'create-key')
        replay = self.service.create({'text': 'S3 là gì?'}, 'create-key')
        self.assertEqual(first['conversation_id'], replay['conversation_id'])
        body = {'text': 'EC2 và ECS khác nhau thế nào?', 'context': [], 'expected_version': first['version']}
        latest = self.service.message(first['conversation_id'], body, 'message-key')
        replay = self.service.message(first['conversation_id'], body, 'message-key')
        self.assertEqual(latest['messages'], replay['messages'])
        with self.assertRaises(RequestError) as error:
            self.service.message(first['conversation_id'], body, 'new-key')
        self.assertEqual('STALE_CONVERSATION', error.exception.code)
        with self.assertRaises(RequestError) as error:
            self.service.create({'text': 'different'}, 'create-key')
        self.assertEqual('IDEMPOTENCY_CONFLICT', error.exception.code)

    def test_concurrent_messages_have_one_owner_and_do_not_duplicate_model_calls(self):
        state = self.service.create({'text': 'S3 là gì?'})
        started, release = threading.Event(), threading.Event()
        router = Mock()
        def decide(*_args):
            started.set()
            release.wait(timeout=3)
            return Decision('advise', 'One response')
        router.decide.side_effect = decide
        self.service.router = router
        body = {'text': 'Explain more', 'context': [], 'expected_version': state['version']}
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(self.service.message, state['conversation_id'], body, 'slow')
            self.assertTrue(started.wait(timeout=2))
            try:
                with self.assertRaises(RequestError) as error:
                    self.service.message(state['conversation_id'], body, 'other')
                self.assertIn(error.exception.code, ('STALE_CONVERSATION', 'TURN_IN_PROGRESS'))
            finally:
                release.set()
            latest = future.result(timeout=3)
        self.assertEqual(1, router.decide.call_count)
        self.assertFalse(latest['busy'])

    def test_expired_turn_is_reported_instead_of_polling_forever_or_retrying_it(self):
        state = self.service.create({'text': 'S3 là gì?'})
        repository = self.service.repository
        claimed, _ = repository.claim(state['conversation_id'], state['version'], {'text': 'Explain more'}, 'interrupted')
        claimed['pending']['expires_at'] = '2000-01-01T00:00:00+00:00'
        with repository.connect() as db:
            db.execute('UPDATE assistant_conversations SET payload=? WHERE id=?',
                       (json.dumps(claimed), state['conversation_id']))
        self.service.router = Mock()
        with self.assertRaises(RequestError) as error:
            self.service.get(state['conversation_id'])
        self.assertEqual('TURN_INTERRUPTED', error.exception.code)
        self.service.router.decide.assert_not_called()

    def test_model_failure_releases_turn_and_never_assumes_generation_success(self):
        model = Mock()
        model.generate.side_effect = AgentError('MODEL_UNAVAILABLE', 'Model unavailable', retryable=False)
        self.service.router = IntentRouter(model)
        state = self.service.create({'text': 'Explain event sourcing'})
        self.assertIsNone(state['run'])
        self.assertFalse(state['busy'])
        self.assertEqual('MODEL_UNAVAILABLE', state['messages'][-1]['error']['code'])

    def test_invalid_router_decisions_only_fall_back_to_clarification(self):
        model = Mock()
        model.generate.return_value = {'action': 'shell', 'response': '', 'task_request': 'anything'}
        self.service.router = IntentRouter(model)
        state = self.service.create({'text': 'Please create infrastructure'})
        self.assertIsNone(state['run'])
        self.assertFalse(state['busy'])
        self.assertEqual(2, model.generate.call_count)
        self.assertEqual('fallback', state['routes'][-1]['source'])
        self.assertEqual('MODEL_OUTPUT_INVALID', state['routes'][-1]['warning_code'])

    def test_first_generation_preserves_verbatim_user_intent_and_language(self):
        model = Mock()
        model.generate.return_value = {'action': 'generate', 'response': '', 'task_request': 'Create a web server.'}
        self.service.router = IntentRouter(model)
        original = 'gio toi muon co 1 cai server de chay cai website cua toi'
        state = self.settle(self.service.create({'text': original}))
        self.assertEqual(original, self.service.repository.get(state['conversation_id'])['draft']['text'])
        self.assertEqual('website_region', state['intake']['readiness']['question']['id'])

    def test_read_only_sites_reach_the_card_and_answer_as_public_sites(self):
        for text in ('Build a landing page in Tokyo', 'mình muốn làm web giới thiệu quán cà phê ở Sài Gòn',
                     'minh muon lam web gioi thieu quan ca phe o Sai Gon', 'Create a static website in Singapore, no EC2.'):
            with self.subTest(text=text):
                state = self.service.create({'text': text})
                self.assertEqual(['Amazon CloudFront', 'Amazon S3'], state['card']['services'])
                self.assertIsNone(state['run'])
        tokyo = self.service.create({'text': 'Build a landing page in Tokyo'})
        self.service.message(tokyo['conversation_id'], dict(text='visitors only read', context=[], expected_version=tokyo['version']))
        tokyo = self.service.get(tokyo['conversation_id'])
        self.assertIn('Tokyo', tokyo['card']['region'])
        self.assertIn('kept this design', tokyo['messages'][-1]['text'])
        state = self.settle(state)
        self.assertEqual('SUCCEEDED', state['run']['status'])
        self.assertNotIn('upload', [row['id'] for row in state['suggestions']])
        for text, expected in [('Who can see my files?', 'Anyone with the address'), ('Does the site have HTTPS?', 'Yes'),
                               ('How do I upload my site?', 'infrastructure'), ('Can I use my own domain?', 'does not include'),
                               ('How much per month?', 'data sent to visitors')]:
            state = self.send(state, text)
            self.assertIn(expected, state['messages'][-1]['text'])

    def test_website_and_file_storage_requests_choose_different_profiles(self):
        for text in ('Tôi muốn làm web bán hàng', 'Làm website', 'Tạo blog', 'I want a web shop',
                     'Make a blog', 'Tôi muốn lưu tệp cho website',
                     'I want to store files', 'Create storage to store files for my blog'):
            with self.subTest(text=text):
                state = self.service.create({'text': text})
                if text in ('Tạo blog', 'Make a blog'):
                    self.assertIn('Amazon CloudFront', state['card']['services'])
                    self.assertIsNone(state['run'])
                    continue
                state = self.settle(state)
                question = state['messages'][-1]['question']['id']
                if 'tệp' in text or 'files' in text:
                    self.assertEqual('region', state['intake']['readiness']['question']['id'])
                    self.assertEqual('region', question)
                else:
                    self.assertEqual('website_need' if text == 'Làm website' else 'app', question)
                    self.assertIsNone(state['run'])

    def test_ambiguous_addition_is_clarified_before_a_model_can_replace_the_run(self):
        state = self.settle(self.service.create({'text': 'Tạo S3 private ở Singapore.'}))
        previous = state['run']['run_id']
        model = Mock()
        model.generate.return_value = {'action': 'generate', 'task_request': 'Create private S3 in Tokyo.'}
        self.service.router = IntentRouter(model)
        latest = self.send(state, 'Tạo thêm một S3 private ở Tokyo.')
        self.assertEqual('advise', latest['routes'][-1]['action'])
        self.assertEqual([previous], latest['run_ids'])
        self.assertEqual(previous, latest['run']['run_id'])
        model.generate.assert_not_called()

    def test_router_uses_context_for_generation_and_rejects_arbitrary_tool_names(self):
        model = Mock()
        model.generate.return_value = {'action': 'generate', 'response': '', 'task_request': 'Create private S3 in Tokyo.'}
        self.service.router = IntentRouter(model)
        state = self.settle(self.service.create({'text': 'Create private S3 in Tokyo.'}))
        self.assertEqual('SUCCEEDED', state['run']['status'])
        self.assertIn('pending_question', model.generate.call_args.args[1])
        with self.assertRaises(AgentError):
            parse({'action': 'shell', 'response': '', 'task_request': 'rm -rf anything'})

    def test_router_only_defaults_unused_fields_and_keeps_operational_fields_required(self):
        self.assertEqual(Decision('advise', 'EC2 is a VM', source='model'),
                         parse({'action': 'advise', 'response': 'EC2 is a VM'}))
        self.assertEqual('Create S3', parse({'action': 'generate', 'task_request': 'Create S3'}).task_request)
        for invalid in ({'action': 'generate'}, {'action': 'advise'},
                        {'action': 'inspect', 'shell': 'arbitrary'},
                        {'action': 'advise', 'response': 'Hello', 'task_request': 'run something'}):
            with self.assertRaises(AgentError):
                parse(invalid)

    def test_router_repair_uses_specific_schema_feedback_without_running_bad_tasks(self):
        model = Mock()
        model.generate.side_effect = [
            {'action': 'generate', 'response': '', 'task_request': {'s3': True}},
            {'action': 'generate', 'response': '', 'task_request': 'Tạo S3 private ở Tokyo.'},
        ]
        decision = IntentRouter(model).decide('Tạo S3 private ở Tokyo.', {})
        self.assertEqual('generate', decision.action)
        self.assertEqual(2, model.generate.call_count)
        self.assertIn('nonempty plain STRING, not an object', model.generate.call_args.args[0])

    def test_existing_run_is_adopted_without_losing_chat_or_restarting_it(self):
        run = self.runs.create({'text': 'Tạo S3 private ở Singapore.'}, 'legacy')
        for _ in range(1500):
            legacy = self.runs.store.get(run['run_id'])
            if legacy['status'] == 'SUCCEEDED': break
            time.sleep(.01)
        state = self.service.create({'text': 'Chi phí tháng bao nhiêu?', 'run_id': run['run_id'], 'context': []})
        self.assertEqual([run['run_id']], state['run_ids'])
        self.assertEqual('cost', state['routes'][-1]['action'])
        self.assertEqual('Tạo S3 private ở Singapore.', state['messages'][0]['text'])
        self.assertIn('chưa lấy được giá', state['messages'][-1]['text'])


class ExplanationSourceTests(unittest.TestCase):
    def test_short_service_questions_are_recognised(self):
        from iac_studio.assistant import topics
        for text, expected in [('S3 là gì?', 's3'), ('cái S3 để làm gì', 's3'), ('AWS Lambda là gì vậy', 'lambda'),
                               ('giải thích ELB', 'load balancer'), ('What is a security group?', 'security group'),
                               ('S3 versioning là gì', 'versioning'), ('what is the cost of RDS?', None),
                               ('Tạo S3 bucket', None), ('Trang web của mình là gì?', None)]:
            self.assertEqual(expected, topics.identify(text), text)

    def test_a_source_is_named_only_after_the_page_was_checked(self):
        from types import SimpleNamespace
        from iac_studio.assistant.service import AssistantService
        from iac_studio.contracts import RequestError
        page = {'title': 'Amazon S3', 'url': 'https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html'}

        def cite(look_up, text='Chỗ cất file.', topic='s3', attachments=(), run=None):
            service = SimpleNamespace(tools=SimpleNamespace(engine=SimpleNamespace(aws_page=look_up)))
            replies = [{'text': text}]
            route = {'action': 'advise', **({'topic': topic} if topic else {})}
            AssistantService._cite(service, replies, route, list(attachments), run, True)
            return replies[0]['text']

        def broken(_key):
            raise RequestError(503, 'ENGINE_UNAVAILABLE', 'down')
        self.assertIn('Theo tài liệu AWS: [Amazon S3](https://docs.aws.amazon.com/', cite(lambda key: page))
        self.assertEqual('Chỗ cất file.', cite(lambda key: None))
        self.assertEqual('Chỗ cất file.', cite(broken))
        self.assertEqual('Chỗ cất file.', cite(lambda key: page, topic='cost'))
        run = {'architecture': {'nodes': [{'id': 'aws_s3_bucket.app', 'type': 's3'}]}}
        attached = [{'kind': 'resource', 'id': 'aws_s3_bucket.app'}]
        self.assertIn('[Amazon S3]', cite(lambda key: page if key == 's3' else None, '**Amazon S3**: chỗ cất file.', None, attached, run))


if __name__ == '__main__':
    unittest.main()
