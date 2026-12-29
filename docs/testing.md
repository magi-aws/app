# Tests and verification

## Setup and commands

Run from the `app/` repository. Node must satisfy `frontend/package.json`; the Python
test environment uses Python 3.12. Integration tests require the optional sibling
engine package, Git CLI and Chromium. Ordinary automated workflows use fixture models,
catalog validation, temporary databases and disabled or injected AWS pricing.
The Docker smoke test additionally retrieves real public AWS prices and MCP
documentation; it makes no paid model calls. They do not call
paid model APIs, send real email, provision cloud resources or apply Terraform.

```bash
IAC_ENGINE_MODE=embedded ./scripts/setup.sh
# Optional JWKS crypto tests (otherwise these tests are explicitly skipped):
uv pip install --python backend/.venv/bin/python --editable 'backend[supabase]'
(cd frontend && npx playwright install chromium)

# Backend unit, policy, adapter and real HTTP integration tests:
backend/.venv/bin/python -m unittest discover -s backend/tests -v

# Build once and run every frontend suite, including proxy and architecture:
(cd frontend && npm run test:ui)

# Focused frontend checks (each builds first):
(cd frontend && npm run test:auth)
(cd frontend && npm run test:versions)
(cd frontend && npm run test:states)
(cd frontend && npm run test:navigation)
(cd frontend && npm run test:operations)

# Separate app + engine processes for browser workflows/artifacts:
(cd frontend && IAC_TEST_ENGINE_MODE=http npm run test:e2e)
(cd frontend && IAC_TEST_ENGINE_MODE=http npm run test:versions)
```

Use `IAC_TEST_PYTHON` to select a different backend virtual environment and
`PLAYWRIGHT_BROWSERS_PATH` if browser binaries are stored outside the default cache.
Linux runners need the browser's shared libraries (or an appropriately configured
Playwright image). Loopback test servers need socket permission. Run browser suites
with limited file concurrency on small CI machines; `test:ui` uses two suites at once.
Tests clean up their processes and temporary SQLite/Git directories.

## Local AWS integration checks

From `app/`, use Python 3.12, uv, Node 22.12+, Git and a sibling checkout of
`multi-agent-system`. The setup downloads dependencies. Once installed, the
following browser tests need only loopback networking. No AWS account, Docker
daemon, GPU, DeepSeek key or Terraform binary is required.

```bash
IAC_ENGINE_MODE=embedded bash scripts/setup.sh
(cd frontend && npx playwright install chromium)
(cd frontend && npm run test:aws-local)
```

The embedded setup installs the engine in the test interpreter. The two checks
actually start separate HTTP processes for the backend and engine. Chromium
exercises authorization code + PKCE, refresh, logout, wrong callback state,
access-token validation, account isolation, a private S3 request in Vietnamese,
and ZIP contents and hashes. Cognito uses a local OIDC simulation and test
signing keys. The SageMaker SDK and documentation lookup are test doubles.
The second check uses a fixture model. Both disable Terraform deployment.
Use the separate release check below to opt into public documentation.

To exercise real PostgreSQL, set `IAC_TEST_POSTGRES_URL` to a disposable local
PostgreSQL 17 instance whose test role can create schemas, databases and roles.
The import and browser tests create disposable databases with separate runtime roles.
Run `make ci` with PostgreSQL 17 binaries to start two temporary clusters, or set
`IAC_TEST_RESTORE_URL` to a second disposable server for the restore test.
The browser flow in `scripts/postgres_flow.py` uses the HTTP engine, then checks
all twelve tables after a dump and restore. Use test credentials only. The suite skips those tests if the variable is unset.

```bash
uv pip install --python backend/.venv/bin/python --editable 'backend[postgres,cognito,sagemaker]'
PYTHON_DOTENV_DISABLED=1 IAC_LLM_PROVIDER=fixture IAC_DEPLOYMENT_ENABLED=0 \
  backend/.venv/bin/python -m unittest discover -s backend/tests -v
```

The ten-owner test uses a short concurrent burst and restarts the app with
the same local files. It does not measure sustained load or loss of a task volume.

## Browser release check

From `app/frontend`, run `npm run build && node --test tests/release.test.mjs`. Chromium submits a Vietnamese S3 request through the app to a separate HTTP engine. It compares the rendered Terraform with the downloaded ZIP, verifies artifact hashes and checks that AWS deployment is disabled. The default uses a fixture model, catalog validation and no MCP endpoints.

