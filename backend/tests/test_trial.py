"""Trial boundary checks against the application's registered routes."""
import io
import os
from pathlib import Path
import tempfile
import time
import shutil
import unittest
from test_engine_integration import confirmation
from unittest.mock import patch
import zipfile

from fastapi.testclient import TestClient

from iac_studio.identity import Actor, current_actor
from iac_studio.web import create_web_app, require_auth
from test_auth import BOB, identity_server


class TrialTests(unittest.TestCase):
    def test_loopback_only(self):
        for host, settings in [('0.0.0.0', {}), ('::', {}), ('localhost', {'IAC_ENVIRONMENT': 'trial'}),
                               ('localhost', {'IAC_ALLOWED_HOSTS': 'localhost,example.org'}),
                               ('localhost', {'IAC_ADMIN_ALLOWED_HOSTS': '*'})]:
            with self.subTest(host=host, settings=settings), patch.dict(os.environ, settings, clear=True):
                with self.assertRaisesRegex(ValueError, 'Authentication required'):
                    require_auth(host)
        with patch.dict(os.environ, {}, clear=True):
            for host in ('127.0.0.1', '::1', 'localhost'):
                require_auth(host)

    def setUp(self):
        self.verbose = os.getenv("PRINT_MATRIX")
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        url, _ = self.enterContext(identity_server())
        self.enterContext(patch.dict(os.environ, {
            'IAC_AUTH_PROVIDER': 'supabase', 'IAC_SUPABASE_URL': url,
            'IAC_SUPABASE_PUBLISHABLE_KEY': 'sb_publishable_test', 'IAC_ENGINE_MODE': 'embedded',
            'IAC_LLM_PROVIDER': 'fixture', 'IAC_WORKFLOW': 'python', 'IAC_VALIDATION': 'catalog',
        }, clear=True))
        (root / 'assets').mkdir()
        for name in ('index.html', 'assets/test.js', 'unavailable.html'):
            (root / name).write_text('test')
        self.app = create_web_app(root / 'test.sqlite', root, admin_frontend=root)
        self.client = self.enterContext(TestClient(self.app, base_url='https://localhost'))
        self.admin = self.enterContext(TestClient(self.app.state.admin, base_url='https://localhost'))
        self.repository = self.app.state.assistant.repository

    def seed(self, run):
        token = current_actor.set(Actor(BOB, 'user'))
        try:
            return self.repository.create({}, None, {'runs': [run], 'active_run_id': run,
                'project': {'project_id': 'b' * 32}})[0]['conversation_id']
        finally:
            current_actor.reset(token)

    def test_all_routes(self):
        run = 'a' * 32
        identifier = self.seed(run)
        params = dict(chat_path=identifier + '/architecture', conversation_id=identifier, run_id=run, project_id='b'*32, deployment_id='d'*32,
                      commit='c'*40, address='aws_s3_bucket.site', revision='1', filename='main.tf', artifact='main.tf', identifier='e'*32)
        public = {'/', '/home', '/account', '/c/' + identifier + '/architecture', '/assets/test.js', '/unavailable.html', '/healthz', '/docs', '/redoc', '/openapi.json',
                  '/docs/oauth2-redirect', '/api/v1/auth/config'}
        engine = self.app.state.engine
        self.enterContext(patch.object(engine, 'get_deployment', return_value={'run_id': run}))
        self.enterContext(patch.object(engine, 'aws_identity', return_value={}))
        self.enterContext(patch.object(engine, 'knowledge_status', return_value={}))
        for admin, client in [(False, self.client), (True, self.admin)]:
            for route in client.app.routes:
                path = '/assets/test.js' if route.path == '/assets' else route.path_format.format(**params)
                for method in sorted(getattr(route, 'methods', ['GET', 'HEAD'])):
                    for actor in ('', 'expired', 'alice', 'admin'):
                        with self.subTest(admin=admin, method=method, route=route.path, actor=actor):
                            headers = {'Authorization': 'Bearer ' + actor} if actor else {}
                            body = {'expected_version': 1, 'plan_sha256': '0'*64, 'confirmation': 'APPLY'}
                            if path == '/api/v1/conversations':
                                body = {'text': 'adopt', 'run_id': run}
                            response = client.request(method, path, headers=headers,
                                json=body if method == 'POST' else None)
                            code = response.status_code
                            if self.verbose:
                                print(admin, method, route.path, actor, code)
                            if path in public and method == 'GET':
                                self.assertEqual(200, code)
                            elif not actor or actor == 'expired':
                                self.assertEqual(401, code)
                            elif path in public and method == 'HEAD' and not admin:
                                self.assertEqual(200, code)
                            elif admin and actor == 'admin' and method == 'POST' and path.endswith('/reply'):
                                self.assertEqual(400, code)
                            elif admin and actor == 'admin' and method == 'POST' and path == '/api/v1/admin/notifications':
                                self.assertEqual(400, code)
                            elif admin and actor == 'admin' and '{identifier}' in route.path:
                                self.assertEqual(404, code)
                            elif admin:
                                self.assertEqual(200 if actor == 'admin' or path == '/api/v1/ready' else 403, code)
                            elif path == '/api/v1/feedback' and method == 'POST':
                                self.assertEqual(400, code)
                            elif path == '/api/v1/notifications/read-all':
                                self.assertEqual(200, code)
                            elif '{' in route.path or path.endswith('/import-zip') or (path.endswith('/conversations') and method == 'POST'):
                                self.assertEqual(404, code)
                            elif method == 'POST' and path in ('/api/v1/runs', '/api/v1/projects'):
                                self.assertEqual(403, code)
                            elif method == 'POST' and path.startswith('/api/v1/me/memory'):
                                self.assertIn(code, (400, 409))
                            elif method == 'GET' and path in ('/api/v1/ready', '/api/v1/conversations', '/api/v1/me/memory',
                                                            '/api/v1/integrations/engine', '/api/v1/integrations/deployments',
                                                            '/api/v1/feedback', '/api/v1/notifications'):
                                self.assertEqual(200, code)
                                self.assertNotIn(identifier, response.text)
                            else:
                                self.fail('Classify the newly registered route')
                            self.assertNotIn('upstream-private-details', response.text)

    def test_missing_active_run_does_not_consume_a_slot(self):
        self.client.headers['Authorization'] = 'Bearer bob'
        self.seed('a'*32)
        response = self.client.post('/api/v1/conversations', json={'text': 'What is Amazon S3?'})
        self.assertLess(response.status_code, 300, response.text)

    def test_limits_and_headers(self):
        client = self.client
        client.headers['Authorization'] = 'Bearer bob'
        response = client.get('/healthz')
        self.assertIn('max-age=', response.headers['Strict-Transport-Security'])
        self.assertIn("script-src 'self' ", response.headers['Content-Security-Policy'])
        for client in (self.client, self.admin):
            self.assertEqual(413, client.get('/healthz', headers={'Content-Length': '11000000'}).status_code)
        self.seed('a'*32)
        self.seed('c'*32)
        with patch.object(self.app.state.engine, 'get_run', return_value={'status': 'VALIDATING'}):
            response = self.client.post('/api/v1/conversations', json={'text': 'Create S3'})
            self.assertEqual('RUN_LIMIT', response.json()['error']['code'])
        for _ in range(30):
            response = self.client.post('/api/v1/runs', json={})
        self.assertEqual(429, response.status_code)

    def test_untrusted_input(self):
        client = self.client
        client.headers['Authorization'] = 'Bearer bob'
        for value in ['x'*8001, '🔒\u202e\u200d'*5000, 'password=SensitiveExample123!',
                      'postgresql://name:example@localhost/db', 'Bearer sensitiveTestToken']:
            response = client.post('/api/v1/conversations', json={'text': value})
            self.assertEqual(400, response.status_code)
            self.assertNotIn(value, response.text)
        identifier = self.seed('a'*32)
        response = client.get('/api/v1/conversations/' + identifier + '/versions/..%2Fsecret')
        self.assertEqual(404, response.status_code)
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as output:
            output.writestr('../escape.tf', 'locals {}')
        with patch.dict(os.environ, {'IAC_AUTH_PROVIDER': 'disabled'}):
            app = create_web_app(self.repository.path.parent / 'local.sqlite', None)
            with TestClient(app, base_url='http://localhost') as local:
                response = local.post('/api/v1/projects/import-zip?name=test', content=archive.getvalue(),
                                      headers={'Content-Type': 'application/zip'})
                self.assertIn(response.status_code, (400, 422))

    def test_delete_removes_only_owned_history_runs_and_costs(self):
        import sqlite3
        client = self.client
        paths = {}
        for user in ('alice', 'bob'):
            client.headers['Authorization'] = 'Bearer ' + user
            result = client.post('/api/v1/conversations', json={'text': 'Create a private S3 bucket in Tokyo.'}).json()
            path = '/api/v1/conversations/' + result['conversation_id']
            if result.get('card'):
                self.assertEqual(200, client.post(path + '/messages', json=confirmation(result)).status_code)
            for _ in range(1500):
                result = client.get(path).json()
                if result['run']['status'] == 'SUCCEEDED':
                    break
                time.sleep(.05)
            self.assertEqual(1, len(client.get(path + '/versions').json()['versions']))
            run = result['run']['run_id']
            with sqlite3.connect(self.repository.path) as db:
                db.execute('INSERT INTO monthly_cost_estimates(run_id,source_sha256,request_key,request_hash,result) '
                           'VALUES(?,?,?,?,?)', (run, 'source', 'key', 'hash', '{}'))
            paths[user] = (path, run, self.app.state.code_versions.store.directory / result['conversation_id'])
        self.assertEqual(404, client.delete(paths['alice'][0]).status_code)
        self.assertEqual(200, client.delete(paths['bob'][0]).status_code)
        with sqlite3.connect(self.repository.path) as db:
            for table, key in [('monthly_cost_estimates', 'run_id'), ('runs', 'id')]:
                self.assertEqual([(paths['alice'][1],)], db.execute(f'SELECT {key} FROM {table}').fetchall())
        self.assertFalse(paths['bob'][2].exists())
        self.assertTrue(paths['alice'][2].exists())

    def test_template_and_url_text_cannot_control_terraform(self):
        client = self.client
        client.headers['Authorization'] = 'Bearer bob'
        for payload in ['${file("example")} %{ if true }', '---\n!Sub {{example}}', 'http://169.254.169.254/',
                        'http://localhost/', 'x\u202e\u200d🪣']:
            with self.subTest(payload=payload):
                result = client.post('/api/v1/conversations', json={
                    'text': 'Create a private S3 bucket named ' + payload + ' in Tokyo.'}).json()
                path = '/api/v1/conversations/' + result['conversation_id']
                if result.get('card'):
                    self.assertEqual(200, client.post(path + '/messages', json=confirmation(result)).status_code)
                for _ in range(1500):
                    result = client.get(path).json()
                    run = result['run']
                    if not run or run['status'] in ('WAITING_FOR_INPUT', 'FAILED', 'SUCCEEDED'):
                        break
                    time.sleep(.05)
                if run and run['status'] == 'SUCCEEDED':
                    for name in ('main.tf', 'template.yaml'):
                        artifact = client.get(run['artifacts'][name])
                        self.assertEqual(200, artifact.status_code)
                        self.assertNotIn(payload, artifact.text)
                else:
                    self.assertTrue(result['messages'])
                    self.assertFalse((run or {}).get('artifacts'))

    def test_missing_history_does_not_restart(self):
        client = self.client
        client.headers['Authorization'] = 'Bearer bob'
        result = client.post('/api/v1/conversations', json={'text': 'Create a private S3 bucket in Tokyo.'}).json()
        path = '/api/v1/conversations/' + result['conversation_id']
        if result.get('card'):
            self.assertEqual(200, client.post(path + '/messages', json=confirmation(result)).status_code)
        for _ in range(1500):
            if client.get(path).json()['run']['status'] == 'SUCCEEDED':
                break
            time.sleep(.05)
        self.assertEqual(1, len(client.get(path + '/versions').json()['versions']))
        root = self.app.state.code_versions.store.directory
        shutil.rmtree(root)
        with self.assertLogs('iac_studio.versions.service', level='ERROR'):
            self.assertEqual('HISTORY_MISSING', client.get(path).json()['code_version_error']['code'])
            self.assertEqual(503, client.get(path + '/versions').status_code)
        self.assertFalse(root.exists())

    def test_hostile_answers(self):
        client = self.client
        client.headers['Authorization'] = 'Bearer bob'
        for value in ['Tokyo ${file("x")} %{ if true }', 'Tokyo\n--- !Sub {{name}}', 'http://169.254.169.254/']:
            # The old answer endpoint still serves runs started before the upgrade.
            accepted = self.app.state.engine.create_run({'text': 'Create a private S3 bucket.'})
            self.seed(accepted['run_id'])
            path = '/api/v1/runs/' + accepted['run_id']
            def wait():
                for _ in range(1500):
                    run = client.get(path).json()
                    if run['status'] in ('WAITING_FOR_INPUT', 'FAILED', 'SUCCEEDED'):
                        return run
                    time.sleep(.05)
                self.fail('Run did not finish')
            run = wait()
            self.assertEqual('WAITING_FOR_INPUT', run['status'])
            body = {'expected_run_version': run['run_version'], 'question_set_id': run['question_set']['id'],
                    'answers': [{'question_id': 'region', 'value': value}]}
            self.assertEqual(202, client.post(path + '/answers', json=body).status_code)
            run = wait()
            if run['status'] == 'SUCCEEDED':
                for name in ('main.tf', 'template.yaml'):
                    source = client.get(run['artifacts'][name])
                    self.assertEqual(200, source.status_code)
                    for marker in ('file("x")', '!Sub {{name}}', '169.254.169.254'):
                        self.assertNotIn(marker, source.text)
            else:
                self.assertFalse(run.get('artifacts'))

    def test_private_errors(self):
        self.client.headers['Authorization'] = 'Bearer bob'
        secret = 'postgresql://user:password@localhost/private'
        with patch.object(self.repository, 'list_owned', side_effect=RuntimeError(secret)), self.assertLogs() as logs:
            response = self.client.get('/api/v1/conversations')
        self.assertEqual(500, response.status_code)
        self.assertNotIn(secret, response.text + str(logs.output))
        response = self.client.post('/api/v1/conversations', content=b'{"text":"\\ud800"}',
                                    headers={'Content-Type': 'application/json'})
        self.assertEqual(400, response.status_code)

    def test_address_limit_across_users(self):
        with patch.dict(os.environ, {'IAC_AUTH_PROVIDER': 'disabled'}):
            app = create_web_app(self.repository.path.parent / 'local.sqlite', None)
            with TestClient(app, base_url='http://localhost') as client:
                for _ in range(120):
                    self.assertEqual(400, client.post('/api/v1/conversations', json={}).status_code)
                self.assertEqual(429, client.post('/api/v1/runs', json={}).status_code)
