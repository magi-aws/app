# Docker, PostgreSQL and MCP

See [local stack verification](local-stack-verification.md) for the observed runtime,
chat session IDs, auth responsibilities and remaining end-to-end setup.
For the full local Langfuse stack and agent/model/MCP tracing, see [tracing](tracing.md).

Run from `app/` with Python 3.12+ and Docker Compose. The helper automatically uses
local Docker, or Docker in Ubuntu WSL when `wsl.exe` is available. Use `--wsl Ubuntu`
to select that daemon explicitly. It streams an allowlisted source archive, excluding
Git history, `.env*`, AWS credentials, virtual environments, caches and local databases.
Ubuntu receives a temporary build directory that is removed after the build.

```bash
python3 scripts/docker-stack.py build --wsl Ubuntu
python3 scripts/docker-stack.py up --wsl Ubuntu
python3 scripts/docker-stack.py test --wsl Ubuntu
python3 scripts/docker-stack.py ps --wsl Ubuntu
python3 scripts/docker-stack.py logs --wsl Ubuntu
python3 scripts/docker-stack.py down --wsl Ubuntu
```

The definitions live in `infra/docker/`. `down` preserves named data volumes. Do not
use `down -v` on data you want to keep. Open **http://127.0.0.1:8088/** for the complete
Docker workspace and **http://127.0.0.1:8089/** for administration. For Vite development, set `IAC_BACKEND_URL=http://127.0.0.1:8088` in
`frontend/.env.local`, then start/restart Vite; the UI remains at port 5173.

## Services and ownership

| Service | Host port | Responsibility / persistence |
| --- | --- | --- |
| app | 127.0.0.1:8088 | API and built frontend; generated-code Git repositories on `app-data` |
| admin | 127.0.0.1:8089 | Service status, activity metadata and connections |
| engine | Internal only | Generation runs, artifacts, project revisions and costs in schema `magi_engine` |
| postgres | 127.0.0.1:55434 | PostgreSQL 17, separate `magi_app` and `magi_engine` roles and schemas on `postgres-data` |
| terraform-mcp | 127.0.0.1:8765 | Official HashiCorp documentation MCP; only two documentation tools enabled |
| aws-api-mcp | 127.0.0.1:8766 | AWS API MCP transport in read-only mode; no credentials supplied by default |
| AWS Knowledge | Public HTTPS | Official AWS documentation MCP; no AWS account required |
| tests | No published port | Backend + engine suites and an actual HTTP/PostgreSQL/MCP/Git smoke flow |

The helper generates three passwords once in ignored `backend/.env.postgres.json`
(mode 600). Keep this file with the volume. The migration job runs before the engine.
For existing data see [cutover instructions](postgresql.md). The test stack disables
authentication and uses a fixed test token between services. Model output uses
the deterministic fixture provider and catalog validation; it is not a live-model or
Terraform CLI validation benchmark. Real MCP documentation calls require internet.
No Terraform apply or AWS resource modification is performed. The engine enables
`IAC_COST_PROVIDER=aws-public` for real, credential-free public price retrieval;
ordinary unit/browser tests keep pricing disabled or inject controlled responses.

## Interactive app model

The app backend's model configuration is independent of the engine. For interactive
semantic chat, create a private `backend/.env.docker.json` file, for example:

```json
{
  "IAC_LLM_PROVIDER": "deepseek",
  "IAC_MODEL_ID": "deepseek-flash",
  "DEEPSEEK_API_KEY": "set-your-key-locally",
  "IAC_MODEL_MAX_TOKENS": "4096"
}
```

Keep permissions at `0600`. This file is ignored by Git and excluded from the build
archive. `docker-stack.py up` reuses it when present; `--app-env <private-json-path>`
selects another explicit runtime file. Only allowlisted model settings are accepted.
An app-only Compose override is streamed to a private temporary directory on the
Docker host and removed after Compose completes. Secrets are not command arguments,
are not printed by the helper, and are not baked into the image. This keeps database,
authentication and engine configuration unchanged.

