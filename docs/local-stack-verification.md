# Local stack verification

Verified on 2026-12-02. This is a development stack, with the following independently
configured components:

| Component | Entry point | Observed behavior |
| --- | --- | --- |
| Vite frontend | http://127.0.0.1:5173 | Proxies API requests to the Docker app |
| Backend and built frontend | http://127.0.0.1:8088 | Docker app remains in fixture test configuration while WSL control is unavailable |
| Isolated source preview | http://127.0.0.1:8090 | App and engine independently configured as DeepSeek; contextual question wording; own SQLite chat/run data |
| Conversation database | 127.0.0.1:55432 | PostgreSQL; persistent Docker volume |
| Generation engine | Internal Docker network | HTTP integration; fixture model, catalog validation, Python workflow; SQLite artifacts/run state |
| Terraform MCP | 127.0.0.1:8765 | Actual MCP initialization/tool listing passed |
| AWS API MCP | 127.0.0.1:8766 | Actual MCP initialization/tool listing passed; read-only; AWS account identity not verified |
| AWS Knowledge MCP | Public HTTPS | Actual MCP initialization/tool listing passed |
| Langfuse | http://localhost:3000 | Full v4 local stack; complete generation/advice parent trees verified from source preview |
| Authentication | Disabled | Local single-operator admin; no active account separation in this runtime |

## Chat sessions

Each conversation already has a server-generated UUID4 hex `conversation_id`. This
is the chat session ID; there is no second competing session identifier. Open
**Context → This conversation → Chat session ID** to view/copy it. The ID remains
the same after reloads and backend restarts. A new conversation gets a different ID.

PostgreSQL `assistant_conversations` stores the ID, owner, version and conversation
payload (messages, brief, understanding, pending turn and run references).
`assistant_commands` stores idempotent command results. Browser recent-history
storage is an index of recent chat IDs, not the authoritative transcript. The
recent list is limited to 20; this does not delete older server records.

| Identifier | Purpose |
| --- | --- |
| `conversation_id` | One continuing chat, including multiple generation runs |
| `run_id` | One engine generation task and its artifacts |
| `X-Request-ID` | One backend HTTP request |
| Supabase auth session | Login/token lifecycle, distinct from a chat |

Use `GET /api/v1/conversations/{conversation_id}` to inspect a chat with the
appropriate authorization. An ID is a lookup key, not an access credential.
Langfuse instrumentation now covers chat, understanding, state changes, routing,
model calls, engine agents and MCP tools, correlated by chat session/trace/run IDs.
See [tracing setup and verification](tracing.md). The final parent-tree correction
is tested through the source preview and actual collector. The Docker image still
awaits redeployment after a WSL Service timeout; the source preview is available
independently and retains its own databases.

## Auth responsibilities and verification limits

| Responsibility | Current implementation |
| --- | --- |
| Login, registration, password reset | Frontend official Supabase SDK → Supabase Auth |
| Persist session and refresh/rotate tokens | Supabase SDK in browser storage |
| API authentication | Browser sends access token as Bearer; backend verifies with Supabase or configured asymmetric JWT verifier |
| Role authorization | Backend trusts verified server `app_metadata.role`, never editable `user_metadata` |
| Chat/artifact isolation | Backend owner predicates, including idempotent replay and Git routes |
| Backend-owned cookie session / refresh endpoint | Not implemented |

The implementation passed local identity-protocol tests, real RSA/EC verification
tests and real PostgreSQL owner/idempotency/restart tests. Chromium tests exercise
the actual SDK with intercepted Supabase responses, including expired-session
refresh, rotated-token persistence, rejected-refresh logout and backend 401 behavior.
These are not live Supabase account/email/session-revocation tests. The current
running stack disables auth, so it cannot demonstrate actual multi-user isolation
through interactive login yet. See [auth setup and limitations](auth.md).

## Repeat checks

Read-only runtime endpoints (admin authorization required when auth is enabled):

```text
GET /api/v1/auth/config
GET /api/v1/ready
GET /api/v1/operations
GET /api/v1/integrations/mcp
```

Run from `app/`:

```bash
python3 scripts/docker-stack.py ps --wsl Ubuntu
python3 scripts/docker-stack.py test --wsl Ubuntu
python3 scripts/docker-stack.py up --wsl Ubuntu
```

`test` deliberately switches the app and engine to fixture providers before sending
test prompts, then exercises PostgreSQL, HTTP engine, real MCP documentation, code
generation, Git diffs and public AWS pricing. `up` restores the saved interactive app
model configuration. No Terraform apply is involved. The standalone smoke script
also refuses live providers before sending any test prompts.

For focused frontend checks, build `frontend/`, then run:

```bash
node --test --test-concurrency=1 tests/auth.test.mjs tests/memory.test.mjs
```

## Remaining end-to-end setup

1. Configure a Supabase project and test accounts, redirect allowlist and email
   delivery; enable auth explicitly. Verify user/admin access with real sessions.
2. Choose the desired auth ownership: keep the existing browser SDK or implement a
   backend-owned cookie session. The latter needs a separate implementation.
3. Redeploy the final tracing image after recovering WSL Service. The source preview
   already passed the collector ingestion/parent-tree verifier in [tracing](tracing.md).
   The Docker image includes the optional SDK and the local full Langfuse stack is initialized.
4. Configure a live engine model and Terraform CLI validation if those are the test
   target. The current engine fixture is intentionally deterministic.

The local Docker VM has approximately 4 GB RAM; verify capacity before adding the
full Langfuse stack. [Langfuse Lite](https://langfuse.com/docs/langfuse-lite) is an
official local emulator (beta) with a smaller trace viewer; it is a separate choice
and does not validate the full Langfuse platform or its access controls.
