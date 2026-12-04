# Tracing: LangSmith Cloud and optional Langfuse

## LangSmith Cloud (standalone Compose default)

The app and engine export their explicit agent/model/tool spans with an OTLP/HTTP
exporter. No local observability database, worker or collector is required. Set in
**both** services' private `.env.compose` files:

```dotenv
IAC_TRACE_PROVIDER=langsmith
IAC_TRACING=1
LANGSMITH_ENDPOINT=https://apac.api.smith.langchain.com
LANGSMITH_API_KEY=your-private-key
LANGSMITH_AGENT_ID=your-registered-agent
LANGSMITH_AGENT_ENVIRONMENT=local
# Optional for keys spanning multiple workspaces:
# LANGSMITH_WORKSPACE_ID=your-workspace-uuid
# App only; copy the actual dashboard URL from LangSmith:
# IAC_LANGSMITH_DASHBOARD_URL=https://smith.langchain.com/...
```

Select the API region matching your account. A `LANGSMITH_PROJECT` can be used
instead of the registered agent/environment pair. Never set both addressing modes.
`LANGSMITH_AGENT_ID` selects an observability destination; it does not authorize
agents or replace the app's user identity. Do not paste keys into chat or commit
the private env files. If credentials are maintained in `infra/.env`, copy only the
necessary LangSmith fields into each runtime file; the whole infra env is not loaded.

Start `make all` in `multi-agent-system/`, then `make connected` in `app/`.
Standalone Compose pins `LANGSMITH_TRACING=false` to prevent LangGraph's automatic
SDK instrumentation from duplicating the explicit spans. `IAC_TRACING=1` controls
the manual adapter independently. It sends `x-api-key` plus either the project
header or both agent/environment headers to `${LANGSMITH_ENDPOINT}/otel/v1/traces`.
Redirects are disabled. The frontend receives neither these headers nor the key.

The app's Observability page displays LangSmith configuration, saved trace IDs and
the configured dashboard link. It does not construct Langfuse trace URLs for
LangSmith. `thread_id` and `conversation_id` metadata group turns in one chat.
W3C propagation, redaction, error handling and the trace boundaries below apply to
both providers. Cloud ingestion is asynchronous; configured status is not delivery
proof, so the operations API continues to return `delivery_verified=false`.

`backend/tests/test_langsmith_tracing.py` checks the actual OTLP adapter with an
in-memory exporter, including an HTTP engine/MCP worker tree, shared thread ID,
usage attributes, redaction and failure isolation. For a runtime fixture check:

```bash
IAC_TEST_APP_URL=http://127.0.0.1:8088 python3 scripts/compose-smoke.py
```

Then inspect that conversation's saved trace ID in LangSmith to verify cloud
delivery. This check does not call a paid model or apply Terraform.

For API readback of a completed generation, with the backend virtual environment:

```bash
IAC_TEST_APP_URL=http://127.0.0.1:8088 backend/.venv/bin/python scripts/langsmith-verify.py --conversation CONVERSATION_ID
```

The verifier resolves the configured destination, polls cloud storage and checks
one root, every parent link, the shared thread and both service instances. LangSmith
stores the original W3C ID in `OTEL_TRACE_ID` metadata; its native trace UUID can
differ. The verifier reports both IDs, without printing credentials.

