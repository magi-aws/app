"""Actual SDK spans: privacy, parent links, async jobs and HTTP engine handoff."""

import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from test_engine_integration import confirmation
from unittest.mock import AsyncMock, patch
import uuid

from iac_studio import tracing
from iac_studio.engine.remote import HttpEngine
from iac_studio.web import create_web_app
from test_engine_integration import call, serve

HAS_SDK = importlib.util.find_spec('langfuse') is not None


class PrivacyTests(unittest.TestCase):
    def test_secret_fields_inline_credentials_known_secrets_and_reasoning_are_redacted(self):
        with patch.dict(os.environ, {'DEEPSEEK_API_KEY': 'private-model-key'}):
            result = tracing.sanitize({'refresh_token': 'private-refresh', 'reasoning_content': 'hidden thoughts',
                'message': 'password=super-secret api_key=private-inline private-model-key',
                'quoted': 'DB_PASSWORD="a private password"',
                'facts': [{'name': 'password', 'value': 'private-fact'}],
                'decisions': {'region': 'ap-southeast-1'}})
        encoded = json.dumps(result)
        for private in ['private-refresh', 'hidden thoughts', 'super-secret', 'private-inline', 'private-model-key', 'a private password', 'private-fact']:
            self.assertNotIn(private, encoded)
        self.assertIn('ap-southeast-1', encoded)

    def test_transport_rejects_invalid_and_zero_parent_ids(self):
        for parent in ['malformed', '00-'+'0'*32+'-'+'0'*16+'-01']:
            self.assertEqual((None, None), tracing.incoming({'traceparent': parent, 'X-Magi-Session-ID': '../foreign'}))


