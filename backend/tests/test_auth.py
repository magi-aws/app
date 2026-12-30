"""Supabase protocol tests use a local fake identity server, never real accounts."""
from contextlib import contextmanager
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
from threading import Thread
import time
import unittest
from test_engine_integration import confirmation
from unittest.mock import Mock, patch

from iac_studio.identity import SupabaseAuth, configured_auth
from iac_studio.contracts import RequestError
from iac_studio.web import create_web_app
from test_engine_integration import call, serve

ALICE = '11111111-1111-4111-8111-111111111111'
BOB = '22222222-2222-4222-8222-222222222222'
ADMIN = '33333333-3333-4333-8333-333333333333'


@contextmanager
def identity_server():
    requests = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_GET(self):
            requests.append((self.path, self.headers.get('Authorization'), self.headers.get('apikey')))
            token = self.headers.get('Authorization', '').removeprefix('Bearer ')
            values = {
                'alice': {'id': ALICE, 'app_metadata': {}, 'user_metadata': {'role': 'admin'}},
                'bob': {'id': BOB},
                'admin': {'id': ADMIN, 'app_metadata': {'role': 'admin'}},
                'malformed': {'id': '../unsafe'},
                'oversized': {'id': ALICE, 'padding': 'x' * 70000},
            }
            if token == 'redirect':
                self.send_response(302); self.send_header('Location', '/leaked'); self.end_headers(); return
            status = 200 if token in values else 500 if token == 'unavailable' else 401
            body = json.dumps(values.get(token, {'secret': 'upstream-private-details'})).encode()
            self.send_response(status); self.send_header('Content-Type', 'application/json'); self.end_headers()
            self.wfile.write(body)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True); thread.start()
    try: yield f'http://127.0.0.1:{server.server_port}', requests
    finally: server.shutdown(); server.server_close(); thread.join()


class SupabaseAdapterTests(unittest.TestCase):
    def test_optional_configuration_and_public_key_validation(self):
        with patch.dict(os.environ, {}, clear=True): self.assertIsNone(configured_auth())
        for url, key in [('https://supabase.example', 'sb_secret_never-expose'),
                         ('http://external.example', 'sb_publishable_test'),
                         ('https://user:password@supabase.example', 'sb_publishable_test')]:
            with self.assertRaises(ValueError): SupabaseAuth(url, key)

    def test_identity_is_verified_remotely_and_only_app_metadata_grants_admin(self):
        with identity_server() as (url, requests):
            auth = SupabaseAuth(url, 'sb_publishable_test')
            self.assertEqual('user', auth.authenticate('alice').role)
            self.assertEqual(ALICE, auth.authenticate('alice').id)
            self.assertEqual('admin', auth.authenticate('admin').role)
            self.assertTrue(all(path == '/auth/v1/user' and key == 'sb_publishable_test' for path, _, key in requests))
            for token, status in [('', 401), ('expired', 401), ('unavailable', 503), ('malformed', 503), ('oversized', 503), ('redirect', 503)]:
                with self.assertRaises(RequestError) as failure: auth.authenticate(token)
                self.assertEqual(status, failure.exception.status)
                self.assertNotIn('upstream-private-details', str(failure.exception))
            self.assertFalse(any(path == '/leaked' for path, *_ in requests))
            with patch.object(auth.opener, 'open', side_effect=HTTPException('private transport details')):
                with self.assertRaises(RequestError) as failure: auth.authenticate('alice')
                self.assertEqual(503, failure.exception.status)
                self.assertNotIn('private transport details', str(failure.exception))


