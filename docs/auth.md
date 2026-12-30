# Sign-in

MAGI supports Amazon Cognito (used by the public site) and Supabase. Sign-in is off by default.

## Amazon Cognito

1. Create a stack from `infra/aws/identity-public.yml`. Its outputs are not secrets.
2. Start the backend with:

```dotenv
IAC_AUTH_PROVIDER=cognito
IAC_COGNITO_POOL_ID=<PoolId>
IAC_COGNITO_CLIENT_ID=<ClientId>
IAC_COGNITO_DOMAIN_PREFIX=<DomainPrefix>
IAC_COGNITO_GOOGLE=1   # only when the stack was given a Google client
```

Cognito hosts the sign-up, sign-in and password pages; MAGI never sees a password. The backend checks
each access token against the pool's public keys, so it needs no AWS credentials. Each person can only
open their own conversations. Members of the `admins` group can open the admin app.

`infra/aws/identity.yml` is the invite-only variant with required MFA.

## Supabase

The backend verifies access tokens and enforces ownership/roles. It currently has no
login/refresh endpoint or HttpOnly-cookie session store: refresh-token lifecycle is
owned by the frontend Supabase SDK. Chat `conversation_id` and login sessions are
separate identifiers. See [local stack verification](local-stack-verification.md).

### Enable or disable

Auth defaults to `IAC_AUTH_PROVIDER=disabled`. This keeps local development and the
existing API-token mode available; no Supabase client is created and no Supabase
request is sent. Unauthenticated development is a single-operator admin workspace,
not a public multi-user deployment.

To enable identity, set these in `backend/.env` and restart the backend:

```dotenv
IAC_AUTH_PROVIDER=supabase
IAC_SUPABASE_URL=https://your-project.supabase.co
IAC_SUPABASE_PUBLISHABLE_KEY=sb_publishable_your-public-key
IAC_ALLOWED_HOSTS=localhost,127.0.0.1,your-app.example.com
```

A legacy **anon** JWT key is supported. Secret/service-role keys are rejected and
must never be placed here. Configuration is returned publicly by
`GET /api/v1/auth/config`; the key must be safe to publish. Remote Supabase URLs must
use HTTPS; loopback HTTP supports local Supabase development. No frontend build-time
credential is necessary. Supabase sessions take precedence over legacy API-token
mode: configured Supabase mode accepts verified Supabase identities only.

Configure the actual application origin as the **Site URL** and allow its callback
URL (`https://your-app.example.com/`) under Supabase Authentication URL Configuration.
Add local origins separately for development. Enable the email/password provider,
choose confirmation and password policies, and configure email delivery in Supabase
for real registration/recovery emails. The app uses the official JS SDK with PKCE,
persistent sessions and automatic refresh. Email links must return to the same
browser that initiated a PKCE flow so its verifier is available.

