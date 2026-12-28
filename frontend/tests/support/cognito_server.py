"""Loopback-only browser test. Replace Cognito discovery with an ephemeral signing key."""
import io
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from iac_studio.web import create_web_app

directory = Path(sys.argv[1])
os.environ.update(IAC_AUTH_PROVIDER="cognito", IAC_COGNITO_POOL_ID="us-east-1_Test",
                  IAC_COGNITO_CLIENT_ID="testclient", IAC_COGNITO_DOMAIN_PREFIX="magi-test")
app = create_web_app(directory / "app.sqlite", Path("../frontend/dist").resolve())
auth = app.state.auth
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))


def discovery(request, timeout):
    assert request.full_url == auth.origin + "/.well-known/jwks.json"
    stream = io.BytesIO(json.dumps({"keys": [dict(jwk, kid="local", alg="RS256")]}).encode())
    stream.status = 200
    return stream


auth.opener.open = discovery


def tokens():
    claims = dict(sub=str(uuid4()), iss=auth.origin, exp=int(time.time()) + 900, iat=int(time.time()))
    def sign(**specific):
        return jwt.encode(claims | specific, key, algorithm="RS256", headers={"kid": "local"})
    return dict(access_token=sign(client_id=auth.client_id, token_use="access", scope="openid email magi/api"),
                id_token=sign(aud=auth.client_id, token_use="id", email="member@example.test"),
                expires_in=900, token_type="Bearer", refresh_token="test-refresh")


(directory / "test-sessions.json").write_text(json.dumps([tokens(), tokens()]))
uvicorn.run(app, host="127.0.0.1", port=0, access_log=False)