@unittest.skipUnless(HAS_SDK, 'Install backend[observability] to exercise the actual SDK.')
class TraceIntegrationTests(unittest.TestCase):
    def setUp(self):
        from langfuse import Langfuse
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
        self.exporter = InMemorySpanExporter()
        self.sdk = Langfuse(public_key='pk-lf-'+uuid.uuid4().hex, secret_key='sk-lf-test',
            base_url='http://127.0.0.1:1', tracer_provider=TracerProvider(), span_exporter=self.exporter,
            mask=lambda **values: tracing.sanitize(values['data']))
        self.addCleanup(self.sdk.shutdown)
        env = patch.dict(os.environ, {'IAC_LANGFUSE': '1', 'IAC_LLM_PROVIDER': 'fixture',
            'IAC_ENGINE_MODE': 'http', 'IAC_AUTH_PROVIDER': 'disabled'}, clear=True)
        env.start(); self.addCleanup(env.stop)
        for module in ['iac_studio.tracing.client', 'iac_agent.tracing.client', 'iac_studio.web.trace_client']:
            mock = patch(module, return_value=self.sdk)
            mock.start(); self.addCleanup(mock.stop)

    def spans(self):
        self.sdk.flush()
        return self.exporter.get_finished_spans()

    def test_chat_engine_and_parallel_mcp_share_one_trace_and_chat_session(self):
        from iac_agent.api import create_app
        from iac_agent.service import RunService, RunStore
        from test_engine_integration import documentation_model
        from iac_agent.workflow import Workflow
        from iac_agent.knowledge.client import McpEndpoint
        from iac_agent.knowledge.service import KnowledgeService
        endpoint = McpEndpoint('terraform', 'http://127.0.0.1:1')
        with tempfile.TemporaryDirectory() as directory, patch.object(endpoint, '_request', new=AsyncMock(return_value={'text': 'fixture docs'})):
            knowledge = KnowledgeService({'terraform': endpoint})
            engine = create_app(RunService(RunStore(Path(directory)/'engine.sqlite'), Workflow(model=documentation_model('Create a private S3 bucket with versioning in Tokyo.'), knowledge=knowledge)), token='engine-test-token')
            with serve(engine) as upstream:
                app = create_web_app(Path(directory)/'app.sqlite', None, engine=HttpEngine(upstream, token='engine-test-token'))
                with serve(app) as base:
                    status, state = call(base, '/api/v1/conversations', {'text': 'Create a private S3 bucket with versioning in Tokyo.'}, token='')
                    self.assertEqual(200, status)
                    _, state = call(base, '/api/v1/conversations/' + state['conversation_id'] + '/messages', confirmation(state), token='')
                    for _ in range(1500):
                        _, state = call(base, '/api/v1/conversations/'+state['conversation_id'], token='')
                        if state['run'] and state['run']['status'] == 'SUCCEEDED': break
                        time.sleep(.02)
                    self.assertEqual('SUCCEEDED', state['run']['status'])
                    spans = self.spans()
                    roots = [s for s in spans if s.name == 'assistant.turn']
                    self.assertEqual(2, len(roots))
                    self.assertTrue(all(root.parent is None for root in roots))
                    root = roots[-1]
                    ids = {span.context.span_id for span in spans}
                    expected = {'understanding', 'router.decision', 'tool.engine.generate', 'engine.request',
                                'engine.run', 'workflow.plan', 'workflow.write_and_check', 'workflow.review', 'mcp.call'}
                    expected.update('steps.' + key for key in ('turn', 'facts', 'need', 'options', 'choice', 'gap', 'check'))
                    self.assertTrue(expected <= {s.name for s in spans})
                    for span in spans:
                        self.assertIn(span.context.trace_id, {r.context.trace_id for r in roots}, span.name)
                        self.assertEqual(state['conversation_id'], span.attributes.get('session.id'), span.name)
                        if span.parent:
                            self.assertIn(span.parent.span_id, ids, span.name)
                    self.assertEqual(f'{root.context.trace_id:032x}', state['routes'][-1]['trace_id'])
                    self.assertNotIn('engine-test-token', json.dumps([dict(s.attributes) for s in spans]))
                    tool = next(s for s in spans if s.name == 'mcp.call')
                    self.assertIsNotNone(tool.parent)

    def test_standalone_tool_does_not_attach_to_an_unexported_framework_span(self):
        from opentelemetry import trace
        framework = trace.NonRecordingSpan(trace.SpanContext(
            trace_id=int('d' * 32, 16), span_id=int('e' * 16, 16), is_remote=False))
        with trace.use_span(framework):
            with tracing.span('pricing.calculate', 'tool'):
                with tracing.span('pricing.public.lookup', 'tool'):
                    pass
        spans = self.spans()
        root = next(s for s in spans if s.name == 'pricing.calculate')
        child = next(s for s in spans if s.name == 'pricing.public.lookup')
        self.assertIsNone(root.parent)
        self.assertNotEqual(framework.get_span_context().trace_id, root.context.trace_id)
        self.assertEqual(root.context.span_id, child.parent.span_id)
        self.assertEqual(root.context.trace_id, child.context.trace_id)

    def test_model_generation_records_usage_and_never_records_hidden_reasoning(self):
        from iac_studio.llm.openai_compatible import OpenAICompatible
        model = OpenAICompatible('http://127.0.0.1:1', 'fixture-model')
        reply = {'choices': [{'finish_reason': 'stop', 'message': {'content': '{"action":"advise"}',
                  'reasoning_content': 'private internal chain'}}], 'usage': {'prompt_tokens': 7, 'completion_tokens': 3}}
        with patch('iac_studio.llm.openai_compatible.post_json', return_value=reply):
            with tracing.span('test.turn', 'agent', session_id='a'*32):
                model.generate('test prompt', {'message': 'hello', 'refresh_token': 'private-refresh'})
        generation = next(s for s in self.spans() if s.name == 'model.generate')
        self.assertEqual('generation', generation.attributes['langfuse.observation.type'])
        self.assertEqual('fixture-model', generation.attributes['langfuse.observation.model.name'])
        self.assertEqual({'input': 7, 'output': 3}, json.loads(generation.attributes['langfuse.observation.usage_details']))
        serialized = json.dumps(dict(generation.attributes))
        self.assertNotIn('private internal chain', serialized)
        self.assertNotIn('private-refresh', serialized)

    def test_recovered_job_keeps_its_original_trace_and_session_without_changing_command_version(self):
        from iac_agent.repository import RunStore
        from iac_agent.service import RunService
        from iac_agent.workflow import Workflow
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'engine.sqlite'
            store = RunStore(path)
            accepted, _ = store.create('Create a private S3 bucket with versioning in Tokyo.', 'resume-test')
            run_id = accepted['run_id']
            version = store.get(run_id)['run_version']
            with tracing.span('original.turn', 'agent', session_id='c'*32):
                link = tracing.headers()
                store.trace_link(run_id, 1, link)
                original_trace = tracing.trace_id()
            self.assertEqual(version, store.get(run_id)['run_version'])
            service = RunService(RunStore(path), Workflow())
            service.close()
            self.assertEqual('SUCCEEDED', store.get(run_id)['status'])
            resumed = next(s for s in self.spans() if s.name == 'engine.resume')
            self.assertEqual(original_trace, f'{resumed.context.trace_id:032x}')
            self.assertEqual('c'*32, resumed.attributes['session.id'])

    def test_error_span_keeps_error_code_without_exception_secret(self):
        @tracing.observe('broken.tool', 'tool')
        def broken():
            raise RuntimeError('password=private-value')
        with self.assertRaises(RuntimeError):
            with tracing.span('test.turn', 'agent', session_id='b'*32):
                broken()
        span = next(s for s in self.spans() if s.name == 'broken.tool')
        self.assertEqual('ERROR', span.attributes['langfuse.observation.level'])
        self.assertNotIn('private-value', json.dumps(dict(span.attributes)))

    def test_exporter_start_failure_does_not_change_application_result_or_exception(self):
        @tracing.observe('test.operation')
        def operation():
            return 'business result'
        with patch.object(self.sdk, 'start_as_current_observation', side_effect=RuntimeError('exporter unavailable')):
            self.assertEqual('business result', operation())
            with self.assertRaisesRegex(ValueError, 'business error'):
                with tracing.span('test.operation'):
                    raise ValueError('business error')