To exercise real Terraform validation, point `IAC_PROVIDER_MIRROR` and `IAC_PROVIDER_LOCKFILE` at an absolute local provider mirror and its matching lockfile. For the optional public AWS Knowledge MCP lookup, install the MCP extra in the test interpreter and set `IAC_TEST_AWS_DOCS=1`. Only public service names and a fixed search phrase are sent. The fixture requests documentation automatically. This test does not measure model tool selection.

```bash
IAC_TEST_VALIDATION=terraform IAC_TEST_AWS_DOCS=1 node --test tests/release.test.mjs
```

## Docker and PostgreSQL

```bash
python3 scripts/docker-stack.py build --wsl Ubuntu
python3 scripts/docker-stack.py up --wsl Ubuntu
python3 scripts/docker-stack.py test --wsl Ubuntu
```

This runs both Python suites in containers. PostgreSQL tests use a real database
and unique test schemas; the HTTP smoke flow exercises the app → separate engine
→ real MCP documentation → generated Terraform → actual Git diff, plus public AWS
pricing without AWS credentials. See [Docker and MCP](docker-and-mcp.md).

## Coverage map

| Area | Tests | Main assertions |
| --- | --- | --- |
| Conversation memory | `test_workflow_context.py`, `test_user_memory.py`, `test_memory_http.py`, `frontend/tests/memory.test.mjs` | Enterprise transcript, long-context/restart scope retention, profile ownership, explicit save/disable/clear, SDK headers and long composer |
| PostgreSQL | `backend/tests/test_postgres.py` | Parameter binding, cross-user ownership, concurrent idempotency/claims, real generation/Git and restart |
| MCP boundary | `backend/tests/test_integrations.py`, engine `test_knowledge.py` | Admin-only access, explicit account check, tool/command allowlists, safe failures, public-only queries and provenance |
| Public AWS prices | engine `test_public_pricing.py` | Decimal tiers, exact region/OS/type matching, ambiguous/unavailable rates stay unpriced, bounded decompression and cache |
| Themes and scrolling | `frontend/tests/theme.test.mjs` | System/dark/light persistence, EN/VI narrow/short layouts, tactile controls, font, explicit MCP identity and no root overscroll |
| Cached JWT verification | `backend/tests/test_jwt_auth.py` | Real RSA/ECDSA signatures; issuer/audience/expiry; key rotation and cooldown; concurrent polls; malformed/redirected discovery; legacy fallback; current admin role and subject consistency |
| Supabase identity adapter | `backend/tests/test_auth.py` | Disabled mode; publishable-key validation; remote identity verification; reject invalid, oversized and redirected responses; no privilege from user_metadata |
| Account access boundaries | `test_auth.py` | Cross-user history, cached-message replay, run adoption, resource/artifact access and Git source/diffs are rejected; admin endpoints enforced; substituted payload IDs cannot overwrite foreign rows |
| Account UI / official SDK | `frontend/tests/auth.test.mjs` | Registration and password confirmation; neutral recovery notice; password-login errors; PKCE recovery and update; Bearer headers on API and source/ZIP downloads; expired-session refresh and rotated-token persistence; rejected refresh clears the session; logout and backend 401 handling |
| Shared token roles / readiness | `backend/tests/test_readiness.py` | User/admin API distinction; maintenance write rejection and Retry-After; safe request ID; missing DB not recreated |
| Generated-code storage | `backend/tests/test_versions.py` | Actual Git commits/diffs, byte preservation, unchanged-tree deduplication, concurrent saves, per-conversation isolation, safe Git failure and generated-run APIs |
| Code-version UI | `frontend/tests/versions.test.mjs` | Automatic versions across two real generations; real region diff; English source/diff unchanged in VI; narrow layout |
| User-facing service states | `frontend/tests/states.test.mjs` | Not-ready, maintenance, gateway/timeout, access, rate-limit and server states; hidden upstream bodies; read-only recovery; editable draft/no replay; admin direct-link guard; standalone fallback |
| Bilingual UI | `states.test.mjs`, `versions.test.mjs`, `auth.test.mjs` | Language persistence, document lang, exact draft/code preservation, translated controls and mobile width |
| Navigation | `frontend/tests/navigation.test.mjs` | Search keyboard/focus; collapse persistence and peek without content shift; deep links/back/forward; mobile nested destinations and view-selector keys; output/history URLs and localized browser titles; mobile panel routes |
| Monitoring | `backend/tests/test_operations.py`, `frontend/tests/operations.test.mjs` | Real health/config distinctions, auth/timeout/redirect/size failures, concurrent dependency probes, stale refresh/recovery, sample layouts and server-managed connections |
| Main workflow | `frontend/tests/workflow.test.mjs` | Clarification and generation, chat drafts, pending answer plus advice, artifact loading races, checklist/resources, monthly scenario and ZIP download |
| Cost recovery and workload guidance | `frontend/tests/cost-recovery.test.mjs` | Price timeout leaves workspace connected and usage editable, retry reuses its key, partial-price disclosure, region/CPU/RAM explanations and unchanged answer values on narrow screens |
| Architecture | `frontend/tests/architecture.test.mjs` | Four fixture infrastructure cases; diagram, graph and source evidence; local draw.io preview |
| Output interactions | `frontend/tests/output-interactions.test.mjs` | Real SVG/PNG downloads and colored pixels, native PNG clipboard and denied-access fallback, zoom-independent exports, editable XML, hidden-tab rendering, reload geometry, retained drafts/scroll/canvas, stationary columns/labels across nine responsive widths, actual retained zoom/Fit and EN/VI light/dark layouts |
| Development proxy | `frontend/tests/dev-proxy.test.mjs` | Same-origin aliases, foreign-origin rejection, fallback token and preservation of browser session header |
| Assistant / LLM / engine | Other `backend/tests/test_*.py` | Model response contracts, bounded routing/repair, idempotency, turn ownership, app without engine, remote outages, separate databases, projects, cost context and evaluation assertions |
| Semantic understanding / topic scope | `backend/tests/test_understanding.py` | Source-checked facts and goal references, semantic interpretation dispatch, unrelated-topic denial even with AWS vocabulary, contextual follow-ups/restart, normalized generation evidence, quoted data and bounded failure; all with a mocked model |