References: [LangSmith OpenTelemetry](https://docs.langchain.com/langsmith/trace-with-opentelemetry),
[agent addressing](https://docs.langchain.com/langsmith/log-traces-to-agent).

## Legacy local Langfuse

The app and engine can also instrument operations using the pinned Langfuse
Python SDK. Set `IAC_TRACE_PROVIDER=langfuse`, `IAC_TRACING=1` (or use the legacy
`IAC_LANGFUSE=1` flag when no explicit provider is selected). Both services require an
explicit `LANGFUSE_BASE_URL`, public key and secret key; missing configuration fails
startup instead of sending data to an implicit cloud destination.

## Local full deployment

From `app/`, with the Docker daemon available:

```bash
python3 scripts/docker-stack.py build --wsl Ubuntu
python3 scripts/docker-stack.py observe --wsl Ubuntu
```

`observe` creates `backend/.env.observability.json` once, mode `0600`, with separate
random passwords and API keys. The file is ignored by Git and excluded from build
archives. Credentials are streamed over stdin to the Docker host, passed through a
private runtime environment and never included in command arguments or the image.
Later `up` commands reuse the saved observability configuration and the independent
app model configuration. `test` deliberately resets app/engine to fixture providers.

The overlay `infra/docker/observability.yaml` starts the full Langfuse 4.91.0 web and
worker, dedicated PostgreSQL, ClickHouse, Redis and MinIO. Web/worker images are
pinned by digest. Data lives in named Docker volumes; `down` preserves them.
Vendor usage telemetry is disabled. The web UI binds to `127.0.0.1:3000`; object
storage binds to `127.0.0.1:9090`; internal databases have no published ports.

Open **http://localhost:3000**, sign in as **admin@magi.local**, and read the password
from the `LF_ADMIN_PASSWORD` field in the private JSON file. Select the **MAGI AWS**
project. The application also exposes **Observability → Traces → Open Langfuse**
and links from saved routing records. The app view remains administrator-only.
Langfuse has its own login; its admin login does not enable Supabase auth in the app.

The Compose memory limits and bounded Node build heap target a small local VM.
Building and running the full platform together can cause swapping on a 4 GB host;
use more RAM for comfortable development. This is a local test deployment.

## Source preview without Docker control

When existing Langfuse/MCP HTTP ports work but the WSL Docker bridge is unavailable,
the source app and engine can run independently in Debian:

```bash
python3 scripts/tracing-preview.py
# Or use the existing saved app model configuration:
python3 scripts/tracing-preview.py --live-app
# Or enable both models, each from its own private configuration:
python3 scripts/tracing-preview.py --live-app --live-engine
```

Open **http://127.0.0.1:8090**. The engine listens on loopback port 8091 with a random
service token passed only through its environment. By default both models are fixture.
`--live-app` loads only the app's saved model settings; `--live-engine` independently
loads model settings from `multi-agent-system/.env`. Runtime service/auth/storage
settings cannot be overridden by that model file. Startup does not call a model
unless the persistent engine has interrupted work to recover.
This requires the backend virtual environment with engine/MCP/observability packages
and a built frontend. Ctrl+C stops only these preview processes.

Preview chats, runs, logs and Git versions persist separately under
`.iac-agent/tracing-preview/`, in a directory restricted to its owner. They do not
migrate or replace the Docker app's PostgreSQL/engine data. Langfuse and MCP continue
using their existing Docker services. To verify with fixture mode:

```bash
IAC_TEST_APP_URL=http://127.0.0.1:8090 python3 scripts/tracing-smoke.py
```

The smoke script refuses `--live-app` providers; use the preview's default fixture
mode for automated generation tests, then restart with `--live-app --live-engine`
for interactive chat and model-based engine clarification. The production Docker
image still needs rebuilding after bridge recovery.

## Trace boundaries

```mermaid
flowchart TD
  Turn[assistant.turn — one chat turn] --> Understanding[understanding]
  Understanding --> Model[model.generate, when a model is configured]
  Turn --> State[state.update — brief before/after]
  Turn --> Router[router.decision]
  Turn --> Tool[tool.engine.generate / answer / cost / inspect]
  Tool --> Request[engine.request]
  Request --> Run[engine.run — background job]
  Run --> Planner[workflow.plan]
  Planner --> MCP[mcp.call — endpoint, operation, arguments, result]
  Run --> Writer[workflow.write_and_check]
  Run --> Reviewer[workflow.review]
  Run --> Publish[workflow.publish]
```

`conversation_id` is the Langfuse `session_id`. Each chat turn owns a new trace root;
`run_id` correlates engine work and artifacts. A read-only advice turn still produces
chat/understanding/state/router observations without pretending generation occurred.
The root records the proposed and final routing actions, scope/capability warning or
error, and active run. The router's structured decision and brief changes explain
what happened; internal model reasoning is not requested or stored.

W3C `traceparent` and a validated 32-hex `X-Magi-Session-ID` cross the authenticated
backend-to-engine boundary. No credentials are propagated as trace context.
`copy_context()` carries the active observation into engine and MCP worker threads.
Engine run/job trace links are persisted separately from run payloads, without
changing optimistic run versions, so recovery can attach `engine.resume` to the
original trace/session.

All configured provider adapters produce generation spans. OpenAI-compatible and
DeepSeek responses record provider-reported input/output token counts. Other
providers currently record spans without usage counts. Fixture runs do not imply
an LLM was called. No token count or model cost is invented when unavailable.

## Content and failures

Input/output is bounded (24,000 characters per string, 40 list items, 60 object
fields and eight levels). Sensitive field names, extracted sensitive facts, common
inline credentials, JWTs, AWS access keys, private keys and known secret environment
values are redacted before SDK serialization. Hidden reasoning fields are redacted.
Request headers and provider clients are not captured. Redaction is defensive,
not a reason to enter credentials in chat. Traces remain private project data.

Caught domain failures are recorded on the turn/run. Export failures log safe
warnings and do not replay or change application operations. Clients flush during
shutdown. Health, configured exporter capability and successful ingestion are
separate facts: `/api/v1/operations` keeps `delivery_verified=false`; a health response
alone does not establish that a particular observation arrived.

The small SDK adapter is mirrored in `iac_studio/tracing.py` and
`iac_agent/tracing.py` to preserve standalone installation of both services. Keep
their transport/redaction behavior aligned when changing the protocol.

## Verification

`backend/tests/test_tracing.py` exercises the real SDK with an in-memory exporter:
HTTP handoff, a complete parent tree, worker propagation, job recovery, generation
usage, error spans, redaction and exporter failure behavior. Its model transport is
controlled locally; it is not a live-model quality evaluation.

For actual local ingestion, temporarily select a fixture app configuration:

```bash
python3 scripts/docker-stack.py up --wsl Ubuntu --app-env /tmp/magi-tracing-fixture.json
python3 scripts/tracing-smoke.py
python3 scripts/docker-stack.py up --wsl Ubuntu
```

The fixture file must contain `{"IAC_LLM_PROVIDER":"fixture"}`. The smoke script
refuses live app/engine providers before sending synthetic prompts. It checks actual
chat → HTTP engine → real documentation MCP → generation, then advice in the same
session with a distinct trace. It reads the current **Observations API v2**, verifies
one root and every parent link, and saves ID/count evidence to
`.iac-agent/tracing-smoke.json`. No Terraform apply occurs.

Langfuse ingestion is asynchronous; the verifier polls for up to 90 seconds. The v4
server removed legacy `/api/public/traces` reads, so those endpoints returning 404
do not indicate exporter failure.

References: [Langfuse instrumentation](https://langfuse.com/docs/observability/sdk/instrumentation),
[sessions](https://langfuse.com/docs/observability/features/sessions),
[headless initialization](https://langfuse.com/self-hosting/administration/headless-initialization),
[v4 read API migration](https://langfuse.com/faq/all/deprecated-api-migration).
