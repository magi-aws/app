"""Optional Supabase identity adapter. Passwords and sessions belong to Supabase."""

import base64
import json
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import uuid

from ..contracts import RequestError
from .context import Actor


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class SupabaseAuth:
    def __init__(self, url, key, *, verification="remote"):
        parsed = urlsplit(url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in {"", "/"}
            or parsed.scheme == "http"
            and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
        ):
            raise ValueError(
                "Use an HTTPS Supabase origin (HTTP is allowed only on loopback)."
            )
        public = key.startswith("sb_publishable_")
        if not public:
            try:
                payload = key.split(".")[1]
                public = (
                    json.loads(
                        base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
                    )["role"]
                    == "anon"
                )
            except (ValueError, KeyError, IndexError, TypeError):
                pass
        if not public:
            raise ValueError(
                "Supabase Auth requires a publishable or legacy anon key, never a secret/service-role key."
            )
        if verification not in {"remote", "jwks"}:
            raise ValueError("IAC_SUPABASE_VERIFICATION must be remote or jwks.")
        self.url, self.key = url.rstrip("/"), key
        self.opener = build_opener(NoRedirect())
        self.verifier = None
        if verification == "jwks":
            from .jwks import CachedJwksVerifier

            self.verifier = CachedJwksVerifier(self.url, self.opener)

    def configuration(self):
        return {"provider": "supabase", "url": self.url, "publishable_key": self.key}

    def authenticate(self, token):
        if not token or len(token) > 16384:
            raise RequestError(401, "UNAUTHORIZED", "Sign in to continue.")
        if self.verifier:
            try:
                header = self.verifier.jwt.get_unverified_header(token)
            except self.verifier.jwt.PyJWTError:
                raise RequestError(
                    401, "UNAUTHORIZED", "Your session is no longer valid."
                ) from None
            if header.get("alg") != "HS256":
                actor = self.verifier.verify(token)
                if actor.role != "admin":
                    return actor
                # Privileged identities are looked up live, including current server-managed role.
                fresh = self._remote(token)
                if fresh.id != actor.id:
                    raise RequestError(
                        503, "AUTH_UNAVAILABLE", "Authentication could not be verified."
                    )
                return fresh
        return self._remote(token)

    def _remote(self, token):
        request = Request(
            self.url + "/auth/v1/user",
            headers={
                "Authorization": "Bearer " + token,
                "apikey": self.key,
                "Accept": "application/json",
            },
        )
        try:
            with self.opener.open(request, timeout=5) as response:
                if response.status != 200:
                    raise ValueError
                body = response.read(65537)
                if len(body) > 65536:
                    raise ValueError
                user = json.loads(body)
                identifier = str(uuid.UUID(user["id"]))
                # Only server-controlled app_metadata can grant administrator privileges.
                metadata = user.get("app_metadata") or {}
                role = "admin" if metadata.get("role") == "admin" else "user"
                return Actor(identifier, role)
        except HTTPError as error:
            status = error.code
            error.close()
            if status in {401, 403}:
                raise RequestError(
                    401, "UNAUTHORIZED", "Your session is no longer valid."
                ) from None
            raise RequestError(
                503, "AUTH_UNAVAILABLE", "Authentication is temporarily unavailable."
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
        ):
            raise RequestError(
                503, "AUTH_UNAVAILABLE", "Authentication is temporarily unavailable."
            ) from None