Contextual clarification verification on 2026-12-02: 100 engine tests, 49 focused
Studio tests and nine browser tests passed (the seven workflow browser tests were
rerun serially after memory-pressure timeouts in parallel Chromium runs). New
engine tests exercise both website and generic clarification, actual context passed
to the model, preserved field/choice contracts and explicit fallback on invalid
model wording. Studio tests verify assistant-offered choices reach understanding
without becoming evidence of user facts. These tests use local mocked models and
fixtures; they do not establish the semantic quality of a live provider.

Browser tests exercise the built app with real local FastAPI services. Supabase UI
requests are intercepted at the SDK's HTTP boundary; backend auth tests use a real
local fake identity endpoint. Both avoid relying on a production Supabase project.
Architecture previews and operations screenshots are written under `.iac-agent/` and
are generated evidence, not source-controlled UI snapshots.

Cost/guidance verification on 2026-12-02: 97 engine tests, 27 focused Studio
tests (HTTP engine, tracing and understanding), two cost/guidance browser tests,
and seven existing workflow browser tests passed; the TypeScript/Vite build passed.
The source preview's existing Singapore t3.medium run was priced against public AWS
catalogs: 730 Linux instance-hours plus 20 GiB gp3 returned a partial USD 40.464
subtotal in 0.70 seconds cold and 0.075 seconds cached. IPv4, transfer, taxes and
other documented exclusions remain outside that subtotal. Chromium verified the
saved quote displayed with the workspace connected. Local Langfuse recorded
`tool.cost.estimate`, `pricing.calculate` and `pricing.public.lookup` observations
in trace `d2c70bec8b55761f83b532181951d25b`. No AWS resources were created.

## Verification boundaries

### Compare live model/workflow configurations

`scripts/compare-workflows.py` runs synthetic conversations in isolated databases
and writes per-turn evidence, parsed HCL, pass/fail assertions, latency, model-call
counts and API-reported token usage. It never loads saved workspace conversations
or applies Terraform. Models use the same token/time budgets; app and engine use
their own provider adapters. An explicit adapter translates engine provider errors
when the older embedded evaluator shares one provider across both components.

For an isolated optional LangGraph installation and comparison, run from `app/`:

