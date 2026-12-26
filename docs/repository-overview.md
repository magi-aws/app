# Workspace and repository status

Reviewed on 2026-12-10. The workspace contains three independent Git repositories;
their commits and package versions must be tracked separately.

## Current source versions

| Repository | Declared version | Checkout reviewed | Purpose |
| --- | --- | --- | --- |
| `app` | `iac-studio 0.1.0`; frontend `0.1.0` | `main`, `ea6dc87` | Browser workspace, app API, identity, conversations and engine adapter |
| `multi-agent-system` | `iac-agent 0.1.0` | `main`, `17f00c5` | Generation engine, API/CLI, catalog workflow and project inspection |
| `infra` | No package version | `main`, `adbef67` | Optional local PostgreSQL, MCP and legacy Langfuse services |

No release tags are present in these checkouts. Package version `0.1.0` is the
declared software version, not proof that a release was published. The commit is
the exact source revision; refresh this table when checking out another revision.

## Component boundaries

- The app backend serves the UI/API and owns conversations, auth policy and the
  app's database. It can keep chat and AWS guidance available without the engine.
- `multi-agent-system` is an optional engine, called over HTTP or installed into
  the app's Python environment for embedded mode. HTTP mode keeps its run/artifact
  database separate from the app database.
- Engine generation currently supports its catalog workflow and a website-hosting
  profile. Project import and topology inspection create analysis revisions and
  draft exports; these do not run Terraform or inspect deployed AWS resources.
- `infra/` is optional. App and engine also have separate Compose files and can be
  run without the infra stack.

See [app README](../README.md), [engine README](../../multi-agent-system/README.md),
[engine development guide](../../multi-agent-system/docs/development.md), and
[infra README](../../infra/README.md) for configuration and operational detail.

## Runtime requirements

- Python `>=3.12` for the backend and engine.
- Node.js `>=22.12.0` as declared by `app/frontend/package.json`.
- App Docker Compose `v2.24+`; engine and infra use Docker Compose v2.
- Terraform validation uses AWS provider `6.36.0` and requires an operator-managed
  Terraform CLI, lockfile and provider mirror. The default catalog profile does not
  claim to run Terraform validation.

## Verification performed

| Check | Result on this checkout |
| --- | --- |
| App backend unittest suite | 169 passed; 6 PostgreSQL integration tests skipped because `IAC_TEST_POSTGRES_URL` is not set |
| Engine unittest suite | 117 passed |
| Engine fixture evaluation, `eval/smoke.json` | 12/12 behavior cases passed; not a deployability measure |
| Frontend `npm run build` | Passed |
| Frontend `npm run test:proxy` | 3/3 passed |
| Frontend `npm run test:ui` | Build passed, but 74 browser cases could not launch: Chromium needs system library `libnspr4.so`, missing in this environment; 3 non-browser cases passed |
| Engine Compose template parse | Passed with `.env.compose.example` |
| Relative Markdown links | No broken links found |

The machine has Python `3.13.5`, Node `20.19.2`, Docker `29.10.1` and Compose
`5.8.1`. Node is below the declared `22.12.0` minimum, so frontend results need a
repeat run on a supported Node version. Chromium was downloaded for the browser
suite, but its required Linux shared library is absent. PostgreSQL-backed tests also
need a dedicated test database. The full Docker stack was not started.

Checks used fixture providers and local services. No paid model calls, AWS resource
creation, Terraform plan or Terraform apply were performed.
