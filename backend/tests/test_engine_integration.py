"""Real HTTP separation: independent app storage, optional engine, service auth and outages."""

from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import zipfile

from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse
import uvicorn

from iac_studio.contracts import RequestError
from iac_studio.engine.remote import HttpEngine
from iac_studio.web import create_web_app


@contextmanager
def serve(app):
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        base = f'http://127.0.0.1:{listener.getsockname()[1]}'
        server = uvicorn.Server(uvicorn.Config(app, log_level='critical', access_log=False))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 5
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(.01)
            if not server.started:
                raise RuntimeError('Local HTTP server did not start')
            yield base
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            if thread.is_alive():
                raise RuntimeError('Local HTTP server did not stop')


def call(base, path, body=None, *, token='app-test-token', key=None, raw=False):
    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}
    if key:
        headers['Idempotency-Key'] = key
    request = Request(base + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    try:
        response = urlopen(request, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        payload = response.read()
        return response.status, payload if raw else json.loads(payload)


def confirmation(state):
    return dict(text='create the code', context=[], expected_version=state['card']['revision'])


class EngineIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.settings = patch.dict(os.environ, {'IAC_LLM_PROVIDER': 'fixture', 'IAC_ENGINE_MODE': 'disabled',
                                               'IAC_API_TOKEN': 'app-test-token'}, clear=True)
        self.settings.start()
        self.addCleanup(self.settings.stop)

    def engine_app(self):
        from iac_agent.api import create_app
        from iac_agent.service import RunService, RunStore
        from iac_agent.workflow import Workflow
        runs = RunService(RunStore(self.root / 'engine.sqlite'), Workflow())
        return create_app(runs, token='engine-test-token')

    def test_http_receipt_recovers_an_accepted_run_after_its_response_is_lost(self):
        from unittest.mock import Mock
        from iac_studio.assistant.repository import digest
        with serve(self.engine_app()) as upstream:
            remote = HttpEngine(upstream, token='engine-test-token')
            create = remote.create_run
            def lose_response(body, key):
                create(body, key)
                raise RequestError(503, 'ENGINE_UNAVAILABLE', 'simulated lost response')
            remote.create_run = Mock(side_effect=lose_response)
            app = create_web_app(self.root / 'receipt-app.sqlite', None, engine=remote)
            state = app.state.assistant.create({'text': 'Create a private S3 bucket in Tokyo.'})
            state = app.state.assistant.message(state['conversation_id'], confirmation(state))
            self.assertTrue(state['action_receipt']['recovered'])
            self.assertEqual(1, remote.create_run.call_count)
            stored = app.state.assistant.repository.get(state['conversation_id'])['action_receipt']
            receipt = remote.create_receipt(stored['key'])
            self.assertEqual(state['run']['run_id'], receipt['run_id'])
            self.assertEqual(digest('Create a private S3 bucket in Tokyo.'), receipt['request_sha256'])
            self.assertEqual(401, call(upstream, '/api/v1/run-commands/' + stored['key'], token='wrong')[0])
            with self.assertRaises(RequestError) as error:
                remote.create_receipt('unknown-command')
            self.assertEqual('COMMAND_NOT_FOUND', error.exception.code)

    def settle(self, base, value):
        if value.get('card'):
            return self.message(base, value, 'create the code')
        for _ in range(1500):
            status, value = call(base, '/api/v1/conversations/' + value['conversation_id'])
            self.assertEqual(200, status)
            if not value['run'] or value['run']['status'] in {'SUCCEEDED', 'FAILED', 'WAITING_FOR_INPUT'}:
                return value
            time.sleep(.01)
        self.fail('Generation did not settle')

    def message(self, base, value, text, context=None, key=None):
        status, value = call(base, f"/api/v1/conversations/{value['conversation_id']}/messages", {
            'text': text, 'context': context or [], 'expected_version': value['version'],
        }, key=key)
        self.assertEqual(200, status, value)
        return self.settle(base, value)

    def test_app_import_and_chat_do_not_import_or_require_the_engine_package(self):
        program = '''
import importlib.abc, sys, tempfile
from pathlib import Path
class BlockEngine(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'iac_agent' or fullname.startswith('iac_agent.'):
            raise AssertionError('App tried to import the optional engine: ' + fullname)
sys.meta_path.insert(0, BlockEngine())
from iac_studio.web import create_web_app
from iac_studio.engine.remote import HttpEngine
with tempfile.TemporaryDirectory() as directory:
    app = create_web_app(Path(directory) / 'nested' / 'app.sqlite', None)
    assistant = app.state.assistant
    result = assistant.create({'text': 'S3 là gì?'})
    assert result['run'] is None and result['routes'][-1]['action'] == 'advise'
    assert 'S3' in result['messages'][-1]['text']
    remote = create_web_app(Path(directory) / 'remote.sqlite', None,
                           engine=HttpEngine('http://127.0.0.1:1', timeout=1))
    assert remote.state.assistant.create({'text': 'S3 là gì?'})['run'] is None
assert not any(name == 'iac_agent' or name.startswith('iac_agent.') for name in sys.modules)
'''
        result = subprocess.run([sys.executable, '-c', program], env=dict(os.environ), capture_output=True, text=True, timeout=10)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_backend_without_engine_keeps_chat_and_reports_capability_errors(self):
        with serve(create_web_app(self.root / 'app.sqlite', None)) as base:
            status, config = call(base, '/api/v1/integrations/engine')
            self.assertEqual({'mode': 'disabled', 'configured': False}, config)
            status, deployments = call(base, '/api/v1/integrations/deployments')
            self.assertEqual({'enabled': False, 'approval_required': True}, deployments)
            status, value = call(base, '/api/v1/conversations', {'text': 'Tạo S3 private ở Tokyo.'})
            self.assertEqual(200, status)
            self.assertIsNone(value['run'])
            self.assertFalse(value['busy'])
            self.assertEqual('ENGINE_NOT_CONFIGURED', value['messages'][-1]['error']['code'])
            value = self.message(base, value, 'EC2 và ECS khác nhau thế nào?')
            self.assertIn('ECS', value['messages'][-1]['text'])
            self.assertEqual(401, call(base, '/api/v1/conversations/' + value['conversation_id'], token='wrong')[0])
            self.assertEqual(400, call(base, '/api/v1/conversations', {'text': 'GEMINI_API_KEY=example-secret-value'})[0])

    def test_http_generation_clarification_attachments_cost_and_separate_databases(self):
        with serve(self.engine_app()) as upstream:
            self.assertEqual(401, call(upstream, '/api/v1/runs/' + '0' * 32, token='app-test-token')[0])
            engine = HttpEngine(upstream, token='engine-test-token')
            with serve(create_web_app(self.root / 'app.sqlite', None, engine=engine)) as base:
                self.assertEqual({'enabled': False, 'approval_required': True},
                                 call(base, '/api/v1/integrations/deployments')[1])
                status, rejected = call(base, '/api/v1/runs/' + '0' * 32 + '/deployments', {
                    'expected_run_version': 1, 'expected_account_id': '123456789012', 'variables': {},
                })
                self.assertEqual((503, 'DEPLOYMENT_DISABLED'), (status, rejected['error']['code']))
                body = {'text': 'Tạo S3 private, bật versioning.'}
                status, value = call(base, '/api/v1/conversations', body, key='create')
                self.assertEqual(200, status)
                value = self.settle(base, value)
                self.assertIsNone(value['run'])
                self.assertEqual('NEEDS_INPUT', value['intake']['readiness']['status'])
                _, replay = call(base, '/api/v1/conversations', body, key='create')
                self.assertEqual(value['conversation_id'], replay['conversation_id'])
                self.assertEqual([], replay['run_ids'])
                value = self.message(base, value, 'AWS region là gì?')
                self.assertEqual('NEEDS_INPUT', value['intake']['readiness']['status'])
                value = self.message(base, value, 'Singapore')
                self.assertEqual('SUCCEEDED', value['run']['status'])
                run_id = value['run']['run_id']
                self.assertEqual([run_id], value['run_ids'])
                self.assertTrue(all(url.startswith('/api/v1/') for url in value['run']['artifacts'].values()))
                status, detail = call(base, f'/api/v1/runs/{run_id}/resources/aws_s3_bucket.app')
                self.assertEqual(200, status)
                self.assertEqual('Enabled', detail['bucket_settings']['versioning'])
                value = self.message(base, value, 'Explain this resource', [{'kind': 'resource', 'id': 'aws_s3_bucket.app'}])
                self.assertIn('**Amazon S3**: chỗ cất file trên AWS', value['messages'][-1]['text'])
                status, payload = call(base, value['run']['artifacts']['terraform.zip'], raw=True)
                self.assertEqual(200, status)
                with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                    self.assertIn(b'aws_s3_bucket_versioning', archive.read('main.tf'))
                value = self.message(base, value, 'Chi phí tháng bao nhiêu?')
                self.assertIn('chưa lấy được giá', value['messages'][-1]['text'])
                self.assertNotIn('engine-test-token', json.dumps(value))
        with sqlite3.connect(self.root / 'app.sqlite') as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn('assistant_conversations', tables)
            self.assertNotIn('runs', tables)
        with sqlite3.connect(self.root / 'engine.sqlite') as db:
            self.assertEqual(1, db.execute('SELECT count(*) FROM runs').fetchone()[0])
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='assistant_conversations'").fetchone())

    def test_http_project_inspection_revisions_and_exports(self):
        with serve(self.engine_app()) as upstream:
            with serve(create_web_app(self.root / 'app.sqlite', None, engine=HttpEngine(upstream, token='engine-test-token'))) as base:
                _, value = call(base, '/api/v1/conversations', {'text': 'Read this Terraform:\n```hcl\nresource "aws_vpc" "main" { cidr_block = "10.0.0.0/16" }\n```'})
                self.assertEqual(['aws_vpc.main'], value['project']['nodes'])
                project_id = value['project']['project_id']
                self.assertEqual(200, call(base, value['project']['artifacts']['draft.zip'], raw=True)[0])
                edit = {'expected_revision': 1, 'edits': [{'file': 'main.tf', 'before': '10.0.0.0/16', 'after': '10.2.0.0/16'}]}
                path = f'/api/v1/projects/{project_id}/revisions'
                status, revised = call(base, path, edit, key='revise')
                self.assertEqual(201, status, revised)
                self.assertEqual(2, revised['revision']['number'])
                self.assertEqual(409, call(base, path, edit, key='stale')[0])
                self.assertEqual(2, len(call(base, path)[1]['revisions']))
                _, schema = call(base, '/openapi.json')
                self.assertIn('edits', schema['paths']['/api/v1/projects/{project_id}/revisions']['post']['requestBody']['content']['application/json']['schema']['properties'])

    def test_http_website_package_includes_downloadable_handoff_guide(self):
        with serve(self.engine_app()) as upstream:
            with serve(create_web_app(self.root / 'app.sqlite', None, engine=HttpEngine(upstream, token='engine-test-token'))) as base:
                _, value = call(base, '/api/v1/conversations', {'text': 'Tôi muốn tạo server chạy website.'})
                value = self.settle(base, value)
                for answer in ('Website giới thiệu công ty dùng Node.js', 'Singapore',
                               'Cân bằng / balanced (t3.small)', 'Chuẩn bị server trước / prepare server'):
                    value = self.message(base, value, answer)
                self.assertEqual('SUCCEEDED', value['run']['status'])
                status, guide = call(base, value['run']['artifacts']['README.md'], raw=True)
                self.assertEqual(200, status)
                self.assertIn(b'SSM', guide)

    def test_engine_outage_keeps_conversation_readable_and_does_not_repeat_a_run(self):
        with serve(self.engine_app()) as upstream:
            engine = HttpEngine(upstream, token='engine-test-token', timeout=1)
            app = create_web_app(self.root / 'app.sqlite', None, engine=engine)
            with serve(app) as base:
                _, value = call(base, '/api/v1/conversations', {'text': 'Tạo S3 private ở Tokyo.'})
                value = self.settle(base, value)
                self.assertEqual('SUCCEEDED', value['run']['status'])
        # Both servers stopped. Reopen only the application against its original DB.
        restored = create_web_app(self.root / 'app.sqlite', None, engine=engine)
        with serve(restored) as base:
            _, latest = call(base, '/api/v1/conversations/' + value['conversation_id'])
            self.assertEqual(value['messages'], latest['messages'])
            self.assertEqual(value['run'], latest['run'])
            self.assertEqual('ENGINE_UNAVAILABLE', latest['engine_error']['code'])
            latest = self.message(base, latest, 'EC2 và ECS khác nhau thế nào?')
            self.assertIn('ECS', latest['messages'][-1]['text'])
            latest = self.message(base, latest, 'Tạo S3 private mới riêng ở Singapore.')
            self.assertEqual(value['run_ids'], latest['run_ids'])
            self.assertEqual('ENGINE_UNAVAILABLE', latest['messages'][-1]['error']['code'])
            self.assertFalse(latest['busy'])

    def test_price_timeout_is_local_to_cost_and_preserves_client_validation(self):
        engine = HttpEngine('http://127.0.0.1:1', timeout=30)
        with patch.object(engine.opener, 'open', side_effect=TimeoutError('private upstream detail')) as request:
            with self.assertRaises(RequestError) as error:
                engine.calculate_cost('0' * 32, {'usage': {}}, 'retry-key')
            self.assertEqual('COST_UNAVAILABLE', error.exception.code)
            self.assertEqual(503, error.exception.status)
            self.assertNotIn('private upstream', str(error.exception))
            self.assertEqual(10, request.call_args.kwargs['timeout'])
            with self.assertRaises(RequestError) as error:
                engine.get_run('0' * 32)
            self.assertEqual('ENGINE_UNAVAILABLE', error.exception.code)
            self.assertEqual(30, request.call_args.kwargs['timeout'])
        with patch.object(engine, '_request', side_effect=RequestError(422, 'INVALID_USAGE', 'Invalid usage.')):
            with self.assertRaises(RequestError) as error:
                engine.calculate_cost('0' * 32, {'usage': {}})
            self.assertEqual('INVALID_USAGE', error.exception.code)

    def test_remote_errors_and_redirects_never_expose_service_credentials(self):
        upstream = FastAPI()
        @upstream.get('/api/v1/runs/{identifier}')
        def reject(identifier: str):
            if identifier == '0' * 32:
                return RedirectResponse('/leak')
            return JSONResponse({'error': {'code': 'UNAUTHORIZED', 'message': 'secret-upstream-detail'}}, status_code=401)
        with serve(upstream) as base:
            engine = HttpEngine(base, token='secret-upstream-token')
            for identifier in ('0' * 32, '1' * 32):
                with self.subTest(identifier=identifier), self.assertRaises(RequestError) as error:
                    engine.get_run(identifier)
                self.assertEqual('ENGINE_UNAVAILABLE', error.exception.code)
                self.assertNotIn('secret-upstream', str(error.exception))


if __name__ == '__main__':
    unittest.main()


def documentation_model(request):
    """Offline model adapter that requests the MCP tool in integration traces."""
    from unittest.mock import Mock
    from iac_agent.catalog import fixture_intake, parse_intake, ready
    from iac_agent.terraform import bindings_for, design_for
    intake = fixture_intake(request, [])
    spec, _, _ = ready(*parse_intake(intake))
    model = Mock()
    model.name = 'fixture'
    model.generate.side_effect = [
        intake, {'action': 'call_tool', 'tool': 'search_terraform_provider_docs', 'arguments': {}},
        {'action': 'final', 'design': design_for(spec)}, bindings_for(spec)]
    return model
