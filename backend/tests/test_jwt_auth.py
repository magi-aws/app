"""Real RSA/ECDSA signatures against local JWKS; no production Supabase account."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch

from iac_studio.identity import SupabaseAuth
from iac_studio.contracts import RequestError
from iac_studio.web import create_web_app
from test_auth import ALICE, BOB
from test_engine_integration import call, serve

HAS_JWT = importlib.util.find_spec('jwt') is not None and importlib.util.find_spec('cryptography') is not None
if HAS_JWT:
    import jwt
    from cryptography.hazmat.primitives.asymmetric import ec, rsa


@contextmanager
def key_server():
    state = {'keys': [], 'status': 200, 'requests': [], 'users': {}}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_GET(self):
            state['requests'].append((self.path, self.headers.get('Authorization'), self.headers.get('apikey')))
            if self.path.endswith('/.well-known/jwks.json'):
                body = state.get('body', json.dumps({'keys': state['keys']}).encode())
                self.send_response(state['status'])
                if state['status'] == 302: self.send_header('Location', '/untrusted-key-source')
            else:
                user = state['users'].get(self.headers.get('Authorization', '').removeprefix('Bearer '))
                self.send_response(200 if user else 401)
                body = json.dumps(user or {}).encode()
            self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(body)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=lambda: server.serve_forever(poll_interval=.02), daemon=True); thread.start()
    try: yield f'http://127.0.0.1:{server.server_port}', state
    finally: server.shutdown(); server.server_close(); thread.join()


@unittest.skipUnless(HAS_JWT, 'Install backend[supabase] to test asymmetric verification.')
class JwksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rsa = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.ec = ec.generate_private_key(ec.SECP256R1())

    def key(self, private, kid, algorithm):
        return {**json.loads(jwt.algorithms.get_default_algorithms()[algorithm].to_jwk(private.public_key())),
                'kid': kid, 'alg': algorithm, 'use': 'sig'}

    def token(self, url, *, private=None, algorithm='RS256', kid='rsa-one', changes=None, omit=(), headers=None):
        claims = {'iss': url + '/auth/v1', 'aud': 'authenticated', 'sub': ALICE, 'role': 'authenticated',
                  'iat': int(time.time()) - 1, 'exp': int(time.time()) + 600, 'app_metadata': {}}
        claims.update(changes or {})
        for name in omit: claims.pop(name, None)
        return jwt.encode(claims, private or self.rsa, algorithm=algorithm, headers={'kid': kid, **(headers or {})})

    def failure(self, auth, token, status=401):
        with self.assertRaises(RequestError) as failure: auth.authenticate(token)
        self.assertEqual(status, failure.exception.status)
        self.assertNotIn('private-server', str(failure.exception))

    def test_real_rsa_and_ec_signatures_use_one_bounded_discovery_for_concurrent_polls(self):
        with key_server() as (url, state):
            state['keys'] = [self.key(self.rsa, 'rsa-one', 'RS256'), self.key(self.ec, 'ec-one', 'ES256')]
            auth = SupabaseAuth(url, 'sb_publishable_test', verification='jwks')
            token = self.token(url, changes={'user_metadata': {'role': 'admin'}})
            with ThreadPoolExecutor(max_workers=8) as pool:
                actors = list(pool.map(lambda _: auth.authenticate(token), range(16)))
            self.assertTrue(all(actor.id == ALICE and actor.role == 'user' for actor in actors))
            self.assertEqual('user', auth.authenticate(self.token(url, private=self.ec, algorithm='ES256', kid='ec-one')).role)
            self.assertEqual([('/auth/v1/.well-known/jwks.json', None, None)], state['requests'])

    def test_wrong_claims_missing_claims_and_bad_signatures_fail_without_remote_user_fallback(self):
        with key_server() as (url, state):
            state['keys'] = [self.key(self.rsa, 'rsa-one', 'RS256')]
            auth = SupabaseAuth(url, 'sb_publishable_test', verification='jwks')
            auth.authenticate(self.token(url))
            for changes in [{'iss': 'https://other-project/auth/v1'}, {'aud': 'service_role'}, {'exp': int(time.time()) - 1},
                            {'iat': int(time.time()) + 120}, {'nbf': int(time.time()) + 120}, {'sub': 'not-a-user'},
                            {'role': 'service_role'}, {'app_metadata': ['admin']}]:
                self.failure(auth, self.token(url, changes=changes))
            for field in ['iss', 'aud', 'exp', 'iat', 'sub', 'role']:
                self.failure(auth, self.token(url, omit=[field]))
            self.failure(auth, self.token(url, private=self.ec, algorithm='ES256', kid='rsa-one'))
            other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            self.failure(auth, self.token(url, private=other))
            self.failure(auth, self.token(url, headers={'crit': ['unrecognized']}))
            self.failure(auth, 'not-a-jwt')
            self.failure(auth, jwt.encode({'sub': ALICE}, '', algorithm='none'))
            self.assertEqual(1, len(state['requests']))

    def test_rotation_cache_expiry_cooldown_and_outage_fail_closed(self):
        with key_server() as (url, state):
            state['keys'] = [self.key(self.rsa, 'rsa-one', 'RS256')]
            auth = SupabaseAuth(url, 'sb_publishable_test', verification='jwks')
            clock = [100.0]; auth.verifier.clock = lambda: clock[0]
            auth.authenticate(self.token(url))
            new_token = self.token(url, private=self.ec, algorithm='ES256', kid='ec-two')
            for _ in range(5): self.failure(auth, new_token)
            self.assertEqual(1, len(state['requests']))
            state['keys'].append(self.key(self.ec, 'ec-two', 'ES256')); clock[0] += 6
            self.assertEqual(ALICE, auth.authenticate(new_token).id)
            self.assertEqual(2, len(state['requests']))
            state['keys'] = [self.key(self.ec, 'ec-two', 'ES256')]; clock[0] += 301
            self.failure(auth, self.token(url))
            self.assertEqual(ALICE, auth.authenticate(new_token).id)
            state['status'] = 503; clock[0] += 301
            self.failure(auth, new_token, 503)
            count = len(state['requests']); self.failure(auth, new_token, 503)
            self.assertEqual(count, len(state['requests']))
            state['status'] = 200; auth.verifier.clear()
            self.assertEqual(ALICE, auth.authenticate(new_token).id)

    def test_privileged_roles_are_looked_up_live_and_legacy_hmac_uses_supabase(self):
        with key_server() as (url, state):
            state['keys'] = [self.key(self.rsa, 'rsa-one', 'RS256')]
            auth = SupabaseAuth(url, 'sb_publishable_test', verification='jwks')
            admin = self.token(url, changes={'app_metadata': {'role': 'admin'}})
            state['users'][admin] = {'id': ALICE, 'app_metadata': {'role': 'user'}}
            self.assertEqual('user', auth.authenticate(admin).role)
            state['users'][admin]['app_metadata']['role'] = 'admin'
            self.assertEqual('admin', auth.authenticate(admin).role)
            state['users'][admin]['id'] = BOB
            self.failure(auth, admin, 503)
            del state['users'][admin]; self.failure(auth, admin)
            legacy = jwt.encode({'sub': ALICE}, 'a-long-test-secret-used-only-in-the-fake-provider', algorithm='HS256')
            state['users'][legacy] = {'id': ALICE}
            self.assertEqual('user', auth.authenticate(legacy).role)
            self.assertEqual('/auth/v1/user', state['requests'][-1][0])
            self.assertEqual('Bearer ' + legacy, state['requests'][-1][1])

    def test_bad_discovery_never_follows_redirects_or_uses_token_supplied_key_urls(self):
        with key_server() as (url, state):
            auth = SupabaseAuth(url, 'sb_publishable_test', verification='jwks')
            token = self.token(url, headers={'jku': 'https://attacker.invalid/keys', 'x5u': 'https://attacker.invalid/cert'})
            for body in [b'{', b'x' * 65537, json.dumps({'keys': [None]}).encode()]:
                auth.verifier.clear(); state['body'] = body; self.failure(auth, token, 503)
            del state['body']; state['status'] = 302; auth.verifier.clear(); self.failure(auth, token, 503)
            self.assertTrue(all(path == '/auth/v1/.well-known/jwks.json' for path, *_ in state['requests']))
            state['status'] = 200; state['keys'] = [self.key(self.rsa, 'rsa-one', 'RS256')]; auth.verifier.clear()
            self.assertEqual(ALICE, auth.authenticate(token).id)

    def test_application_readiness_and_owned_history_use_verified_claims(self):
        with key_server() as (url, state), tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'IAC_AUTH_PROVIDER': 'supabase', 'IAC_SUPABASE_VERIFICATION': 'jwks',
            'IAC_SUPABASE_URL': url, 'IAC_SUPABASE_PUBLISHABLE_KEY': 'sb_publishable_test',
            'IAC_ENGINE_MODE': 'disabled', 'IAC_LLM_PROVIDER': 'fixture',
        }, clear=True):
            state['keys'] = [self.key(self.rsa, 'rsa-one', 'RS256')]
            token = self.token(url)
            app = create_web_app(Path(directory) / 'app.sqlite', None)
            with serve(app) as base, serve(app.state.admin) as admin:
                self.assertEqual('user', call(base, '/api/v1/ready', token=token)[1]['role'])
                status, value = call(base, '/api/v1/conversations', {'text': 'What is S3?'}, token=token)
                self.assertEqual(200, status)
                self.assertEqual(value['conversation_id'], call(base, '/api/v1/conversations', token=token)[1]['conversations'][0]['id'])
                self.assertEqual(403, call(admin, '/api/v1/status', token=token)[0])
                self.assertEqual(1, len(state['requests']))
