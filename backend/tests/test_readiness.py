import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from iac_studio.web import create_web_app
from test_engine_integration import call, serve


class ReadinessTests(unittest.TestCase):
    def test_user_and_admin_access_are_enforced_by_api(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_ENGINE_MODE': 'disabled', 'IAC_LLM_PROVIDER': 'fixture',
            'IAC_API_TOKEN': 'user-token', 'IAC_ADMIN_API_TOKEN': 'admin-token',
        }, clear=True):
            app = create_web_app(Path(directory) / 'app.sqlite', None)
            with serve(app) as base:
                for token, role in [('user-token', 'user'), ('admin-token', 'admin')]:
                    status, ready = call(base, '/api/v1/ready', token=token)
                    self.assertEqual(200, status)
                    self.assertEqual(role, ready['role'])
                    for path in ['/api/v1/operations', '/api/v1/status']:
                        self.assertEqual(200 if role == 'admin' else 403, call(base, path, token=token)[0])
                self.assertEqual(401, call(base, '/api/v1/ready', token='wrong')[0])
                self.assertEqual(200, call(base, '/healthz', token='wrong')[0])

    def test_maintenance_blocks_writes_but_preserves_status_and_returns_retry_metadata(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_ENGINE_MODE': 'disabled', 'IAC_LLM_PROVIDER': 'fixture',
            'IAC_ADMIN_API_TOKEN': 'app-test-token', 'IAC_MAINTENANCE_MODE': '1',
        }, clear=True):
            app = create_web_app(Path(directory) / 'app.sqlite', None)
            with serve(app) as base:
                status, value = call(base, '/api/v1/ready')
                self.assertEqual(503, status)
                self.assertEqual('MAINTENANCE_MODE', value['error']['code'])
                self.assertEqual(503, call(base, '/api/v1/conversations', {'text': 'S3 là gì?'})[0])
                self.assertEqual(200, call(base, '/api/v1/status')[0])
                try: response = urlopen(Request(base + '/api/v1/ready', headers={'Authorization': 'Bearer app-test-token'}))
                except HTTPError as error: response = error
                with response:
                    self.assertEqual('30', response.headers['Retry-After'])
                    self.assertRegex(response.headers['X-Request-ID'], '^[0-9a-f]{32}$')

    def test_missing_database_is_unready_and_not_recreated(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_ENGINE_MODE': 'disabled', 'IAC_LLM_PROVIDER': 'fixture',
        }, clear=True):
            database = Path(directory) / 'app.sqlite'
            app = create_web_app(database, None)
            database.unlink()
            with serve(app) as base:
                status, value = call(base, '/api/v1/ready')
                self.assertEqual(503, status)
                self.assertEqual('BACKEND_NOT_READY', value['error']['code'])
                self.assertFalse(database.exists())
                self.assertEqual(200, call(base, '/healthz')[0])
