"""Bounded, cached public-key verification; never accepts an arbitrary issuer URL."""

import json
from http.client import HTTPException
import threading
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.request import Request
import uuid

from .context import Actor
from ..contracts import RequestError


class CachedJwksVerifier:
    JWKS_PATH = "/auth/v1/.well-known/jwks.json"
    TTL = 300
    REFRESH_COOLDOWN = 5

    def __init__(self, origin, opener, *, clock=monotonic):
        try:
            import jwt
            from cryptography.hazmat.primitives import hashes  # noqa: F401 - fail at startup without crypto
        except ImportError:
            raise ValueError(
                'JWKS verification requires the backend cognito or supabase extra.'
            ) from None
        self.jwt, self.origin, self.opener, self.clock = jwt, origin, opener, clock
        self.lock = threading.RLock()
        self.keys = {}
        self.expires_at = self.next_refresh = 0

    def clear(self):
        """Trusted operator hook; restarting the backend also clears discovery state."""
        with self.lock:
            self.keys = {}
            self.expires_at = self.next_refresh = 0

    def _key(self, kid, algorithm):
        with self.lock:
            now = self.clock()
            if now < self.expires_at and (kid, algorithm) in self.keys:
                return self.keys[kid, algorithm]
            if now < self.next_refresh:
                status = 401 if now < self.expires_at else 503
                raise RequestError(
                    status,
                    "UNAUTHORIZED" if status == 401 else "AUTH_UNAVAILABLE",
                    "Authentication could not be verified.",
                )
            self.next_refresh = now + self.REFRESH_COOLDOWN
            try:
                # The configured project is the only key-discovery origin. Header jku/x5u are ignored.
                with self.opener.open(
                    Request(
                        self.origin + self.JWKS_PATH,
                        headers={"Accept": "application/json"},
                    ),
                    timeout=5,
                ) as response:
                    if response.status != 200:
                        raise ValueError
                    body = response.read(65537)
                    if len(body) > 65536:
                        raise ValueError
                    values = json.loads(body)["keys"]
                if not isinstance(values, list) or len(values) > 32:
                    raise ValueError
                keys = {}
                for value in values:
                    if (
                        value.get("alg") not in {"RS256", "ES256"}
                        or value.get("use", "sig") != "sig"
                        or value.get("kty") not in {"RSA", "EC"}
                    ):
                        continue
                    identifier = value["kid"]
                    if (
                        not isinstance(identifier, str)
                        or not 1 <= len(identifier) <= 128
                        or "d" in value
                    ):
                        raise ValueError
                    pair = (identifier, value["alg"])
                    if pair in keys:
                        raise ValueError
                    keys[pair] = self.jwt.PyJWK.from_dict(
                        value, algorithm=value["alg"]
                    ).key
                self.keys = keys
                self.expires_at = self.clock() + self.TTL
            except HTTPError as error:
                error.close()
                raise RequestError(
                    503,
                    "AUTH_UNAVAILABLE",
                    "Authentication is temporarily unavailable.",
                ) from None
            except (
                HTTPException,
                URLError,
                TimeoutError,
                OSError,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
                self.jwt.PyJWTError,
            ):
                raise RequestError(
                    503,
                    "AUTH_UNAVAILABLE",
                    "Authentication is temporarily unavailable.",
                ) from None
            finally:
                self.next_refresh = self.clock() + self.REFRESH_COOLDOWN
            if (kid, algorithm) not in self.keys:
                raise RequestError(
                    401, "UNAUTHORIZED", "Your session is no longer valid."
                )
            return self.keys[kid, algorithm]

    def verify(self, token):
        try:
            header = self.jwt.get_unverified_header(token)
            algorithm, kid = header.get("alg"), header.get("kid")
            if "crit" in header or "b64" in header:
                raise ValueError
            if (
                algorithm not in {"RS256", "ES256"}
                or not isinstance(kid, str)
                or not 1 <= len(kid) <= 128
            ):
                raise ValueError
            # No key URL or algorithm is accepted from the token without an explicit allowlist.
            key = self._key(kid, algorithm)
            claims = self.jwt.decode(
                token,
                key,
                algorithms=["RS256", "ES256"],
                issuer=self.origin + "/auth/v1",
                audience="authenticated",
                options={"require": ["iss", "aud", "exp", "iat", "sub", "role"]},
            )
            if claims["role"] != "authenticated":
                raise ValueError
            identifier = str(uuid.UUID(claims["sub"]))
            metadata = claims.get("app_metadata") or {}
            role = "admin" if metadata.get("role") == "admin" else "user"
            return Actor(identifier, role)
        except (self.jwt.PyJWTError, ValueError, TypeError, KeyError, AttributeError):
            raise RequestError(
                401, "UNAUTHORIZED", "Your session is no longer valid."
            ) from None
