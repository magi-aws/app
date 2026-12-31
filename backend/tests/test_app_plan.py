import unittest

import re
import test_assistant
from iac_studio.assistant import app_plan, design, planning, topics
from iac_studio.assistant.planning import SG, JP, DE, US


class PlanningTests(unittest.TestCase):
    def test_rules(self):
        for needs, visitors, uptime, code, size, count, expected in [
            (['pages'], 'large', 'must', 'image', 'CloudFront', 0, {'static_site', 'https'}),
            (['accounts'], 'few', 'ok', 'none', 't3.micro', 1, {'database', 'backup', 'private_database'}),
            (['data'], 'medium', 'must', 'source', 't3.small', 2, {'database_multi_az', 'multi_az', 'load_balancer'}),
            (['uploads'], 'small', 'ok', 'image', 'small', 1, {'container', 'bucket_uploads'}),
            (['jobs'], 'large', 'ok', 'image', 'medium', 2, {'queue', 'autoscaling', 'load_balancer'}),
            (['jobs','uploads','accounts'], 'medium', 'ok', 'source', 't3.small', 1, {'queue','bucket_uploads','database'}),
        ]:
            with self.subTest(needs=needs):
                designs = planning.options(dict(needs=needs, visitors=visitors, uptime=uptime, region=SG, code=code))
                self.assertEqual(count, designs[0]['count'])
                self.assertLessEqual(len(designs), 3)
                for d in designs:
                    self.assertEqual(size, d['size'])
                    self.assertLessEqual(expected - ({'autoscaling'} if d is not designs[0] else set()), set(d['components']))
                    self.assertTrue(d['encrypted'])
                    self.assertFalse(d['ssh_open'] or d['public_uploads'])
                    for vi in (True, False):
                        self.assertIn('chưa gồm' if vi else 'excluding', planning.estimate(d,vi))

    def test_known_facts_are_not_questions(self):
        for message, expected in [
            ('vài chục đơn một ngày', dict(visitors='small')),
            ('15 staff', dict(visitors='small')),
            ('never go down', dict(uptime='must')),
            ('ngưng là bệnh nhân không đặt được', dict(uptime='must')),
            ('chỉ đọc', dict(needs=['pages'])),
            ('trăm nghìn lượt', dict(visitors='large')),
            ('2,500 visits per day', dict(visitors='medium')),
            ('under 100 users', dict(visitors='small')),
            ('source code on GitHub in Berlin', dict(code='source', region=DE)),
            ('app ở Hà Nội', dict(region=SG)),
            ('Tokyo, already a Docker image', dict(code='image', region=JP)),
            ('US customers with sudden peaks', dict(region=US,visitors='large')),
            ('Mỹ, chưa viết', dict(region=US,code='none')),
        ]:
            with self.subTest(message=message):
                facts = planning.extract(message)
                self.assertEqual(expected, {k: facts.get(k) for k in expected})
                state = tuple(tuple(facts[k]) if k=='needs' and k in facts else facts.get(k) for k in planning.DOMAINS)
                self.assertFalse(planning.scores(state).keys() & expected.keys())
        self.assertEqual({'region'}, set(planning.scores((None, ('pages',), None, None, None))))
        self.assertFalse(app_plan.starts('EC2 t3.small ở Tokyo', {}))
        self.assertFalse(app_plan.starts('Create a static website in Singapore with AWS WAF.', {}))

    def test_vietnamese_scaling_estimate(self):
        facts = planning.extract('Web bán hàng dùng Auto Scaling ở Singapore')
        self.assertEqual('large', facts['visitors'])
        design, fixed = planning.options(dict(needs=['data'], visitors='large', uptime='ok', region=SG, code='source'))
        self.assertNotIn('autoscaling', fixed['components'])
        actual = app_plan.supported(design)
        self.assertIn('autoscaling', actual['components'])
        self.assertIn('85 USD/tháng, 162 USD/tháng nếu chạy 6 server', planning.estimate(actual, True))

    def test_no_badges_or_preselection(self):
        for vi in (True, False):
            for key in app_plan.QUESTIONS:
                q = app_plan.field(key, [], vi)
                self.assertEqual([], q['selected'])
                self.assertIn('unknown', [o['value'] for o in q['options']])
                self.assertTrue(q['reason'])
                for o in q['options']:
                    self.assertFalse(o.get('recommended'))
                    self.assertNotRegex(o['label'], r'vCPU|RAM|Docker|subnet|zone|t3\.')

    def test_rank_uses_confirmed_facts(self):
        run = dict(status='SUCCEEDED', report=dict(checks=[dict(id=k, status='PASS') for k in ('s3.private', 's3.versioning')]), requirements=dict(spec=dict(s3=True, versioning=False)))
        for tag, first in [('secret','access'),('share','share'),('keep','loss')]:
            state = dict(messages=[], brief=dict(intake=dict(steps=dict(app=dict(priorities=[tag])))))
            rows = [r for r in topics.suggest(state,run,False) if r['group']=='chat']
            self.assertEqual(first, rows[0]['id'])
            self.assertLessEqual(len(rows), 3)
            self.assertFalse(any(r.get('recommended') or r['id'] in ('undo','apply') for r in rows))
            self.assertTrue(all(topics.answers(state,run,False).get(r['id']) for r in rows))


