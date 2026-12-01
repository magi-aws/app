# Code organization

The two Python packages remain independently installable. The app depends on an
engine port, with disabled, HTTP and embedded adapters; only the embedded adapter
imports engine implementation modules. `web.py` composes the app and owns lifetimes.

| Location | Owns |
| --- | --- |
| `frontend/src/app/` | App coordinator, hash navigation, connection/run state and persisted theme |
| `frontend/src/features/memory/` | Visible conversation brief and explicit account-memory controls |
| `frontend/src/features/auth/` | Supabase session provider, account control and auth forms |
| `frontend/src/features/assistant/` | Composer, turns, user-visible progress and per-conversation drafts |
| `frontend/src/features/outputs/` | Architecture, inspection, generated source, Git diffs and cost views |
| `frontend/src/features/operations/` | Admin overview, monitoring layouts and actual MCP connections |
| `frontend/src/components/` | Shared icons, navigation chrome, dialogs, downloads and service states |
| `frontend/src/lib/`, `locales/` | Typed API boundary, translations and EN/VI UI copy |
| `frontend/src/styles/` | Theme tokens, base typography, component groups and responsive contracts |
| `backend/iac_studio/memory/` | Account-owned preferences, revision checking, optional retrieval and routes |
| `backend/iac_studio/identity/` | Trusted identity context, optional Supabase lookup and JWKS cache |
| `backend/iac_studio/assistant/` | Conversations, SQL repositories, routing, commands and tool boundary |
| `backend/iac_studio/engine/` | Engine protocol and disabled/HTTP/embedded adapters |
| `backend/iac_studio/versions/` | Git repository adapter, capture policy and version/diff routes |
| `backend/iac_studio/integrations/` | Admin-only MCP routes through the engine port |
| `backend/iac_studio/llm/` | App-level model contracts and provider adapters |
| `multi-agent-system/iac_agent/contracts.py` | Shared run limits, errors and snapshot shapes |
| `multi-agent-system/iac_agent/repository.py` | Transactional run persistence and idempotency |
| `multi-agent-system/iac_agent/service.py` | Run validation and bounded job scheduling; compatible public imports |
| `multi-agent-system/iac_agent/workflow.py` | Generation stages and validation/repair transitions |
| `multi-agent-system/iac_agent/knowledge/` | MCP client policy, public documentation retrieval and status routes |
| `infra/docker/`, `scripts/` | Test stack definitions and cross-WSL build/test helpers |

Keep IO behind adapters. Route handlers enforce transport/access rules and call a
service; repositories own SQL; output components receive typed data. Add UI strings
to `locales/vi.ts`; never translate user content, generated code, identifiers or Git
diffs. Credentials belong to server configuration, and internal model reasoning is
not part of user progress events. See [system flows](system-flows.md) for interactions
and [testing](testing.md) for checks at each boundary.
