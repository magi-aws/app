# MAGI

Multi-Agent-Generation-IaC-for-AWS

`frontend/` contains the React and TypeScript workspace. `backend/` is the app's
independent FastAPI backend: conversations, model routing, API policy and frontend
delivery. `multi-agent-system/` is an optional engine reached through an adapter.
The app can run without it, call its standalone HTTP API, or embed its Python package.
See the [module documentation](docs/README.md), [system flows](docs/system-flows.md),
[conversation and account memory](docs/conversation-memory.md),
and [backend boundaries and scenario tests](docs/assistant-orchestration.md).
The current versions and cross-repository boundaries are summarized in the
[workspace and repository status](docs/repository-overview.md).

[App CI and delivery](.github/workflows/ci.yml) checks the app against the
reviewed agent commit in `AGENT_SHA`. Run `bash scripts/ci/install.sh` in a
prepared Python 3.12 environment and `make ci` for the backend, disposable
PostgreSQL and browser suites. Only this workflow publishes the web and backend
images. See [setup and staging](https://github.com/magi-aws/infra/blob/main/ci/README.md).

## PostgreSQL 17

Follow the [local setup, SQLite cutover and RDS guide](docs/postgresql.md).
Set `IAC_CONVERSATION_DATABASE_URL` on the backend and `IAC_ENGINE_DATABASE_URL`
on the engine. The schemas and logins are separate. Back up the Git folder too.

## Compose riêng cho frontend và backend

Chạy từ `app/` (Docker Compose v2.24+):

```bash
cp .env.compose.example .env.compose
make up                  # frontend + backend, chat fixture offline
make backend             # chạy/build riêng BE
make frontend            # FE và BE cần cho reverse proxy
make ps
make logs SERVICE=backend
make down                # giữ volume và lịch sử
```

Mở http://127.0.0.1:8088 để trò chuyện và http://127.0.0.1:8089 để quản trị. API trực tiếp ở http://127.0.0.1:8000/docs.
FE là bản React build phục vụ qua Nginx, `/api` proxy cùng origin tới BE.
Hai Dockerfile chỉ cần checkout `app`; backend HTTP không cài hoặc khởi động engine.
Các giá trị `.env` phát triển cũ không được tự dùng làm model cho Compose.

Để sinh Terraform, trước tiên chạy `make up` hoặc `make all` ở
`../multi-agent-system`, rồi:

```bash
make connected           # dùng thêm compose.system.yaml
IAC_TEST_APP_URL=http://127.0.0.1:8088 python3 scripts/compose-smoke.py
make down-connected
```

Đặt `IAC_ENGINE_TOKEN` trong `.env.compose` của app bằng `IAC_API_TOKEN` trong
`.env.compose` của engine. Chỉ BE tham gia mạng `magi-system`; browser không gọi
engine hoặc MCP trực tiếp. `MAGI_SYSTEM_NETWORK` đổi tên mạng nếu cần chạy nhiều
stack. Mặc định SQLite và Git history nằm trong volume `app-data`; cấu hình
`IAC_CONVERSATION_DATABASE_URL` nếu dùng PostgreSQL ngoài.

Triển khai AWS vẫn tắt mặc định. Để bật, cấu hình Terraform CLI/provider mirror,
S3 state bucket và AWS workload identity ở `multi-agent-system`; xem
[`deployment.md`](../multi-agent-system/docs/deployment.md). Khi engine báo tính
năng đã bật, tab Terraform cho phép tạo plan và chỉ apply sau khi người dùng xem
thay đổi rồi nhập `APPLY`.

`APP_LLM_PROVIDER` chọn model của app; cấu hình key/model tương ứng trong chính
`.env.compose`. Engine có cấu hình riêng. Fixture không gọi LLM tính phí.
Khi dùng embedded engine, `IAC_EC2_ACCESS_POLICY` chọn cách xử lý access EC2 chưa
được nêu trong yêu cầu: mặc định `require_explicit` sẽ hỏi lại; chỉ dùng
`assume_isolated` khi đó là chính sách của môi trường.
Để trace cả app và engine, đặt `IAC_TRACE_PROVIDER=langsmith`, `IAC_TRACING=1`,
`LANGSMITH_API_KEY` và `LANGSMITH_ENDPOINT` đúng region trong cả hai file
`.env.compose`. Chọn `LANGSMITH_PROJECT` hoặc cặp `LANGSMITH_AGENT_ID` /
`LANGSMITH_AGENT_ENVIRONMENT` đã đăng ký; không đặt cả hai cách.
`IAC_LANGSMITH_DASHBOARD_URL` là URL dashboard dùng cho nút mở LangSmith.
Compose dùng OTLP trực tiếp, không cần container observability local.
Xem [tracing](docs/tracing.md) để cấu hình và kiểm tra; `infra/.env` không được
tự động đưa toàn bộ vào container. Chỉ chép các biến LangSmith cần thiết.
Các port, token và auth mặc định chỉ dành cho local; các cổng publish trên loopback.
`make config` kiểm tra cả hai chế độ mà không in cấu hình chứa credential.
Không dùng `down -v` nếu cần giữ dữ liệu. Stack test tích hợp cũ bên dưới vẫn được giữ.

## Docker test stack

Run `python3 scripts/docker-stack.py build --wsl Ubuntu`, then
`python3 scripts/docker-stack.py up --wsl Ubuntu`. Open http://127.0.0.1:8088/ for chat and http://127.0.0.1:8089/ for administration.
The stack includes PostgreSQL, a separate generation engine, Terraform MCP and
AWS API MCP, plus official AWS Knowledge access. Run
`python3 scripts/docker-stack.py test --wsl Ubuntu` for containerized tests.
See [Docker and MCP](docs/docker-and-mcp.md) for configuration and limits, and
[code organization](docs/code-organization.md) for the revised module layout.

## Run the workspace and admin app locally

With `uv`, Node.js, and npm installed, set up dependencies from this repository's root:

```bash
./scripts/setup.sh
```

The script creates `backend/.venv` with Python 3.12, installs the local backend and
its dependencies, then runs `npm ci` in `frontend/` using `package-lock.json`.
It does not install the generation engine by default. Rerunning it reuses
the existing environment. Activate it with `source backend/.venv/bin/activate`.

For embedded generation, run `IAC_ENGINE_MODE=embedded ./scripts/setup.sh`.
That mode installs a sibling `../multi-agent-system` checkout in editable mode,
or downloads the engine if there is no checkout. Set `IAC_AGENT_DIR` for another
local checkout. Set the runtime mode in `backend/.env` as well; setup does not edit it.

Build the frontend and start the web app separately. Use Node.js 22.12+ (required by the current Supabase SDK).

```bash
# From app/frontend
npm run build

# From app/backend
.venv/bin/python -m iac_studio --admin-port 8002
```

Open `http://127.0.0.1:8000` for chat and `http://127.0.0.1:8002` for administration. The default fixture model runs offline. Without an
engine, chat can explain AWS choices and saves its history; generation and inspection
report `ENGINE_NOT_CONFIGURED`. Enable `http` or `embedded` below to generate Terraform.
Then request a private S3 bucket with versioning, answer the region question, and
inspect Architecture, Terraform or Checklist. Click a diagram resource and use
**Ask MAGI** or **Add to chat**. Resource images come from the
[AWS Architecture Icons package](https://aws.amazon.com/architecture/icons/).

New diagrams follow the [MAGI generation architecture](../multi-agent-system/docs/architecture-v2.md). The preview uses the official draw.io viewer hosted with the app, so it can render the generated XML without contacting a third-party diagram server.

From `backend/`, the app stores conversations and last observed run context in
`app/.iac-agent/runs.sqlite`. Override it with `--db` or `IAC_DATABASE`. In HTTP mode,
the engine owns its own run/project/cost database and canonical artifacts; no shared
filesystem is needed. Embedded mode keeps both sets of tables in the app database.
Recent chat IDs and titles are cached in the browser. Optional Supabase identities
also retrieve their own server-side conversation history.

## Choose the generation engine

| `IAC_ENGINE_MODE` | App dependency | Behavior |
| --- | --- | --- |
| `disabled` (default) | App only | Conversations and AWS advice; no generation engine started |
| `http` | App only | Calls the independently running system at `IAC_ENGINE_URL` |
| `embedded` | App plus optional `iac-agent` | Runs the system inside the app process |

For two independent processes, start the engine from `multi-agent-system/` using
its own environment, after its setup script has installed dependencies:

```bash
IAC_LLM_PROVIDER=fixture IAC_API_TOKEN=local-engine-token \
  .venv/bin/python -m iac_agent --port 8001 --db .iac-agent/engine.sqlite
```

Start the app from `app/backend/`:

```bash
IAC_ENGINE_MODE=http IAC_ENGINE_URL=http://127.0.0.1:8001 \
  IAC_ENGINE_TOKEN=local-engine-token IAC_LLM_PROVIDER=fixture \
  .venv/bin/python -m iac_studio --port 8000 --admin-port 8002
```

Alternatively put the three engine variables in `backend/.env`. `IAC_ENGINE_TOKEN`
matches the engine's `IAC_API_TOKEN`; the app's own `IAC_API_TOKEN` is separate.
Only the app backend calls the engine. The frontend keeps calling the same `/api`
URLs and receives downloads through the app. Provider/AWS settings are configured
separately in each process; setting a provider key on the app does not configure
the engine. HTTP mode never loads the engine's `.env` or starts a local worker.

For one process, install the optional engine as above and set
`IAC_ENGINE_MODE=embedded` in `backend/.env`. The system also keeps its standalone
CLI/API entry points. Switching modes does not migrate runs between databases;
keep the original engine/database available for conversations that refer to it.

If an HTTP engine stops, the app can still show saved conversation messages and
the last observed run, labelled with a connection notice, and answer design
questions. Downloads, generation, inspection and pricing require the engine.
The UI checks the connection again; it never resubmits generation automatically.

## Develop the frontend

Run `npm run dev` for the workspace on port 5173 and `npm run dev:admin` for the admin app on port 5174. The admin proxy targets port 8002.

Run these commands in separate terminals.

```bash
# app/backend
IAC_ALLOWED_ORIGIN=http://127.0.0.1:5173 .venv/bin/python -m iac_studio --api-only --admin-port 8002

# app/frontend
npm run dev
```

Vite forwards `/api` and `/healthz` to `http://127.0.0.1:8000`. Set `IAC_BACKEND_URL` to change the target. If the development API requires `IAC_API_TOKEN`, set it in the environment of the Vite server so the proxy can send it.

The development proxy preserves the browser-facing Host header so the backend can
verify same-origin requests from either `http://127.0.0.1:5173` or
`http://localhost:5173`. You do not need `IAC_ALLOWED_ORIGIN` for requests through
this proxy. Set it to the exact frontend origin only when calling the backend
directly across origins. Restart Vite after changing its configuration.
Run `npm run test:proxy` from `frontend/` to check this behavior against a temporary
fixture backend, including rejection of foreign origins.

Configure DeepSeek, Gemini, Bedrock, or an OpenAI-compatible provider in the Python process.
The `terraform` validation profile requires Terraform CLI, a provider mirror, and
a lockfile. [Provider and Terraform setup](../multi-agent-system/README.md#chọn-provider-và-workflow)

From the app repository root, copy the configuration templates:

```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

Set the model provider, model ID, and API key in `backend/.env`.
`python -m iac_studio` loads this file automatically; exported environment
variables take precedence. Set `IAC_BACKEND_URL` in `frontend/.env` to change the
development API target. If you enable `IAC_API_TOKEN`, use the same value in both
files for the Vite proxy. Restart the backend and Vite after editing these files.
The default templates use the offline fixture provider and catalog validation.
Set `IAC_LLM_PROVIDER=deepseek` and `DEEPSEEK_API_KEY` to try DeepSeek. For Gemini,
set `IAC_LLM_PROVIDER=gemini`, `GEMINI_API_KEY`, and `IAC_MODEL_ID` to a model
available to your key that supports JSON output. The app has its own model
adapters under `iac_studio/llm`; no extra SDK is needed for these providers. Keep keys in
`backend/.env`. The template also includes OpenAI-compatible settings.
Set `IAC_MODEL_MAX_TOKENS` if needed to raise the output budget within your model's limit.
Catalog validation can run with
a live model; Terraform validation requires the tooling described in the core README.

After a completed run, open **Monthly cost** to inspect the monthly usage scenario,
edit assumptions, calculate a service breakdown, and download the current estimate.
EC2 compute, gp3 root storage and S3 Standard storage/requests have mappings. Prices
are partial USD subtotals; transfer, taxes and other exclusions stay visible.

Install the core's optional `requirements-costs.txt` in the **engine's** environment,
then configure `IAC_COST_PROVIDER=aws-calculator` and an authorized `AWS_PROFILE`
there. For embedded mode, that is `backend/.venv` and `backend/.env`.
This is independent of the LLM provider. Without AWS configuration,
the tab shows the scenario and connection status without inventing prices.
See [Monthly cost integration](../multi-agent-system/docs/monthly-cost.md) for IAM,
defaults, coverage and API details. The AWS Calculator button opens a blank public
calculator; estimates are not automatically saved/shared there.

## Test the workflow

From `frontend/`, install Chromium for Playwright and run the browser suite. It starts a fixture backend on a temporary loopback port with its own SQLite database. Set `IAC_TEST_PYTHON` if you installed the backend in a different virtual environment.

```bash
npx playwright install chromium
npm run test:e2e
npm run test:architecture
# The same browser flows through an independently started HTTP engine:
IAC_TEST_ENGINE_MODE=http npm run test:e2e
IAC_TEST_ENGINE_MODE=http npm run test:architecture
```

The suite checks the activity indicator, reload and resume, Draw.io XML, Terraform,
the checklist, attachment-based chat, ZIP downloads, mobile width, website server
clarification, and broader design advice. It also asks an explanation while a region
choice is pending and verifies that the original generation still resumes. A fifth
flow checks starter prompts, the keyboard-accessible quick guide, mobile navigation,
and draft preservation when switching between Conversation and Results.

The UI serves Inter and SVG controls locally. The font license is in
`frontend/public/assets/licenses/inter-OFL.txt`. `WorkspaceChrome.tsx` owns the
navigation and welcome prompts, `QuickGuide.tsx` the native help dialog, and
`MessageBody.tsx` escaped text with common emphasis/code formatting. Generation and
conversation state remain in the existing API and hooks. On narrow screens the two
panels use a view switcher, and recent chats are available from the navigation menu.
Message drafts and their resource/file/check attachments stay separate for each
chat, including New chat, while the app remains open. Switching chats or panels
preserves them; a successful send clears them and a failed send keeps them for
retry. Unsent drafts are held in memory and are cleared on page reload.
Browser regressions also delay artifact downloads when switching runs to check
that the workspace does not display the previous run's source or diagram.

The UI uses a 16px base size, 17px conversation text and 16px message inputs.
Navigation, controls, workspace tabs and mobile layouts scale with the larger type.
The dashboard sidebar can collapse to an icon rail and temporarily expand on
hover or keyboard focus without moving the page. The collapse preference survives
reloads. Mobile keeps a full-width navigation drawer. Admin URLs such as
`#/metrics` support browser Back/Forward and remain selected after reload.

Press `/` or `Ctrl/Cmd+K` to search pages, actions and saved conversations. Use
Up/Down and Enter to choose a result, or Escape/click outside to dismiss. Plain
`/` and `t` then `s` (toggle sidebar) do not run while typing in form controls.
View selectors support Left/Right, Home and End. These interactions follow the
current [Kumo sidebar](https://kumo-ui.com/components/sidebar/),
[command palette](https://kumo-ui.com/components/command-palette/) and
[Cloudflare dashboard shortcuts](https://developers.cloudflare.com/changelog/post/2026-05-04-keyboard-shortcuts/),
with the app's own blue palette. Run `npm run test:navigation` for the navigation
and keyboard regressions.

The separate admin app has six screens. The workspace has no admin routes for operations, status or MCP.
Overview, Activity, Traces, Metrics, Logs and Connections are available to administrators. Trace selection/timeline/metadata,
metric ranges and log search/level filters are interactive sample layouts. Connections
show read-only server-managed configuration.
Traces, charts and logs start with an empty state; **Preview sample data** switches
to explicitly labelled synthetic design records. These screens are ready for a
future data adapter for metrics, logs and full span timelines. A configured trace
dashboard shows saved turn IDs and opens LangSmith or Langfuse. Connection
settings are configured on the backend; the browser does not accept provider credentials.

The Overview reads `GET /api/v1/operations`: saved decision counts, mean route
latency, recent activity metadata and reported engine configuration. It does not
return raw conversation text, source or provider keys. `GET /api/v1/observability`
on the engine reports configuration only; app and engine instrument agent/model/tool
spans, and exporter delivery is not verified by these endpoints. Old/offline
HTTP engines show an explicit missing-status state. Optional dashboard links can
be set with `IAC_LANGSMITH_DASHBOARD_URL`, `IAC_LANGFUSE_DASHBOARD_URL`, `IAC_METRICS_DASHBOARD_URL` and
`IAC_LOGS_DASHBOARD_URL`; URLs with credentials or query strings are excluded.
The storage card reports the active app adapter. The engine reports its own storage separately.
Restart the backend after this update to register the new read-only endpoints.

The **Live system status** panel checks the backend, the configured conversation database,
and the configured multi-agent engine. For HTTP engines it makes a real request to
`/api/v1/observability` using `IAC_ENGINE_TOKEN`, with a timeout of at most three
seconds and a 64 KiB response limit. A reachable engine that lacks this endpoint
is marked **Not verified**, while transport, authorization and malformed-response
failures are marked **Unavailable**. Embedded engines are checked in process;
disabled engines are **Not configured**. Model configuration is reported without
making billable model calls.

Optional service checks use `IAC_LANGFUSE_HEALTH_URL`, `IAC_METRICS_HEALTH_URL` and
`IAC_LOGS_HEALTH_URL`, with optional matching `IAC_*_HEALTH_TOKEN` Bearer tokens.
Set these to the service's health/readiness endpoint. Only HTTP(S) URLs without
embedded credentials, queries or fragments are accepted. Dashboard links are not
probed automatically. Probes run concurrently, allow three seconds per HTTP request,
reject redirects and require a 2xx response; they do not verify telemetry delivery.
Neither upstream bodies, endpoint URLs nor health tokens are included in results.

`GET /api/v1/status` returns the overall health and per-system checks with timestamps,
latency and safe error codes, under the app authentication policy with an additional administrator role check.
`/api/v1/operations` includes these checks alongside activity and configuration.
The UI refreshes health every 30 seconds while visible, supports manual refresh and
marks previous results as stale if refresh fails. A database failure preserves the
status overview and marks activity unavailable. The public `/healthz` endpoint
continues to report backend liveness independently of external dependencies.

Run `npm run test:operations` from `frontend/` for preview interactions and
layout checks at 320, 390, 768 and 1440 pixels. Screenshots are stored under
`app/.iac-agent/ui-refresh/`. Set `IAC_TEST_ENGINE_MODE=http` to run the same
checks with separate app/engine processes.

From `backend/`, run the backend tests and independent assistant scenarios.
These integration/scenario tests need the optional engine installed, even though
running the app in disabled/HTTP mode does not:

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m iac_studio.assistant.evaluation \
  --out ../.iac-agent/evaluations/assistant-fixture.json
```

Scenarios default to the offline fixture even if provider keys are configured.
Use `--live --env .env` explicitly to test your model; it consumes provider usage.
The scenario runner disables AWS pricing and never applies infrastructure. Each
step has committed expected results, and generated HCL is checked independently
of the workflow's success status. Reports include routing, model call counts and
latency, with conversation/source evidence in the sibling report directory.

## Optional identity, bilingual UI and generated code history

The EN/VI picker changes interface copy, dates and numbers while preserving user text
and generated English code. Backend outages, maintenance, access errors and failed
artifact reads have specific recoverable screens. See [UI behavior](docs/workspace-ui.md).

Set `IAC_AUTH_PROVIDER=supabase` plus the Supabase URL and publishable key to enable
login, register, forgot/reset password and logout. Without it, the module is disabled.
The API verifies identities and ownership; Observability is admin-only. Configure
Supabase redirects and email delivery before live use. See [Auth setup and roles](docs/auth.md).

Successful generated Terraform is captured in a separate local Git repository per
conversation, with real source views and diffs in Terraform → Version history. It
requires Git CLI and persistent storage; it does not commit the app checkout or use
Supabase Storage. See [version storage and API](docs/generated-code-versions.md).

Use [tests and verification](docs/testing.md) for complete backend/browser commands
and the coverage map. No auth provider, storage migration or hosting fallback has
been provisioned externally by these code changes.

The latest [Supabase pattern adaptations](docs/supabase-patterns.md) cover URL-backed
output tabs, compact layouts, field-level errors, owner-scoped SQL, and an optional
cached public-key verifier. Auth stays optional; see its configuration and limits
before switching verification modes.