`docker-stack.py test` deliberately starts the fixture configuration first so an
automated smoke flow cannot inherit an interactive live provider. Run `up` again
after automated tests to restore the saved app provider. `--app-env` is not accepted
for build/test. Normal requests with a live provider are sent to that provider;
the fixture mode cannot provide general semantic understanding.

## PostgreSQL adapter

Install `backend[postgres]` and configure `IAC_CONVERSATION_DATABASE_URL` to select
PostgreSQL; omit it to retain SQLite. The database URL is server-only and never
returned to the browser. `assistant/postgres.py` keeps the conversation repository
contract, parameter binding, owner predicates, version checks and command replay.
Transactions use advisory locks scoped to a conversation or creation idempotency key,
so independent conversations can progress concurrently. Startup creates the two app
tables and index idempotently. Tests create unique schemas and drop only their own
schemas; they cover cross-user denial, concurrent creates/claims, metadata-only
activity, generation, Git history and application restart.

This does not migrate existing SQLite conversations or the engine database, and does
not enable PostgreSQL RLS. Back up PostgreSQL, engine data and Git together. Production
still needs a managed migration/deployment process, database TLS/credentials, durable
job execution, backups and an explicit database RLS policy if clients will access
Supabase tables directly. Supabase Auth remains independently optional.

## MCP generation and admin checks

Configure these **engine-side** variables and install `requirements-mcp.txt` for a
standalone engine; Docker installs the SDK through the backend MCP extra:

```dotenv
IAC_MCP_TERRAFORM_URL=http://127.0.0.1:8765/mcp
IAC_MCP_AWS_KNOWLEDGE_URL=https://knowledge-mcp.global.api.aws
IAC_MCP_AWS_API_URL=http://127.0.0.1:8766/mcp
```

Omitted endpoints are explicitly `not_configured`. A probe initializes an actual MCP
session and lists tools; an HTTP 200 alone does not count as connected. Terraform
lookup uses the same AWS provider version as generated source (currently 6.36.0).
Generation sends only catalog service names to documentation searches, never user
prompts, source or account credentials. Returned text is marked reference data;
existing frozen requirements, allowed design and output checks still control output.
`knowledge.json` records sources and lookup failures with the published artifacts.
A documentation outage is visible there and does not invalidate catalog-only output.

Administrators can open **Connections** in the admin app to inspect all three probes.
The app delegates over its existing embedded/HTTP engine port:

| App endpoint | Engine endpoint | Behavior |
| --- | --- | --- |
| `GET /api/v1/integrations/mcp` | `GET /api/v1/knowledge/status` | Probe configured MCP sessions |
| `GET /api/v1/integrations/mcp/aws-identity` | `GET /api/v1/knowledge/aws-identity` | Explicit, fixed `aws sts get-caller-identity` read |

Both app endpoints require the admin role. AWS identity is never checked merely by
opening Connections or generating code. The adapter rejects arbitrary tool names,
commands and extra arguments before transport. The identity result exposes only
Account, Arn and UserId; missing credentials produce an unverified state. Connected
transport does not mean a verified account. No resource inventory or arbitrary AWS
CLI execution is exposed by the app.

AWS credentials must be configured separately **inside the AWS API MCP service**,
using a dedicated read-only test profile or temporary STS credentials. A Compose
override can mount a profile directory already available on the Ubuntu Docker host,
read-only, and set `AWS_PROFILE` / `AWS_SHARED_CREDENTIALS_FILE` accordingly. The
helper does not copy workspace credentials or `.env` files into images. Do not put
AWS credentials in the frontend or Git. IAM permissions remain the account access
boundary even with the MCP read-only flag.

The AWS API MCP project currently carries a deprecation notice and recommends the
managed AWS MCP service for future deployments. This adapter implements the service
the workspace requested; review that upstream transition before production.

Primary references: [HashiCorp Terraform MCP](https://github.com/hashicorp/terraform-mcp-server),
[AWS Knowledge MCP](https://awslabs.github.io/mcp/servers/aws-knowledge-mcp-server),
[AWS API MCP](https://awslabs.github.io/mcp/servers/aws-api-mcp-server),
[Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk),
[Psycopg transactions](https://www.psycopg.org/psycopg3/docs/basic/transactions.html).