class ConversationTests(unittest.TestCase):
    setUp = test_assistant.AssistantTests.setUp
    tearDown = test_assistant.AssistantTests.tearDown
    settle = test_assistant.AssistantTests.settle

    def test_first_message_about_any_work_gets_the_questions(self):
        for text, expected in [('Tiệm nail của mẹ mình muốn khách đặt lịch trước', True), ('Diễn đàn hỏi đáp cho cộng đồng', True),
                               ('Gửi mail nhắc lịch cho bệnh nhân mỗi sáng', True), ('A members only recipe club', True),
                               ('A tool where our drivers log their fuel', True),
                               ('muốn làm game realtime', True), ('hạ tầng để triển khai game reail time', True),
                               ('build a multiplayer game', True), ('muốn làm mạng xã hội', True),
                               ('muốn làm karaoke', True), ('muốn làm livestream', True),
                               ('tạo hạ tầng', False), ('làm thơ', False), ('AWS', False),
                               ('viết cho mình bài thơ về mùa thu', False), ('How much does RDS cost?', False),
                               ('EC2 t3.small ở Tokyo', False), ('Tell me a joke', False), ('S3 là gì?', False)]:
            with self.subTest(text=text):
                state = self.service.create(dict(text=text))
                question = state['messages'][-1].get('question') or {}
                self.assertEqual(expected, question.get('id') == 'app')

    def test_inference_needs_confirmation(self):
        state = self.service.create(dict(text='An app for my shop'))
        self.assertNotIn('needs', state['intake']['steps']['app']['explicit'])
        fields = state['intake']['readiness']['question']['fields']
        self.assertTrue(next(f for f in fields if f['id']=='needs')['inferred'])
        self.assertIsNone(state['card'])

    def test_grounds_need_a_checked_aws_page(self):
        from types import SimpleNamespace
        from iac_studio.contracts import RequestError
        base = dict(needs=['accounts'], visitors='small', region=SG, code='source')
        two = planning.options(dict(base, uptime='must'))[0]
        one = planning.options(dict(base, uptime='ok'))[0]
        asked = []

        def page(key):
            asked.append(key)
            if key == 'load balancer':
                raise RequestError(503, 'ENGINE_UNAVAILABLE', 'down')
            return dict(title=key, url='https://docs.aws.amazon.com/' + key)
        found = app_plan.grounds(SimpleNamespace(aws_page=page), two, True)
        self.assertEqual(['two zones', 'rds standby'], [g['title'] for g in found])
        self.assertEqual({'two zones', 'load balancer', 'rds standby'}, set(asked))
        self.assertEqual(['rds'], [g['title'] for g in app_plan.grounds(SimpleNamespace(aws_page=page), one, False)])
        self.assertEqual([], app_plan.grounds(SimpleNamespace(aws_page=lambda key: None), two, True))
        self.assertEqual([], app_plan.grounds(SimpleNamespace(), two, True))

    def test_data_kept_in_vietnam(self):
        kept = app_plan.kept_in_vietnam
        self.assertTrue(kept('Web bán hàng. Dữ liệu phải nằm tại Việt Nam'))
        self.assertTrue(kept('Customer data must stay in Vietnam'))
        self.assertFalse(kept('Web bán hàng cho khách ở Việt Nam, lưu dữ liệu đơn hàng'))
        self.assertFalse(kept('Khách phải đăng nhập. Shop ở Việt Nam, có dữ liệu đơn hàng'))
        state = self.service.create(dict(text='An online shop, customer data must stay in Vietnam, downtime is fine'))
        state = self.service.message(state['conversation_id'], dict(text='Continue', context=[], expected_version=state['version'],
            answers=[dict(field='plan', ids=['0'], custom='', chosen_by_magi=False)]))
        self.assertIn('AWS has no Region in Vietnam, so this design uses Singapore', state['card']['notice'])

    def test_scaling_cards(self):
        for need, titles, low, high in [
            ('downtime is fine', ['One server, lowest cost', 'Two servers for fewer interruptions'], 1, 1),
            ('must stay online', [], 2, 2),
            ('auto scaling, downtime is fine', ['Adds servers when it gets busy', 'Two fixed servers'], 2, 6),
        ]:
            with self.subTest(need=need):
                state = self.service.create(dict(text='An online shop in the US, ' + need))
                if titles:
                    cards = state['intake']['readiness']['question']['fields'][0]['options']
                    self.assertEqual(titles, [card['label'] for card in cards])
                    self.assertTrue(cards[0]['recommended'])
                if high == 6:
                    self.assertIn('67 USD/month', cards[0]['description'])
                    self.assertIn('128 USD/month', cards[0]['description'])
                if titles:  # One sensible design is not a question.
                    state = self.service.message(state['conversation_id'], dict(text='Continue', context=[],
                        expected_version=state['version'], answers=[dict(field='plan', ids=['0'], custom='', chosen_by_magi=False)]))
                self.assertEqual(1, state['card']['notice'].count('Keep files and data off the server'))
                self.assertLessEqual(len(state['card']['notice'].splitlines()), 7)
                run = self.settle(state)['run']
                self.assertEqual('SUCCEEDED', run['status'])
                server, = [r for r in run['requirements']['blueprint']['resources'] if r['type']=='ec2.instance']
                self.assertEqual(dict(min_size=low, max_size=high), server['properties']['scaling'])

    def test_generation_and_reload(self):
        state = self.service.create(dict(text='An app to upload photos for 15 staff in Tokyo'))
        def answer(state, **values):
            rows = [dict(field=k, ids=v, custom='', chosen_by_magi=False) for k,v in values.items()]
            self.service.message(state['conversation_id'], dict(text='Looks right, continue', context=[],
                                 expected_version=state['version'], answers=rows))
            return self.service.get(state['conversation_id'])
        fields = state['intake']['readiness']['question']['fields']
        self.assertEqual(['uploads'], next(f for f in fields if f['id']=='needs')['selected'])
        self.assertEqual({'visitors','region','needs'}, {f['id'] for f in fields if f.get('confirmed') and not f['inferred']})
        state = answer(state, needs=['uploads','data','jobs'], uptime=['must'], code=['source'])
        self.assertIn('HTTPS', state['card']['notice'])
        state = self.settle(state)
        self.assertEqual('SUCCEEDED', state['run']['status'])
        resources = state['run']['requirements']['blueprint']['resources']
        self.assertTrue(next(r for r in resources if r['type']=='rds.instance')['properties']['multi_az'])
        server, = [r for r in resources if r['type']=='ec2.instance']
        self.assertEqual(dict(min_size=2, max_size=2), server['properties']['scaling'])
        self.assertLessEqual({'s3.bucket','sqs.queue'}, {r['type'] for r in resources})
        ids = [row['id'] for row in state['suggestions']]
        self.assertEqual(['change_scale', 'run', 'https'], ids)
        self.assertIn('chat.https', state['routes'][-1]['scores']['chips'])
        chip = state['suggestions'][2]
        reply = self.service.message(state['conversation_id'], dict(text=chip['label'],context=[],expected_version=state['version']))
        self.assertIn('ACM', reply['messages'][-1]['text'])
        self.assertEqual('https',reply['routes'][-1]['clicked'])
        self.assertNotIn('https', [r['id'] for r in reply['suggestions']])

    def test_short_changes(self):
        task = '2 private EC2 t3.micro public ALB 2 zones ap-southeast-1 auto scaling 2 to 2 RDS PostgreSQL multi-az'
        for text, expected in [
            ('1 server', task.replace('2 private', '1 private').replace('2 to 2', '1 to 1')),
            ('chỉ cần một server thôi', task.replace('2 private', '1 private').replace('2 to 2', '1 to 1')),
            ('thêm 1 server', task.replace('2 private', '3 private').replace('2 to 2', '3 to 3')),
            ('from 2 to 5 servers', task.replace('2 to 2', '2 to 5')),
            ('server lớn hơn', task.replace('t3.micro', 't3.small')),
            ('bỏ database', task.replace(' RDS PostgreSQL multi-az', '')),
            ('remove multi-az', task.replace(' multi-az', '')),
            ('thêm S3 lưu file', task + ' private S3 uploads'),
            ('đổi sang Tokyo', task.replace('ap-southeast-1', 'ap-northeast-1')),
        ]:
            with self.subTest(text=text):
                self.assertEqual(expected, design.app_task(design.adjust(task, text)[0]))
        for text in ['1 server có đủ không?', 'tạo web khác với 1 server', '2 server', 'cảm ơn', 'tại sao cần 2 server']:
            with self.subTest(text=text):
                self.assertIsNone(design.adjust(task, text))
        self.assertIsNone(design.adjust('Create a private S3 bucket', '1 server'))

    def test_suggested_changes_fit_the_design_and_work(self):
        base = '{0} private EC2 t3.micro public ALB 2 zones ap-southeast-1 auto scaling {0} to {1}'
        seen = set()
        for low, high in [(1, 1), (2, 2), (2, 5)]:
            for extras in ['', ' RDS PostgreSQL', ' RDS PostgreSQL multi-az', ' RDS PostgreSQL multi-az private S3 uploads']:
                for uptime in ['must', 'save']:
                    task = base.format(low, high) + extras
                    state = dict(messages=[], draft=dict(design=True, text=task), brief=dict(intake=dict(steps=dict(app=dict(uptime=uptime)))))
                    for vi in (True, False):
                        for row in topics.suggest(state, None, vi):
                            with self.subTest(task=task, label=row['label']):
                                self.assertNotEqual(task, design.app_task(design.adjust(task, row['label'])[0]))
                                self.assertFalse(uptime == 'must' and row['id'] in ('change_one', 'change_single'))
                                seen.add(row['id'])
        self.assertEqual({'change_scale', 'change_standby', 'change_files', 'change_one', 'change_single'}, seen)

    def test_the_card_quotes_the_number_of_people_given(self):
        state = self.service.create(dict(text='Mình muốn làm app đặt hàng cho 15 nhân viên ở Hà Nội'))
        state = self.service.message(state['conversation_id'], dict(text='Tiếp', context=[], expected_version=state['version'],
            answers=[dict(field='uptime', ids=['must'], custom='', chosen_by_magi=False)]))
        self.assertEqual(dict(need='15 nhân viên', picks=['2 × EC2 t3.micro'], source='you'), state['card']['why'][0])

    def test_a_finished_design_is_never_forgotten(self):
        state = self.service.create(dict(text='muốn làm game realtime'))
        def say(text, **extra):
            return self.settle(self.service.message(state['conversation_id'], dict(
                text=text, context=[], expected_version=state['version'], **extra)))
        state = self.service.message(state['conversation_id'], dict(text='Tiếp', context=[], expected_version=state['version'],
            answers=[dict(field='uptime', ids=['must'], custom='', chosen_by_magi=False)]))
        self.assertEqual([('Khoảng 100 người mỗi ngày', 'guess'), ('Server lỗi thì vẫn phải chạy', 'you'), ('Đăng nhập và lưu dữ liệu', 'guess'),
                          ('Người dùng ở Việt Nam, Đông Nam Á', 'guess')], [(row['need'], row['source']) for row in state['card']['why']])
        self.assertEqual(['2 × EC2 t3.micro'], state['card']['why'][0]['picks'])
        self.assertRegex(state['card']['cost'], r'^Khoảng \d+ USD/tháng$')
        state = self.settle(state)
        self.assertEqual(['Planner', 'Writer', 'Reviewer', 'Draw'], list(dict.fromkeys(row['agent'] for row in state['run']['activity'])))
        self.assertNotIn('draft_source', state['run'])
        for text, reply in [('làm cho nó khỏe hơn', 'giữ thiết kế'), ('muốn làm karaoke', 'hội thoại mới'),
                            ('50 server', '1 đến 10'), ('Tạo code', 'đã có sẵn')]:
            with self.subTest(text=text):
                run = state['run']['run_id']
                state = say(text)
                self.assertIn(reply, state['messages'][-1]['text'])
                self.assertEqual(run, state['run']['run_id'])
        run = state['run']['run_id']
        draft = self.service.message(state['conversation_id'], dict(text='1 server', context=[], expected_version=state['version']))
        self.assertEqual(dict(need='1 server', picks=['1 × EC2 t3.micro'], source='you'), draft['card']['why'][0])
        self.assertIn('RDS PostgreSQL Multi-AZ', [pick for row in draft['card']['why'] for pick in row['picks']])
        state = self.settle(draft)
        self.assertNotEqual(run, state['run']['run_id'])
        self.assertIn('Đã đổi: 1 server.', [m.get('text', '') for m in state['messages']][-3])
        self.assertIn('Singapore', state['messages'][-1]['text'])

    def test_every_kind_reaches_a_card(self):
        for kind, phrase, expected in [
            ('forum', 'diễn đàn', 'accounts data uploads'), ('shop', 'bán hàng', 'accounts data'),
            ('booking', 'phòng khám cần hệ thống đặt lịch', 'data'), ('booking', 'tiệm nail đặt lịch', 'data'),
            ('booking', 'khach san dat phong', 'data'), ('page', 'quán cà phê', 'pages'),
            ('blog', 'portfolio', 'pages'), ('news', 'tin tức', 'pages'), ('school', 'trường học', 'accounts data uploads'),
            ('staff', 'công cụ nội bộ', 'accounts data'), ('sharing', 'file sharing', 'accounts uploads'),
            ('video', 'video', 'uploads jobs'), ('chat', 'chat', 'accounts data'), ('sender', 'email reminders', 'data jobs'),
            ('events', 'bán vé', 'data'), ('members', 'paid membership', 'accounts data'), ('api', 'backend', 'data'),
            ('forum+chat', 'forum and chat', 'accounts data uploads'), ('forum', 'dien dan chi doc', 'pages'),
            ('shop', 'shop không cần tài khoản', 'data'), ('shop', 'shop ngưng là mất khách', 'accounts data'),
            ('booking', 'salon không được sập', 'data'),
        ]:
            for prefix in ('', 'web '):
                with self.subTest(text=prefix + phrase):
                    state = self.service.create(dict(text=prefix + phrase))
                    steps = state['intake']['steps']
                    self.assertEqual(kind, steps['app']['kind'])
                    self.assertEqual(expected.split(), steps['app']['needs'])
                    if steps['app']['uptime'] == 'must' or 'sập' in phrase or 'ngưng' in phrase:
                        self.assertEqual('must', steps['app']['uptime'])
                        self.assertTrue(state['card'])
                    for _ in range(2):
                        if state['card']:
                            break
                        fields = state['intake']['readiness']['question']['fields']
                        pending = [q for q in fields if not q.get('confirmed')]
                        self.assertLessEqual(len(pending), 2)
                        answers = dict(uptime='ok', login='no', plan='0')
                        rows = [dict(field=q['id'], ids=[answers[q['id']]], custom='', chosen_by_magi=False) for q in pending]
                        self.service.message(state['conversation_id'], dict(text='Continue', context=[], answers=rows,
                                             expected_version=state['version']))
                        state = self.service.get(state['conversation_id'])
                    self.assertIsNone(state['run'])
                    self.assertEqual(1, len(re.findall('Thiết kế này lo chỗ chạy|This covers hosting', state['card']['notice'])))
                    self.assertTrue(state['card']['editor'])

    def test_unknown_accepts_free_text(self):
        state = self.service.create(dict(text='mình có cái app viết xong rồi muốn đưa lên mạng'))
        q, = state['intake']['readiness']['question']['fields']
        self.assertEqual('kind', q['id'])
        self.assertEqual(4, len(q['options']))
        state = self.service.message(state['conversation_id'], dict(text='trang giới thiệu quán cà phê', context=[],
                                     expected_version=state['version']))
        self.assertIn('Amazon CloudFront', state['card']['services'])
