"""Verify Cognito access tokens for a single pool, app client and resource scope."""
import os
import re
from urllib.request import ProxyHandler, build_opener
from uuid import UUID

from .context import Actor
from .jwks import CachedJwksVerifier
from .supabase import NoRedirect
from ..contracts import RequestError


class CognitoAuth(CachedJwksVerifier):
    JWKS_PATH = "/.well-known/jwks.json"
    SCOPE = "magi/api"

    def __init__(self, pool_id, client_id, prefix):
        if not re.fullmatch(r"[a-z]{2}-[a-z]+-\d+_[a-zA-Z0-9]+", pool_id):
            raise ValueError("Invalid IAC_COGNITO_POOL_ID")
        if not re.fullmatch(r"[a-zA-Z0-9]{1,128}", client_id):
            raise ValueError("Invalid IAC_COGNITO_CLIENT_ID")
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", prefix):
            raise ValueError("Invalid IAC_COGNITO_DOMAIN_PREFIX")
        region = pool_id.split("_")[0]
        proxy = os.getenv("IAC_COGNITO_HTTPS_PROXY")
        if proxy and not re.fullmatch(r"http://[a-zA-Z0-9.-]+:3128", proxy):
            raise ValueError("Expected a private CONNECT proxy on port 3128")
        opener = build_opener(NoRedirect(), ProxyHandler({"https": proxy} if proxy else {}))
        super().__init__(f"https://cognito-idp.{region}.amazonaws.com/{pool_id}", opener)
        self.client_id = client_id
        self.domain = f"https://{prefix}.auth.{region}.amazoncognito.com"

    def configuration(self):
        return {"provider": "cognito", "issuer": self.origin, "domain": self.domain,
                "client_id": self.client_id, "scope": self.SCOPE,
                "google": os.getenv("IAC_COGNITO_GOOGLE") == "1"}

    def authenticate(self, token):
        try:
            if not token or len(token) > 16384:
                raise ValueError
            header = self.jwt.get_unverified_header(token)
            kid = header.get("kid")
            if (header.get("alg") != "RS256" or not isinstance(kid, str) or not 1 <= len(kid) <= 128
                    or "crit" in header or "b64" in header):
                raise ValueError
            # Cognito access tokens bind to the app via client_id. We do not request resource-bound tokens.
            claims = self.jwt.decode(token, self._key(kid, "RS256"), algorithms=["RS256"], issuer=self.origin,
                                     options={"require": ["iss", "sub", "exp", "iat", "token_use", "client_id", "scope"]})
            if (claims["token_use"] != "access" or claims["client_id"] != self.client_id
                    or not isinstance(claims["scope"], str) or self.SCOPE not in claims["scope"].split()):
                raise ValueError
            groups = claims.get("cognito:groups", [])
            if not isinstance(groups, list) or not all(isinstance(group, str) for group in groups):
                raise ValueError
            return Actor(str(UUID(claims["sub"])), "admin" if "admins" in groups else "user")
        except (self.jwt.PyJWTError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
            raise RequestError(401, "UNAUTHORIZED", "Sign in with a valid MAGI access token.") from None
