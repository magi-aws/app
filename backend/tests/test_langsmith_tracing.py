"""LangSmith OTLP preserves W3C parents, sessions and redaction without a cloud account."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from test_engine_integration import confirmation
from unittest.mock import AsyncMock, patch

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from iac_studio import tracing
from iac_studio.langsmith_otel import LangSmithOtel, settings
from iac_studio.engine.remote import HttpEngine
from iac_studio.web import create_web_app
from test_engine_integration import call, serve


class LangSmithTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'IAC_TRACE_PROVIDER':'langsmith','IAC_TRACING':'1',
            'LANGSMITH_API_KEY':'private-langsmith-key','LANGSMITH_PROJECT':'fixture-project',
            'IAC_LLM_PROVIDER':'fixture','IAC_ENGINE_MODE':'http','IAC_AUTH_PROVIDER':'disabled'}, clear=True)
        self.env.start(); self.addCleanup(self.env.stop)
        self.exporter = InMemorySpanExporter()
        self.sdk = LangSmithOtel('https://example.invalid','private-langsmith-key','fixture-project',
                                 exporter=self.exporter, sanitize=tracing.sanitize)
        self.addCleanup(self.sdk.shutdown)
        for module in ['iac_studio.tracing._langsmith_client','iac_agent.tracing._langsmith_client']:
            mock = patch(module, return_value=self.sdk)
            mock.start(); self.addCleanup(mock.stop)

    def test_http_engine_mcp_and_worker_have_one_trace_and_thread(self):
        from iac_agent.api import create_app
        from iac_agent.service import RunService, RunStore
        from test_engine_integration import documentation_model
        from iac_agent.workflow import Workflow
        from iac_agent.knowledge.client import McpEndpoint
        from iac_agent.knowledge.service import KnowledgeService
        endpoint = McpEndpoint('terraform','http://127.0.0.1:1')
        with tempfile.TemporaryDirectory() as directory, patch.object(endpoint,'_request',new=AsyncMock(return_value={'text':'fixture documentation'})):
            engine = create_app(RunService(RunStore(Path(directory)/'engine.sqlite'),Workflow(model=documentation_model('Create a private S3 bucket in Tokyo.'), knowledge=KnowledgeService({'terraform':endpoint}))),token='engine-test-token')
            with serve(engine) as upstream, serve(create_web_app(Path(directory)/'app.sqlite',None,engine=HttpEngine(upstream,token='engine-test-token'))) as base:
                status,state=call(base,'/api/v1/conversations',{'text':'Create a private S3 bucket in Tokyo.'},token='')
                self.assertEqual(200,status)
                _, state = call(base, '/api/v1/conversations/' + state['conversation_id'] + '/messages', confirmation(state), token='')
                for _ in range(1500):
                    _,state=call(base,'/api/v1/conversations/'+state['conversation_id'],token='')
                    if state['run'] and state['run']['status']=='SUCCEEDED': break
                    time.sleep(.02)
                self.assertEqual('SUCCEEDED',state['run']['status'])
        self.sdk.flush()
        spans=self.exporter.get_finished_spans()
        roots = [s for s in spans if s.name == 'assistant.turn']
        self.assertEqual(2, len(roots))
        self.assertTrue(all(root.parent is None for root in roots))
        root = roots[-1]
        self.assertTrue({'engine.request','engine.run','workflow.plan','workflow.review','mcp.call'} <= {span.name for span in spans})
        ids={span.context.span_id for span in spans}
        for span in spans:
            self.assertIn(span.context.trace_id, {r.context.trace_id for r in roots}, span.name)
            self.assertEqual(state['conversation_id'],span.attributes.get('langsmith.metadata.thread_id'),span.name)
            if span.parent: self.assertIn(span.parent.span_id,ids)
        payload=json.dumps([dict(span.attributes) for span in spans])
        self.assertNotIn('private-langsmith-key',payload)
        self.assertNotIn('engine-test-token',payload)
        self.assertEqual(f'{root.context.trace_id:032x}',state['routes'][-1]['trace_id'])

    def test_usage_errors_and_secrets_map_to_langsmith_attributes(self):
        with tracing.span('test.turn','agent',session_id='a'*32):
            with tracing.span('model.generate','generation',model='fixture-model') as span:
                span.update(input={'api_key':'private-inline','message':'hello'},output={'reasoning_content':'private reasoning'},usage_details={'input':7,'output':3,'cache_read_input':4,'cache_miss_input':3},metadata={'prompt_cache_hit_tokens':4,'prompt_cache_miss_tokens':3})
            try:
                with tracing.span('broken.tool','tool'): raise RuntimeError('password=private-failure')
            except RuntimeError: pass
        self.sdk.flush()
        spans=self.exporter.get_finished_spans()
        generation=next(span for span in spans if span.name=='model.generate')
        self.assertEqual('llm',generation.attributes['langsmith.span.kind'])
        self.assertEqual(7,generation.attributes['gen_ai.usage.input_tokens'])
        self.assertEqual(3,generation.attributes['gen_ai.usage.output_tokens'])
        self.assertEqual(4,generation.attributes['gen_ai.usage.cache_read.input_tokens'])
        self.assertEqual(3,generation.attributes['gen_ai.usage.cache_miss.input_tokens'])
        self.assertEqual(4,generation.attributes['langsmith.metadata.prompt_cache_hit_tokens'])
        encoded=json.dumps([dict(span.attributes) for span in spans])
        for secret in ['private-inline','private reasoning','private-failure']: self.assertNotIn(secret,encoded)
        error=next(span for span in spans if span.name=='broken.tool')
        self.assertEqual('ERROR',error.status.status_code.name)

    def test_embedded_generation_keeps_the_assistant_trace_and_conversation(self):
        from iac_studio.engine.embedded import EmbeddedEngine
        from iac_studio.assistant.service import AssistantService
        from iac_studio.assistant.repository import ConversationRepository
        from iac_studio.assistant.routing import IntentRouter
        from iac_studio.assistant.tools import AssistantTools
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'embedded.sqlite'
            with patch.dict(os.environ, {'IAC_ENGINE_MODE': 'embedded'}):
                engine = EmbeddedEngine.configured(database)
            service = AssistantService(ConversationRepository(database), AssistantTools(engine), IntentRouter())
            try:
                state = service.create({'text': 'Create private S3 in Tokyo.'})
                state = service.message(state['conversation_id'], confirmation(state))
                for _ in range(1500):
                    state = service.get(state['conversation_id'])
                    if state['run'] and state['run']['status'] == 'SUCCEEDED':
                        break
                    time.sleep(.02)
                self.assertEqual('SUCCEEDED', state['run']['status'])
            finally:
                engine.close()
        self.sdk.flush()
        spans = self.exporter.get_finished_spans()
        roots = [s for s in spans if s.name == 'assistant.turn']
        self.assertEqual(2, len(roots))
        self.assertTrue({'engine.embedded.request', 'engine.run', 'workflow.plan', 'workflow.publish'} <= {span.name for span in spans})
        ids = {span.context.span_id for span in spans}
        for span in spans:
            self.assertIn(span.context.trace_id, {r.context.trace_id for r in roots}, span.name)
            self.assertEqual(state['conversation_id'], span.attributes.get('langsmith.metadata.thread_id'), span.name)
            if span.parent:
                self.assertIn(span.parent.span_id, ids)

    def test_export_failure_does_not_replay_application_actions(self):
        with patch.object(self.sdk,'start_as_current_observation',side_effect=RuntimeError('exporter failed')):
            @tracing.observe('safe.tool','tool')
            def operation(): return 'completed'
            self.assertEqual('completed',operation())

    def test_agent_address_and_project_headers_are_mutually_exclusive(self):
        with patch.dict(os.environ, {'LANGSMITH_AGENT_ID':'magi-aws','LANGSMITH_AGENT_ENVIRONMENT':'local'}):
            with self.assertRaises(ValueError): settings()
            with patch.dict(os.environ, {'LANGSMITH_PROJECT':''}):
                self.assertEqual(('magi-aws','local'),settings()[-2:])
        with patch.dict(os.environ, {'LANGSMITH_ENDPOINT':'http://remote.example'}):
            with self.assertRaises(ValueError): settings()
