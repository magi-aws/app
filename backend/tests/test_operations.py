"""Operational UI data stays read-only, authenticated and free of conversation contents."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from iac_studio.engine.remote import HttpEngine
from iac_studio.web import create_web_app
from test_engine_integration import call, serve


class OperationsTests(unittest.TestCase):
    def test_admin_cannot_read_even_a_known_conversation(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_ENGINE_MODE': 'disabled', 'IAC_LLM_PROVIDER': 'fixture', 'IAC_ADMIN_API_TOKEN': 'app-test-token',
        }, clear=True):
            app = create_web_app(Path(directory) / 'app.sqlite', None)
            with serve(app) as base, serve(app.state.admin) as admin:
                text = 'What is S3? private-message-718'
                _, conversation = call(base, '/api/v1/conversations', {'text': text})
                path = '/api/v1/conversations/' + conversation['conversation_id']
                self.assertEqual(200, call(base, path)[0])
                for route in ('/api/v1/conversations', path, path + '/messages'):
                    self.assertEqual(404, call(admin, route)[0])
                for route in ('operations', 'status', 'ready'):
                    status, result = call(admin, '/api/v1/' + route)
                    self.assertEqual(200, status)
                    self.assertNotIn(text, json.dumps(result))

    def test_saved_activity_counts_and_metadata_exclude_source_and_provider_keys(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_ENGINE_MODE': 'disabled', 'IAC_LLM_PROVIDER': 'fixture', 'IAC_ADMIN_API_TOKEN': 'app-test-token',
            'IAC_LANGFUSE_DASHBOARD_URL': 'https://example.com/?token=never-expose-this',
            'IAC_METRICS_DASHBOARD_URL': 'https://example.com/metrics',
            'IAC_LOGS_DASHBOARD_URL': 'https://user:password@example.com/',
        }, clear=True):
            app = create_web_app(Path(directory) / 'app.sqlite', None)
            with serve(app) as base, serve(app.state.admin) as admin:
                self.assertEqual(401, call(admin, '/api/v1/operations', token='wrong')[0])
                status, value = call(admin, '/api/v1/operations')
                self.assertEqual(200, status)
                self.assertEqual(0, value['summary']['decisions'])
                self.assertIsNone(value['summary']['average_route_ms'])
                secret_text = 'S3 là gì? private-content-not-for-observability'
                call(base, '/api/v1/conversations', {'text': secret_text})
                _, value = call(admin, '/api/v1/operations')
                self.assertEqual(1, value['summary']['conversations'])
                self.assertEqual(1, value['summary']['decisions'])
                self.assertEqual(0, value['summary']['errors'])
                self.assertEqual('advise', value['events'][0]['action'])
                self.assertIsNone(value['dashboards']['langfuse'])
                self.assertIsNone(value['dashboards']['logs'])
                self.assertEqual('https://example.com/metrics', value['dashboards']['metrics'])
                self.assertNotIn(secret_text, json.dumps(value))
                self.assertNotIn('never-expose-this', json.dumps(value))
                self.assertEqual('ENGINE_NOT_CONFIGURED', value['engine']['error']['code'])

    def test_remote_engine_reports_configuration_without_claiming_delivery(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_LLM_PROVIDER': 'fixture', 'IAC_ADMIN_API_TOKEN': 'app-test-token',
        }, clear=True):
            from iac_agent.api import create_app
            from iac_agent.service import RunService, RunStore
            from iac_agent.workflow import Workflow
            engine = create_app(RunService(RunStore(Path(directory) / 'engine.sqlite'), Workflow()), token='engine-test-token')
            with serve(engine) as upstream:
                app = create_web_app(Path(directory) / 'app.sqlite', None, engine=HttpEngine(upstream, token='engine-test-token'))
                with serve(app) as base, serve(app.state.admin) as admin:
                    _, value = call(admin, '/api/v1/operations')
                    self.assertEqual('http', value['engine']['mode'])
                    self.assertIsNone(value['engine']['error'])
                    self.assertEqual('fixture', value['engine']['report']['provider'])
                    self.assertEqual('up', next(check for check in value['health']['checks'] if check['id'] == 'engine')['status'])
                    self.assertEqual({'configured': False, 'coverage': 'agents-models-tools', 'delivery_verified': False},
                                     value['engine']['report']['langfuse'])
                    self.assertNotIn('engine-test-token', json.dumps(value))


class SystemStatusTests(unittest.TestCase):
    def test_status_is_authenticated_and_missing_storage_is_not_recreated(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_ENGINE_MODE': 'disabled', 'IAC_LLM_PROVIDER': 'fixture', 'IAC_ADMIN_API_TOKEN': 'app-test-token',
        }, clear=True):
            database = Path(directory) / 'app.sqlite'
            app = create_web_app(database, None)
            with serve(app) as base, serve(app.state.admin) as admin:
                self.assertEqual(401, call(admin, '/api/v1/status', token='wrong')[0])
                self.assertEqual(200, call(base, '/healthz', token='wrong')[0])
                status, value = call(admin, '/api/v1/status')
                self.assertEqual(200, status)
                self.assertEqual('healthy', value['status'])
                checks = {item['id']: item for item in value['checks']}
                self.assertEqual('up', checks['backend']['status'])
                self.assertEqual('up', checks['storage']['status'])
                self.assertEqual('not_configured', checks['engine']['status'])
                self.assertEqual('not_configured', checks['model']['status'])
                self.assertIsNotNone(checks['storage']['latency_ms'])
                database.unlink()
                for path in ('/api/v1/status', '/api/v1/operations'):
                    status, value = call(admin, path)
                    self.assertEqual(200, status)
                    health = value if path.endswith('/status') else value['health']
                    self.assertEqual('degraded', health['status'])
                    checks = {item['id']: item for item in health['checks']}
                    self.assertEqual('down', checks['storage']['status'])
                    self.assertEqual('up', checks['backend']['status'])
                    self.assertFalse(database.exists())
                    if path.endswith('/operations'):
                        self.assertEqual('STORAGE_UNAVAILABLE', value['activity_error']['code'])

    def test_external_health_auth_errors_redirects_and_invalid_config(self):
        from fastapi import FastAPI, Request
        from fastapi.responses import Response
        from iac_studio.assistant.repository import ConversationRepository
        from iac_studio.engine import DisabledEngine
        from iac_studio.operations import OperationsService

        upstream, received = FastAPI(), []

        @upstream.get('/healthy')
        def healthy(request: Request):
            received.append(request.headers.get('Authorization'))
            return Response(status_code=204)

        @upstream.get('/failure')
        def failure():
            return Response('sensitive-upstream-error', status_code=503)

        @upstream.get('/denied')
        def denied():
            return Response('sensitive-upstream-auth-error', status_code=401)

        @upstream.get('/redirect')
        def redirect():
            return Response(status_code=302, headers={'Location': '/healthy'})

        with tempfile.TemporaryDirectory() as directory, serve(upstream) as base, patch.dict(os.environ, {
            'IAC_LANGFUSE_HEALTH_URL': base + '/healthy', 'IAC_LANGFUSE_HEALTH_TOKEN': 'health-secret',
            'IAC_METRICS_HEALTH_URL': base + '/failure', 'IAC_LOGS_HEALTH_URL': base + '/redirect',
        }, clear=True):
            service = OperationsService(ConversationRepository(Path(directory) / 'app.sqlite'), DisabledEngine(), None)
            value = service.status()
            self.assertEqual('degraded', value['status'])
            checks = {item['id']: item for item in value['checks']}
            self.assertEqual('up', checks['langfuse']['status'])
            self.assertEqual('down', checks['metrics']['status'])
            self.assertEqual('down', checks['logs']['status'])
            self.assertEqual(['Bearer health-secret'], received, 'Redirect must not be followed')
            for private in ('health-secret', 'sensitive-upstream-error', base):
                self.assertNotIn(private, json.dumps(value))
            for url, token, code in [(base + '/denied', '', 'HEALTH_AUTH_FAILED'),
                                     (base + '/healthy?token=secret', '', 'HEALTH_CONFIG_INVALID'),
                                     (base + '/healthy', 'bad\r\ninjected', 'HEALTH_CONFIG_INVALID')]:
                service.probes['logs'] = (url, token)
                self.assertEqual(code, service._probe('logs')['error_code'])

    def test_dashboard_and_model_configuration_are_not_verified_health(self):
        from iac_studio.assistant.repository import ConversationRepository
        from iac_studio.engine import DisabledEngine
        from iac_studio.operations import OperationsService
        from unittest.mock import Mock

        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_LANGFUSE_DASHBOARD_URL': 'https://never-request-this.invalid/dashboard',
        }, clear=True), patch('iac_studio.operations.build_opener') as opener:
            model = Mock()
            model.name = 'configured-model'
            service = OperationsService(ConversationRepository(Path(directory) / 'app.sqlite'), DisabledEngine(), model)
            checks = {item['id']: item for item in service.status()['checks']}
            self.assertEqual('unverified', checks['langfuse']['status'])
            self.assertEqual('unverified', checks['model']['status'])
            opener.assert_not_called()
            model.generate.assert_not_called()
            service.probes['logs'] = ('http://127.0.0.1:1/ready', '')
            opener.return_value.open.side_effect = TimeoutError('secret-endpoint-detail')
            check = service._probe('logs')
            self.assertEqual('HEALTH_UNAVAILABLE', check['error_code'])
            self.assertNotIn('secret-endpoint-detail', json.dumps(check))

    def test_engine_online_auth_failure_old_and_malformed_reports(self):
        from fastapi import FastAPI
        from fastapi.responses import JSONResponse
        from iac_studio.assistant.repository import ConversationRepository
        from iac_studio.operations import OperationsService

        upstream = FastAPI()
        response = {'status': 200, 'body': {
            'provider': 'fixture', 'validation': 'catalog', 'workflow': 'python', 'storage': 'sqlite', 'jobs': 'thread-pool',
            'langfuse': {'configured': False}, 'metrics': {'configured': False}, 'secret': 'do-not-expose',
        }}

        @upstream.get('/api/v1/observability')
        def report():
            return JSONResponse(response['body'], status_code=response['status'])

        with tempfile.TemporaryDirectory() as directory, serve(upstream) as base, patch.dict(os.environ, {}, clear=True):
            service = OperationsService(ConversationRepository(Path(directory) / 'app.sqlite'), HttpEngine(base), None)
            value = service.get()
            self.assertEqual('up', next(item for item in value['health']['checks'] if item['id'] == 'engine')['status'])
            self.assertNotIn('do-not-expose', json.dumps(value))
            for status, body, expected, code in [
                (401, {'secret': 'upstream-secret'}, 'down', 'ENGINE_UNAVAILABLE'),
                (404, {'error': {'code': 'ROUTE_NOT_FOUND'}}, 'unverified', 'ROUTE_NOT_FOUND'),
                (200, {'provider': 'bad-report'}, 'down', 'ENGINE_RESPONSE_INVALID'),
                (200, [], 'down', 'ENGINE_RESPONSE_INVALID'),
            ]:
                with self.subTest(status=status, body=body):
                    response.update(status=status, body=body)
                    value = service.status()
                    self.assertEqual('degraded', value['status'])
                    check = next(item for item in value['checks'] if item['id'] == 'engine')
                    self.assertEqual(expected, check['status'])
                    self.assertEqual(code, check['error_code'])
                    self.assertNotIn('upstream-secret', json.dumps(value))

    def test_engine_status_requests_have_short_timeout_and_bounded_responses(self):
        from unittest.mock import MagicMock
        from iac_studio.contracts import RequestError
        engine = HttpEngine('http://127.0.0.1:8001', timeout=15)
        engine.opener = MagicMock()
        response = engine.opener.open.return_value.__enter__.return_value
        response.read.return_value = b'x' * 65537
        with self.assertRaises(RequestError) as error:
            engine.observability()
        self.assertEqual('ENGINE_RESPONSE_INVALID', error.exception.code)
        self.assertEqual(3, engine.opener.open.call_args.kwargs['timeout'])
        response.read.assert_called_once_with(65537)