class SupabaseHTTPTests(unittest.TestCase):
    def test_account_ownership_replay_roles_versions_and_engine_downloads(self):
        with identity_server() as (url, _), tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_AUTH_PROVIDER': 'supabase', 'IAC_SUPABASE_URL': url,
            'IAC_SUPABASE_PUBLISHABLE_KEY': 'sb_publishable_test',
            'IAC_ENGINE_MODE': 'embedded', 'IAC_LLM_PROVIDER': 'fixture',
            'IAC_VALIDATION': 'catalog', 'IAC_WORKFLOW': 'python', 'IAC_COST_PROVIDER': 'disabled',
        }, clear=True):
            app = create_web_app(Path(directory) / 'app.sqlite', None)
            with serve(app) as base, serve(app.state.admin) as admin:
                status, config = call(base, '/api/v1/auth/config', token='')
                self.assertEqual(200, status); self.assertEqual('supabase', config['provider'])
                self.assertEqual(401, call(base, '/api/v1/ready', token='')[0])
                self.assertEqual('user', call(base, '/api/v1/ready', token='alice')[1]['role'])
                self.assertEqual('user', call(admin, '/api/v1/ready', token='alice')[1]['role'])
                self.assertEqual(403, call(admin, '/api/v1/status', token='alice')[0])
                self.assertEqual(200, call(admin, '/api/v1/status', token='admin')[0])
                self.assertEqual(404, call(base, '/api/v1/status', token='admin')[0])
                body = {'text': 'Create a private S3 bucket with versioning in Tokyo.'}
                _, alice = call(base, '/api/v1/conversations', body, token='alice', key='shared-create-key')
                _, bob = call(base, '/api/v1/conversations', body, token='bob', key='shared-create-key')
                self.assertNotEqual(alice['conversation_id'], bob['conversation_id'])
                path = '/api/v1/conversations/' + alice['conversation_id']
                call(base, path + '/messages', confirmation(alice), token='alice')
                for _ in range(1500):
                    _, alice = call(base, path, token='alice')
                    if alice['run'] and alice['run']['status'] == 'SUCCEEDED': break
                    time.sleep(.01)
                self.assertEqual('SUCCEEDED', alice['run']['status'])
                run_id = alice['run']['run_id']
                deployment_id = 'd' * 32
                plan_hash = 'a' * 64
                deployment = {'deployment_id': deployment_id, 'run_id': run_id, 'run_version': 1,
                              'status': 'AWAITING_APPROVAL', 'expected_account_id': '123456789012',
                              'plan_sha256': plan_hash, 'actions': []}
                app.state.engine.get_deployment = lambda _identifier: deployment
                approve = Mock(return_value={**deployment, 'status': 'APPLYING', 'run_version': 2})
                app.state.engine.approve_deployment = approve
                deployment_path = '/api/v1/deployments/' + deployment_id
                self.assertEqual(200, call(base, deployment_path, token='alice')[0])
                self.assertEqual(404, call(base, deployment_path, token='bob')[0])
                approval = {'expected_version': 1, 'plan_sha256': plan_hash, 'confirmation': 'APPLY'}
                self.assertEqual(404, call(base, deployment_path + '/apply', approval, token='bob')[0])
                approve.assert_not_called()
                self.assertEqual(202, call(base, deployment_path + '/apply', approval, token='alice')[0])
                approve.assert_called_once()
                for suffix in ['', '/versions']:
                    self.assertEqual(404, call(base, path + suffix, token='bob')[0])
                versions = call(base, path + '/versions', token='alice')[1]['versions']
                self.assertEqual(1, len(versions))
                commit = versions[0]['commit']
                self.assertEqual(404, call(base, path + '/versions/' + commit, token='bob')[0])
                self.assertEqual(404, call(base, path + '/versions/diff?target=' + commit, token='bob')[0])
                self.assertEqual(404, call(base, path + '/versions', {'expected_run_id': run_id}, token='bob')[0])
                self.assertEqual(404, call(base, '/api/v1/runs/' + run_id + '/edits', token='bob')[0])
                self.assertEqual(404, call(base, '/api/v1/runs/' + run_id + '/edits', {'action': 'schema'}, token='bob')[0])
                for suffix in ['', '/artifacts/main.tf', '/resources/aws_s3_bucket.app', '/source-index', '/cost']:
                    self.assertEqual(404, call(base, '/api/v1/runs/' + run_id + suffix, token='bob')[0])
                self.assertEqual(200, call(base, '/api/v1/runs/' + run_id + '/artifacts/main.tf', token='alice', raw=True)[0])
                self.assertEqual(404, call(base, '/api/v1/conversations', {**body, 'run_id': run_id}, token='bob')[0])
                self.assertEqual(403, call(base, '/api/v1/runs', {'text': 'Create S3'}, token='bob')[0])
                self.assertEqual(1, len(call(base, '/api/v1/conversations', token='bob')[1]['conversations']))
                # A cached idempotent response must not bypass the ownership check.
                message = {'text': 'What is S3?', 'context': [], 'expected_version': alice['version']}
                self.assertEqual(200, call(base, path + '/messages', message, token='alice', key='replay')[0])
                self.assertEqual(404, call(base, path + '/messages', message, token='bob', key='replay')[0])
                self.assertEqual(401, call(base, path, token='expired')[0])
                self.assertEqual(503, call(base, path, token='unavailable')[0])

class ScopedRepositoryTests(unittest.TestCase):
    def test_changed_payload_identifier_cannot_update_another_accounts_row(self):
        from contextlib import closing
        from iac_studio.identity import Actor, current_actor
        from iac_studio.assistant.repository import ConversationRepository
        with tempfile.TemporaryDirectory() as directory:
            repository = ConversationRepository(Path(directory) / 'app.sqlite')
            context = current_actor.set(Actor(ALICE, 'user'))
            try:
                alice, _ = repository.create({'text': 'Alice request'}, None)
            finally: current_actor.reset(context)
            context = current_actor.set(Actor(BOB, 'user'))
            try:
                bob, _ = repository.create({'text': 'Bob request'}, None)
            finally: current_actor.reset(context)
            context = current_actor.set(Actor(ALICE, 'user'))
            try:
                changed = {**alice, 'conversation_id': bob['conversation_id'], 'messages': [{'role': 'user', 'text': 'Unexpected overwrite'}]}
                with closing(repository.connect()) as db, db:
                    with self.assertRaises(RequestError) as failure: repository._save(db, changed)
                self.assertEqual(404, failure.exception.status)
            finally: current_actor.reset(context)
            self.assertEqual(bob, repository.get(bob['conversation_id']))

    def test_engine_access_includes_previous_owned_runs_and_excludes_foreign_projects(self):
        from iac_studio.identity import Actor, current_actor
        from iac_studio.assistant.repository import ConversationRepository
        with tempfile.TemporaryDirectory() as directory:
            repository = ConversationRepository(Path(directory) / 'app.sqlite')
            context = current_actor.set(Actor(ALICE, 'user'))
            try:
                repository.create({'text': 'Owned work'}, None, {'runs': ['a' * 32, 'b' * 32], 'project': {'project_id': 'c' * 32}})
                for kind, identifier in [('runs', 'a' * 32), ('runs', 'b' * 32), ('projects', 'c' * 32)]:
                    repository.authorize_engine(kind, identifier)
            finally: current_actor.reset(context)
            context = current_actor.set(Actor(BOB, 'user'))
            try:
                for kind, identifier in [('runs', 'a' * 32), ('projects', 'c' * 32)]:
                    with self.assertRaises(RequestError) as failure: repository.authorize_engine(kind, identifier)
                    self.assertEqual(404, failure.exception.status)
            finally: current_actor.reset(context)