Implementation references: [Supabase signup](https://supabase.com/docs/reference/javascript/auth-signup),
[password recovery](https://supabase.com/docs/reference/javascript/auth-resetpasswordforemail),
[verified user lookup](https://supabase.com/docs/reference/javascript/auth-getuser).

## User flows

| Action | Flow |
| --- | --- |
| Register | Email/password + confirmation → SDK `signUp` → confirmation notice; if Supabase returns a session immediately, open workspace |
| Login | SDK `signInWithPassword` → session → backend readiness and owned history |
| Forgot password | SDK `resetPasswordForEmail` → neutral email notice → Supabase sends recovery link |
| Recover password | SDK exchanges callback code using stored PKCE verifier → `PASSWORD_RECOVERY` → new password/confirmation → SDK `updateUser` → workspace |
| Session refresh | SDK refreshes token → API client updates its in-memory Bearer header |
| Invalid backend session | API returns 401 for current token → clear local session → sign in again; never replay failed mutation |
| Logout | Account menu → SDK `signOut` with `scope: local` → clear this account's history cache and unmount workspace |

Logout ends the current browser session, not sessions on all other devices. Access
JWTs can remain valid until expiry according to Supabase's token lifecycle. The app
does not claim immediate global revocation. Passwords go directly to Supabase over
its SDK; the application does not store passwords, implement password hashing or send
recovery email itself. SDK session persistence uses browser storage, so deployment
must maintain normal web protections against script injection.

## Backend verification and roles

With the default `IAC_SUPABASE_VERIFICATION=remote`, `SupabaseAuth.authenticate`
calls the configured Supabase origin's `/auth/v1/user` with the Bearer token and public API key. It validates
the returned UUID and trusts only `app_metadata.role == "admin"` for administrator
access. User-editable `user_metadata` cannot grant privileges. The five-second request
has a 64 KiB response limit, follows no redirects and returns safe errors:

| Result | Application response |
| --- | --- |
| Missing/invalid/expired token | `401 UNAUTHORIZED` |
| Identity service unavailable, malformed or oversized response | `503 AUTH_UNAVAILABLE` |
| Member requests operations, status or MCP on the admin host | `403 ADMIN_REQUIRED` |
| Operations, status or MCP on the workspace host | `404` |
| Conversation routes on the admin host as an administrator | `404` |
| Cross-account conversation/version/run/project | `404` to avoid exposing existence |

Remote verification is uncached and depends on Supabase Auth availability. The browser never decides its authoritative backend role. Set an admin's
`app_metadata.role` through trusted Supabase administration tooling; signup never
self-assigns admin. `/`, assets, `/unavailable.html`, auth configuration, healthz and
API documentation can load without a session; application data stays protected.

## Optional cached public-key verification

For asymmetric signing projects, install the optional Python dependency from `app/`:

```bash
uv pip install --python backend/.venv/bin/python --editable 'backend[supabase]'
```

Set `IAC_SUPABASE_VERIFICATION=jwks` in `backend/.env` and restart the backend.
`remote` remains the default and does not import the optional JWT dependency.

`CachedJwksVerifier` loads keys only from the configured project's
`/auth/v1/.well-known/jwks.json`. It accepts RS256/ES256, verifies signatures,
issuer, audience, expiry, issued-at, subject UUID and authenticated role, and rejects
unsupported critical headers. Token-supplied key URLs are ignored. Discovery is
limited to five seconds, 64 KiB and 32 keys, with redirects rejected. A per-process
lock coalesces concurrent discovery; keys expire after five minutes. Unknown keys
can trigger a refresh at most once per five seconds. Failed discovery is also
cooled down; expired cached keys are never used during an outage. Restarting the
backend or calling the trusted internal `verifier.clear()` hook purges the cache.

Only public keys are cached, never access tokens or identity lookup responses.
Legacy HS256 tokens still use Supabase's live `/user` endpoint. A signed admin role
also requires live user lookup on every request, including current app_metadata role
and matching subject identity. A removed admin role cannot retain admin access just
because an older signed token contains it. Newly promoted users must refresh their
session to receive updated claims.

Regular asymmetric user JWTs in JWKS mode can remain usable until expiry even after
a session/account change; local verification is not immediate revocation checking.
Use remote mode when live user-state checks are required for every request. Follow
Supabase's signing-key rotation overlap guidance (at least 20 minutes for standby or
revoked keys) because the provider also caches discovery. This mode has been tested
with real locally generated RSA/ECDSA signatures, not with a configured live project.

References: [verified cached claims](https://supabase.com/docs/reference/javascript/auth-getclaims),
[JWT discovery and rotation](https://supabase.com/docs/guides/auth/jwts),
[Supabase Auth middleware](https://github.com/supabase/auth/blob/master/internal/api/middleware.go).

## Ownership and existing data

SQLite stores an indexed `owner_id` on each new conversation. Initialization adds
this column to older databases without altering saved payloads. Existing ownerless
local-development chats remain ownerless; enabling Supabase does not assign them to
the first person who signs in. Admins can inspect them. Back up the database before
any future explicit ownership migration.

`GET /api/v1/conversations` returns up to 20 chats owned by the current identity.
Create-idempotency scopes include user ID. Message replay checks ownership before
reading cached responses. Run/project artifact routes check IDs against owned
conversation state. Users create generation/inspection work through conversations;
unassociated direct run/project creation is reserved for administrators in Supabase
mode. Git APIs check conversation ownership before touching storage. Reads and writes
apply the owner predicate in SQL; even an internally substituted payload ID cannot
update another account. Engine authorization uses owner-scoped SQL existence checks
instead of loading every conversation payload into Python. Both SQLite and the PostgreSQL conversation adapter provide these
application-enforced predicates; PostgreSQL RLS is not enabled.

Frontend recent history is namespaced by user ID. Logout unmounts drafts and removes
the account's recent-history cache. Server messages and versions persist. The workspace API
retains its existing administrator permissions. The separate admin app shows activity
metadata and has no conversation routes. Use `IAC_ADMIN_ALLOWED_HOSTS` and
`IAC_ADMIN_ALLOWED_ORIGIN` for its own host and origin.

When Auth is disabled, `IAC_API_TOKEN` grants normal API access and
`IAC_ADMIN_API_TOKEN` grants admin access; they must differ. Token mode is a shared
workspace rather than individual identity/ownership. Do not put an admin token into
frontend bundles. Vite's local fallback proxy token is used only when the browser has
not supplied its own Authorization header.

See [test coverage](testing.md). Protocol and browser tests use a local fake identity
service or intercepted SDK requests; production Supabase email, redirects, DNS and
provider policies still require verification with the configured project.
