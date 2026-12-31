"""Local signed JWT tests. No identity service or credentials required."""
import io
import json
import os
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from iac_studio.contracts import RequestError
from iac_studio.identity import configured_auth

try:
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
except ImportError:
    jwt = None


@unittest.skipUnless(jwt, "Install the cognito extra")
class CognitoTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {"IAC_AUTH_PROVIDER": "cognito", "IAC_COGNITO_POOL_ID": "us-east-1_Test",
                                     "IAC_COGNITO_DOMAIN_PREFIX": "magi-test", "IAC_COGNITO_CLIENT_ID": "testclient"}):
            self.auth = configured_auth()
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.claims = {"iss": self.auth.origin, "sub": str(uuid4()), "client_id": "testclient",
                       "exp": int(time.time()) + 3600, "iat": int(time.time()), "scope": "openid magi/api",
                       "token_use": "access"}
        self.requests = []

        def open_keys(request, timeout):
            self.requests.append(request.full_url)
            jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
            stream = io.BytesIO(json.dumps({"keys": [dict(jwk, kid="local", alg="RS256")]}).encode())
            stream.status = 200
            return stream

        self.auth.opener.open = open_keys

    def token(self, **claims):
        return jwt.encode(self.claims | claims, self.key, algorithm="RS256", headers={"kid": "local"})

    def test_cached_discovery_roles_and_public_settings(self):
        actor = self.auth.authenticate(self.token(role="admin"))
        self.assertEqual((self.claims["sub"], "user"), (actor.id, actor.role))
        self.assertEqual("admin", self.auth.authenticate(self.token(**{"cognito:groups": ["admins"]})).role)
        self.assertEqual(["https://cognito-idp.us-east-1.amazonaws.com/us-east-1_Test/.well-known/jwks.json"], self.requests)
        self.assertEqual({"provider", "issuer", "client_id", "domain", "scope", "google"}, set(self.auth.configuration()))

    def test_rejects_invalid_claims_and_other_pool(self):
        for values in [dict(token_use="id"), dict(client_id="other"), dict(iss="https://other.example"),
                       dict(scope="magi/api-other"), dict(scope=["magi/api"]), dict(exp=1), dict(sub="bad"),
                       {"cognito:groups": "admins"}, dict(aud="another-service")]:
            with self.subTest(values=values), self.assertRaises(RequestError) as raised:
                self.auth.authenticate(self.token(**values))
            self.assertEqual(401, raised.exception.status)

    def test_wrong_signer_and_discovery_failure_are_not_authenticated(self):
        token = self.token()
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        with self.assertRaises(RequestError) as denied:
            self.auth.authenticate(token)
        self.assertEqual(401, denied.exception.status)
        self.auth.clear()
        with patch.object(self.auth.opener, "open", side_effect=TimeoutError), self.assertRaises(RequestError) as offline:
            self.auth.authenticate(token)
        self.assertEqual(503, offline.exception.status)

    def test_requires_pinned_pool_and_domain(self):
        with patch.dict(os.environ, {"IAC_AUTH_PROVIDER": "cognito", "IAC_COGNITO_POOL_ID": "bad/url"}):
            with self.assertRaises(ValueError):
                configured_auth()


class StagingTests(unittest.TestCase):
    def test_incomplete_settings_never_start_anonymous_or_fall_back_to_fixture(self):
        from pathlib import Path
        from iac_studio.web import create_web_app

        settings = {"IAC_ENVIRONMENT": "staging", "IAC_AUTH_PROVIDER": "cognito",
                    "IAC_MANAGED_POSTGRES": "1", "IAC_CONVERSATION_DATABASE_URL": "test",
                    "IAC_LLM_PROVIDER": "sagemaker", "IAC_ENGINE_MODE": "http", "IAC_ENGINE_TOKEN": "test"}
        for key in settings.keys() - {"IAC_ENVIRONMENT"}:
            with self.subTest(key=key), patch.dict(os.environ, settings, clear=True), self.assertRaises(ValueError):
                del os.environ[key]
                create_web_app(Path("unused.sqlite"), None)

    def test_cloudwatch_metrics_exclude_request_and_identity(self):
        from contextlib import redirect_stdout
        from iac_studio.http import create_api
        from test_engine_integration import call, serve

        with patch.dict(os.environ, {"IAC_CLOUDWATCH_EMF": "1"}, clear=True), redirect_stdout(io.StringIO()) as log:
            with serve(create_api(lifespan=None, token="private-key")) as base:
                self.assertEqual(401, call(base, "/api/v1/secret-path", token="sensitive-token")[0])
        self.assertNotIn("secret-path", log.getvalue())
        self.assertNotIn("sensitive-token", log.getvalue())
        metric = json.loads(log.getvalue())
        self.assertEqual((1, 0), (metric["Requests"], metric["ServerErrors"]))