```bash
uv pip install --python backend/.venv/bin/python --target /tmp/magi-langgraph-eval \
  -r ../multi-agent-system/requirements-langgraph.txt
PYTHONPATH=backend:../multi-agent-system:/tmp/magi-langgraph-eval \
  backend/.venv/bin/python scripts/compare-workflows.py --live \
  --config backend/.env.docker.json \
  --model deepseek-flash --model deepseek-v4-pro \
  --workflow python --workflow langgraph \
  --out .iac-agent/evaluations/new-comparison
```

The output directory must be new. Private configuration/keys and model hidden
reasoning are excluded from evidence. The script does not change runtime model or
workflow settings. A graph invocation counter confirms whether the actual engine
StateGraph ran; website generation bypasses it. Scope/advice tests passing are
separate from successful code generation and do not prove deployment capability.
One run per variant is a diagnostic sample, not a statistical model ranking.

`--thinking disabled` runs a separate non-thinking comparison. DeepSeek enables
thinking by default when both `thinking` and `reasoning_effort` are omitted;
the benchmark otherwise preserves that API default. See the
[DeepSeek request contract](https://api-docs.deepseek.com/api/create-chat-completion/).
Keep mode results separate from model/workflow results and retain the same cases
and budgets. API-reported token usage excludes unknown usage from timed-out calls;
it is not an invoiced-cost measurement.

Observed live comparison on 2026-12-02 (five synthetic scenarios, nine planned
turns, 45-second per-call timeout, 4096 max tokens):

| Model | Engine | Mode | Cases passed | Median executed turn |
| --- | --- | --- | --- | --- |
| DeepSeek Flash | Python | API default | 5/5 | 7.66 s |
| DeepSeek V4 Pro | Python | API default | 3/5 | 32.16 s |
| DeepSeek Flash | LangGraph | API default | 5/5 | 8.93 s |
| DeepSeek V4 Pro | LangGraph | API default | 4/5 | 39.21 s |
| DeepSeek Flash | Python | Thinking disabled | 4/5 | 3.91 s |
| DeepSeek V4 Pro | Python | Thinking disabled | 3/5 | 7.19 s |

Both non-thinking trials consumed a request to explain a pending region choice as
an answer. Default Pro trials encountered a timeout and/or an interpretation
fallback. The Flash/LangGraph variant actually invoked StateGraph twice; both
Flash engines passed the same assertions. Samples do not establish a framework
latency effect or stable model ranking, and advice still included unverified cost
superlatives. No default runtime setting was changed.

Raw reports and per-step evidence are under ignored
`.iac-agent/evaluations/model-workflows-20261202-v2/` and
`.iac-agent/evaluations/model-workflows-20261202-nonthinking/`. The first directory's
`analysis.json` records measurement caveats, including a benchmark transport-error
label issue in the default-mode timeout rows; those labels are not evidence of an
app-runtime orchestration bug. The runner was corrected before the non-thinking
trials. Its six focused evaluator regression tests passed.

A passing fixture suite establishes application behavior under the tested contracts.
It does not verify production Supabase delivery/redirect allowlists or provider email
policies, live telemetry ingestion/export delivery, CDN fallback routing, multi-host
storage, Terraform apply, model quality across all providers or complete AWS pricing.
Those checks require the corresponding configured integration and are separate from
this offline suite. No live model evaluation runs unless explicitly requested with
`--live`; see [assistant evaluation](assistant-orchestration.md).

Semantic scenarios marked `requires_model` are explicitly skipped with `MODEL_REQUIRED`
in fixture evaluations. A mocked-model test verifies the contract and tool boundary;
it does not establish that a real model interprets paraphrases or classifies topics
correctly. The live cases cover a behavior-only workload description, an unrelated
request containing AWS vocabulary, returning to the original goal and unrelated chat.
Run those cases only with a configured app/provider and explicit live-evaluation intent.

## Last verified run — 2026-12-02

- Frontend: all 67 browser/proxy checks passed on Node 22.23.5, including six
  output-interaction regressions. Actual PNG pixels, native clipboard contents,
  permission-denied recovery and editable XML downloads are checked in Chromium.
- The first four output-interaction checks also passed with independent HTTP app/engine
  processes. EN/VI light/dark cost screenshots at 390 and 1440px are under
  `.iac-agent/output-interactions/`; tested viewport widths span 320–1440px.
- Tab-switch geometry is sampled across animation frames in EN/VI at 320, 390,
  850, 851, 1050, 1051, 1250, 1251 and 1440px. Both columns, the tab strip and
  content viewport stay stationary; selecting a tab does not change label width.
  A separate test measures actual zoom, confirms it survives switching tabs,
  checks that Fit resets it and verifies resources remain inside the mobile canvas.
- Docker backend: 100 tests passed, including all five real PostgreSQL checks,
  eleven mocked-model interpretation/scope tests and explicit model-only scenario skipping.
- Docker engine: 95 tests passed, including diagram hierarchy/foreground ordering
  and configuration metadata as well as the existing source/reference checks.
- Docker smoke: PostgreSQL app → separate HTTP engine → Terraform/AWS Knowledge
  MCP → generated Terraform → persisted Git diff. Public S3 prices were retrieved;
  enterprise-scope preservation and anonymous-memory denial passed again.
- Production frontend build/TypeScript and whitespace checks passed. The local
  Docker stack retains separate app/engine storage and existing named data volumes.
- The semantic Context additions also passed ten focused memory/workflow browser
  checks and a new production build. The 14 offline conversation scenarios passed;
  two semantic scenarios were explicitly skipped because they require a real model.
  Automated tests use `fixture`; no model quality claim or paid inference/evaluation
  is included in this verification.
- Interactive app runtime configuration was subsequently connected to
  `deepseek:deepseek-flash` and verified through the read-only operations endpoint.
  Five focused runtime-configuration tests passed, including app-only settings,
  credential exclusion and restoring the fixture provider for automated tests.
  Prompt-based live verification has not been performed.

## Previous verified run — 2026-12-01

- Frontend: 61 browser/proxy checks passed on Node 22.23.5; includes Inter typography,
  press feedback, EN/VI dark/light/system themes, 320–1920px and short viewports, and
  regression coverage for the reported blank document area below Overview.
- Docker backend: 88 tests, including five real PostgreSQL tests.
- Docker engine: 95 tests, including public-price mapping and MCP trust boundaries.
- Real Docker smoke: PostgreSQL app → separate HTTP engine → Terraform and AWS
  Knowledge MCP → generated Terraform → persisted Git diff; real public S3 prices.
  The same smoke also preserves the enterprise goal across short turns, rejects a
  direct engine scope bypass and denies anonymous account memory.
- Fixture conversation evaluation: 14/14 scenarios, 29 steps, including the reported enterprise transcript.
- A real local public-price check matched EC2, EBS gp3 and S3 in Singapore without
  AWS credentials. Each line retains its official source URL and timestamps.
- AWS API MCP protocol initialized successfully; AWS account identity remains
  unverified because the test service has no AWS credentials.
- Production frontend build/TypeScript and source whitespace checks passed.
- Live user URL `http://127.0.0.1:5173/`: original enterprise goal retained across
  terse follow-ups; EN/VI Context dialog and dark mobile layout verified in Chromium.

The default browser suite uses fixture models and embedded engines. Docker tests
exercise a separate HTTP engine and real external public documentation/price data.
No live model evaluation, production Supabase project, email delivery, Terraform
apply or AWS resource changes are included in these results.

## Agent tracing checks (2026-12-02)

- Backend source suite: 114 tests, including real PostgreSQL integration.
- Engine: 95 tests. Browser observability navigation and responsive links: 11 tests.
- `test_tracing.py`: seven tracing checks, including actual-SDK cases, cover privacy, transport IDs, a complete
  parent tree across HTTP/workers, model usage, safe export failure and durable job
  correlation after restart. Model responses are controlled locally.
- The local full Langfuse v4 collector received 14 observations for a synthetic
  generation turn and four for advice in the same chat, via Observations API v2.
- The final correction for orphan parent IDs passed source tests and the stricter
  collector tree check through the isolated source backend/engine on 8090/8091.
  The final Docker image redeployment is pending WSL Service recovery.
- An actual loopback-only synthetic model HTTP call produced a generation span in
  the collector; stored input/output omitted the synthetic refresh secret and hidden
  reasoning. This does not claim a live external model evaluation.
- Chromium verified the real Langfuse login and saved trace deep links. The source
  preview's Observability screen exposes its actual recorded turn links.

See [tracing](tracing.md) for setup, credentials, data bounds and the guarded smoke
verifier. Receiving some spans does not establish a complete trace tree.
