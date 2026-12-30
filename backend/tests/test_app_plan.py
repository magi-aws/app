import unittest

import test_assistant
from iac_studio.assistant import app_plan, planning, topics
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
                    self.assertLessEqual(expected, set(d['components']))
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
                               ('viết cho mình bài thơ về mùa thu', False), ('How much does RDS cost?', False),
                               ('EC2 t3.small ở Tokyo', False), ('Tell me a joke', False), ('S3 là gì?', False)]:
            with self.subTest(text=text):
                state = self.service.create(dict(text=text))
                question = state['messages'][-1].get('question') or {}
                self.assertEqual(expected, question.get('id') == 'app')

    def test_inference_needs_confirmation(self):
        state = self.service.create(dict(text='An app for my shop'))
        self.assertNotIn('needs', state['intake']['steps']['app'])
        fields = state['intake']['readiness']['question']['fields']
        self.assertTrue(next(f for f in fields if f['id']=='needs')['inferred'])
        self.assertIsNone(state['card'])

    def test_generation_and_reload(self):
        state = self.service.create(dict(text='An app to upload photos for 15 staff in Tokyo'))
        def answer(state, **values):
            rows = [dict(field=k, ids=v, custom='', chosen_by_magi=False) for k,v in values.items()]
            self.service.message(state['conversation_id'], dict(text='Looks right, continue', context=[],
                                 expected_version=state['version'], answers=rows))
            return self.service.get(state['conversation_id'])
        fields = state['intake']['readiness']['question']['fields']
        self.assertEqual(['uploads'], next(f for f in fields if f['id']=='needs')['selected'])
        self.assertEqual({'visitors','region'}, {f['id'] for f in fields if f.get('confirmed')})
        state = answer(state, needs=['uploads','data','jobs'], uptime=['must'], code=['source'])
        self.assertIsNone(state['card'])
        plans = state['intake']['readiness']['question']['fields'][0]['options']
        self.assertEqual(1, sum(o.get('recommended',False) for o in plans))
        self.assertIn('Multi-AZ', plans[0]['description'])
        state = answer(state, plan=['0'])
        self.assertIn('HTTPS', state['card']['notice'])
        state = self.settle(state)
        self.assertEqual('SUCCEEDED', state['run']['status'])
        resources = state['run']['requirements']['blueprint']['resources']
        self.assertTrue(next(r for r in resources if r['type']=='rds.instance')['properties']['multi_az'])
        self.assertEqual(2, sum(r['type']=='ec2.instance' for r in resources))
        self.assertLessEqual({'s3.bucket','sqs.queue'}, {r['type'] for r in resources})
        chip = state['suggestions'][0]
        self.assertIn('chat.https', state['routes'][-1]['scores']['chips'])
        self.assertEqual('https', chip['id'])
        reply = self.service.message(state['conversation_id'], dict(text=chip['label'],context=[],expected_version=state['version']))
        self.assertIn('ACM', reply['messages'][-1]['text'])
        self.assertEqual('https',reply['routes'][-1]['clicked'])
        self.assertNotIn('https', [r['id'] for r in reply['suggestions']])
