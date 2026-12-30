import json
import unittest

from iac_studio.assistant import harness
from iac_studio.assistant.request_plan import decide


def says(*texts):
    return [dict(role='user', text=t) for t in texts]


def fact(name, value, quote, turn=1, state='said', negated=False):
    return dict(name=name, value=value, state=state, quote=quote, turn=turn, negated=negated)


def final(*facts, missing=()):
    return dict(facts=list(facts), missing=list(missing))


class Script:
    """A stand-in for the model: returns prepared replies and keeps what it was shown."""

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def __call__(self, prompt, context):
        self.seen.append(json.loads(json.dumps(context)))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class HarnessTests(unittest.TestCase):
    def setUp(self):
        self.asked = []
        self.tools = harness.standard_tools(dict(plan=dict(goal='shop', facts=[])), None, self.search)

    def search(self, query):
        self.asked.append(query)
        return dict(title='Regions', text='Amazon Bedrock is available in ap-southeast-1.')

    def test_natural_wording_reaches_the_planner_without_a_tool(self):
        text = 'tui cần chỗ chấm điểm con model mỗi tuần, xài hàng có sẵn thôi'
        model = Script(final(fact('request', 'llmops', 'chấm điểm con model'), fact('model_source', 'ready', 'xài hàng có sẵn')))
        facts, missing, trace = harness.run(model, says(text), self.tools)
        self.assertEqual('ready', decide(facts)['chosen'])
        self.assertEqual(['finished'], [s['kind'] for s in trace.steps])
        self.assertFalse(self.asked)

    def test_tool_result_is_returned_to_the_model(self):
        model = Script(dict(tool='search_aws_docs', args=dict(query='Bedrock Region Singapore')),
                       final(fact('request', 'llmops', 'LLMOps'), missing=['model_source']))
        facts, missing, trace = harness.run(model, says('LLMOps ở Singapore có Bedrock không?'), self.tools)
        self.assertEqual(['Bedrock Region Singapore'], self.asked)
        self.assertIn('ap-southeast-1', str(model.seen[1]['results']))
        self.assertEqual((['model_source'], [('tool', 'ok'), ('finished', None)]),
                         (missing, [(s['kind'], s.get('status')) for s in trace.steps]))

    def test_invented_or_unsafe_replies_are_refused(self):
        good = fact('request', 'shop', 'bán bánh')
        for bad in [final(fact('request', 'shop', 'bán xe hơi')), final({**good, 'turn': 2}), final({**good, 'value': 'nuke'}),
                    final({**good, 'state': 'assumed'}), final(good, good), final(), final(good, missing=['request']),
                    final({**good, 'name': ['request']}), {**final(good), 'terraform': 'resource'}, 'text', None, [],
                    dict(tool='delete_bucket', args={}), dict(tool='get_context', args=dict(sql='x')),
                    dict(tool='search_aws_docs', args=dict(query='x' * 201)), dict(tool=['x'], args={})]:
            with self.subTest(bad=bad):
                model = Script(bad, bad)
                facts, _, trace = harness.run(model, says('shop bán bánh'), self.tools)
                self.assertIsNone(facts)
                self.assertIn('fix', model.seen[1])
                self.assertEqual('limit', trace.steps[-1]['reason'])
        self.assertFalse(self.asked)

    def test_every_name_is_explained_and_regions_can_be_joined(self):
        self.assertEqual(set(harness.VALUES), set(harness.GUIDE))
        two = lambda codes: final(fact('request', 'isolated_network', 'vpc'), fact('region', codes, 'sing với tokyo'))
        self.assertTrue(harness.run(Script(two('ap-southeast-1,ap-northeast-1')), says('vpc sing với tokyo'), self.tools)[0])
        for bad in ('ap-southeast-1,', 'ap-southeast-1,ap-southeast-1', 'mars-1'):
            self.assertIsNone(harness.run(Script(two(bad), two(bad)), says('vpc sing với tokyo'), self.tools)[0])
        json.dumps(harness.schema(self.tools, 2))

    def test_prompt_examples_follow_the_rules(self):
        for texts, reply in harness.EXAMPLES:
            reply = json.loads(harness.example(texts, reply).split('Reply: ')[1])
            self.assertIsNone(harness.check_call(reply, self.tools, []) if 'tool' in reply else harness.check_facts(reply, texts), texts)

    def test_one_mistake_can_be_repaired(self):
        model = Script(final(fact('request', 'shop', 'xxx')), final(fact('request', 'shop', 'BÁN  bánh')))
        self.assertTrue(harness.run(model, says('shop bán bánh'), self.tools)[0])

    def test_calls_are_bounded_and_not_repeated(self):
        calls = [dict(tool='search_aws_docs', args=dict(query=str(i))) for i in range(5)]
        model = Script(*calls)
        facts, _, trace = harness.run(model, says('shop bán bánh'), self.tools)
        self.assertIsNone(facts)
        self.assertEqual(harness.MAX_CALLS, len(self.asked))
        self.assertEqual([], model.seen[-1]['tools'])
        self.asked.clear()
        harness.run(Script(calls[0], calls[0], calls[0]), says('shop bán bánh'), self.tools)
        self.assertEqual(['0'], self.asked)

    def test_failures_never_reach_the_person(self):
        self.assertEqual('model_error', harness.run(Script(TimeoutError()), says('shop'), self.tools)[2].steps[-1]['reason'])

        def down(_):
            raise RuntimeError('secret host name')

        tools = harness.standard_tools({}, None, down)
        model = Script(dict(tool='search_aws_docs', args=dict(query='x')), final(fact('request', 'shop', 'shop')))
        facts, _, trace = harness.run(model, says('shop'), tools)
        self.assertTrue(facts)
        self.assertEqual('failed', trace.steps[0]['status'])
        self.assertNotIn('secret', str(model.seen) + str(trace.steps))
