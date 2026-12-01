# MAGI-AWS

Multi-Agent-Generation-IaC-for-AWS

`frontend/` contains the React and TypeScript workspace. `backend/` is the app's
independent FastAPI backend: conversations, model routing, API policy and frontend
delivery. `multi-agent-system/` is an optional engine reached through an adapter.
The app can run without it, call its standalone HTTP API, or embed its Python package.
See [backend boundaries and scenario tests](docs/assistant-orchestration.md).

## Run locally on one port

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

Build the frontend and start the web app separately. Use Node.js 20.19+ in the 20
series or 22.12+.

```bash
# From app/frontend
npm run build

# From app/backend
.venv/bin/python -m iac_studio
```

Open `http://127.0.0.1:8000`. The default fixture model runs offline. Without an
engine, chat can explain AWS choices and saves its history; generation and inspection
report `ENGINE_NOT_CONFIGURED`. Enable `http` or `embedded` below to generate Terraform.
Then request a private S3 bucket with versioning, answer the region question, and
inspect Architecture, Terraform or Checklist. Click a diagram resource and use
**Ask MAGI** or **Add to chat**. Resource images come from the
[AWS Architecture Icons package](https://aws.amazon.com/architecture/icons/).

New diagrams follow the [MAGI-AWS architecture export standard](../docs/spec/05-architecture-export.md). The preview uses the official draw.io viewer hosted with the app, so it can render the generated XML without contacting a third-party diagram server.

From `backend/`, the app stores conversations and last observed run context in
`app/.iac-agent/runs.sqlite`. Override it with `--db` or `IAC_DATABASE`. In HTTP mode,
the engine owns its own run/project/cost database and canonical artifacts; no shared
filesystem is needed. Embedded mode keeps both sets of tables in the app database.
Recent chat IDs and titles remain browser-local.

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
  .venv/bin/python -m iac_studio --port 8000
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

Run these commands in separate terminals.

```bash
# app/backend
IAC_ALLOWED_ORIGIN=http://127.0.0.1:5173 .venv/bin/python -m iac_studio --api-only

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
and draft preservation when switching between Conversation and Workspace.

The UI uses locally bundled Manrope typography and SVG controls; it does not load
fonts or icons from a third-party service at runtime. The font's OFL license is
shipped in `frontend/public/assets/licenses/manrope-OFL.txt`. `WorkspaceChrome.tsx` owns the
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
Open **Observability** from the sidebar (or mobile navigation) for five screens:
Overview, Traces, Metrics, Logs and Connections. Trace selection/timeline/metadata,
metric ranges, log search/level filters and connection drafts are interactive layouts.
Traces, charts and logs start with an empty state; **Preview sample data** switches
to explicitly labelled synthetic design records. These screens are ready for a
future data adapter; they do not ingest Langfuse, metrics or logs yet. Connection
forms are previews and do not save settings or accept provider credentials.

The Overview reads `GET /api/v1/operations`: saved decision counts, mean route
latency, recent activity metadata and reported engine configuration. It does not
return raw conversation text, source or provider keys. `GET /api/v1/observability`
on the engine reports configuration only; Langfuse's current adapter exports run
summaries, and exporter delivery is not verified by these endpoints. Old/offline
HTTP engines show an explicit missing-status state. Optional dashboard links can
be set with `IAC_LANGFUSE_DASHBOARD_URL`, `IAC_METRICS_DASHBOARD_URL` and
`IAC_LOGS_DASHBOARD_URL`; URLs with credentials or query strings are excluded.
PostgreSQL remains planned, and the storage card reports the current SQLite setup.
Restart the backend after this update to register the new read-only endpoints.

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
