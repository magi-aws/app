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
| Account UI / official SDK | `frontend/tests/auth.test.mjs` | Registration and password confirmation; neutral recovery notice; password-login errors; PKCE recovery and update; Bearer headers on API and source/ZIP downloads; logout and expired-session handling |
| Shared token roles / readiness | `backend/tests/test_readiness.py` | User/admin API distinction; maintenance write rejection and Retry-After; safe request ID; missing DB not recreated |
| Generated-code storage | `backend/tests/test_versions.py` | Actual Git commits/diffs, byte preservation, unchanged-tree deduplication, concurrent saves, per-conversation isolation, safe Git failure and generated-run APIs |
| Code-version UI | `frontend/tests/versions.test.mjs` | Automatic versions across two real generations; real region diff; English source/diff unchanged in VI; narrow layout |
| User-facing service states | `frontend/tests/states.test.mjs` | Not-ready, maintenance, gateway/timeout, access, rate-limit and server states; hidden upstream bodies; read-only recovery; editable draft/no replay; admin direct-link guard; standalone fallback |
| Bilingual UI | `states.test.mjs`, `versions.test.mjs`, `auth.test.mjs` | Language persistence, document lang, exact draft/code preservation, translated controls and mobile width |
| Navigation | `frontend/tests/navigation.test.mjs` | Search keyboard/focus; collapse persistence and peek without content shift; deep links/back/forward; mobile nested destinations and view-selector keys; output/history URLs and localized browser titles; mobile panel routes |
| Monitoring | `backend/tests/test_operations.py`, `frontend/tests/operations.test.mjs` | Real health/config distinctions, auth/timeout/redirect/size failures, concurrent dependency probes, stale refresh/recovery, sample layouts and server-managed connections |
| Main workflow | `frontend/tests/workflow.test.mjs` | Clarification and generation, chat drafts, pending answer plus advice, artifact loading races, checklist/resources, monthly scenario and ZIP download |
| Architecture | `frontend/tests/architecture.test.mjs` | Four fixture infrastructure cases; diagram, graph and source evidence; local draw.io preview |
| Development proxy | `frontend/tests/dev-proxy.test.mjs` | Same-origin aliases, foreign-origin rejection, fallback token and preservation of browser session header |
| Assistant / LLM / engine | Other `backend/tests/test_*.py` | Model response contracts, bounded routing/repair, idempotency, turn ownership, app without engine, remote outages, separate databases, projects, cost context and evaluation assertions |

Browser tests exercise the built app with real local FastAPI services. Supabase UI
requests are intercepted at the SDK's HTTP boundary; backend auth tests use a real
local fake identity endpoint. Both avoid relying on a production Supabase project.
Architecture previews and operations screenshots are written under `.iac-agent/` and
are generated evidence, not source-controlled UI snapshots.

## Verification boundaries

A passing fixture suite establishes application behavior under the tested contracts.
It does not verify production Supabase delivery/redirect allowlists or provider email
policies, live telemetry ingestion/export delivery, CDN fallback routing, multi-host
storage, Terraform apply, model quality across all providers or complete AWS pricing.
Those checks require the corresponding configured integration and are separate from
this offline suite. No live model evaluation runs unless explicitly requested with
`--live`; see [assistant evaluation](assistant-orchestration.md).

## Last verified run — 2026-12-01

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
