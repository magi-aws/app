# Application documentation

Start with [system flows](system-flows.md) to see how the modules connect.

| Document | Contents |
| --- | --- |
| [Workspace and repository status](repository-overview.md) | Current package versions, checked-out commits, component boundaries and verification status across all three repositories |
| [Conversation and account memory](conversation-memory.md) | Durable goals, scope preservation, explicit user preferences and cross-session controls |
| [Code organization](code-organization.md) | Package boundaries and feature/module locations |
| [Docker, PostgreSQL and MCP](docker-and-mcp.md) | Ubuntu WSL stack, real database tests, documentation retrieval and AWS identity checks |
| [Supabase patterns applied](supabase-patterns.md) | Public references and concrete frontend/backend adaptations |
| [System flows](system-flows.md) | Boot, identity, chat, multi-agent generation, progress, outputs, versions, monitoring and recovery |
| [Optional Supabase Auth](auth.md) | Enable/disable configuration, login/register/reset/logout, roles and ownership |
| [Generated code versions](generated-code-versions.md) | Git storage adapter, automatic capture, source/diff APIs and future storage boundary |
| [UI behavior and service states](workspace-ui.md) | English/Vietnamese, navigation, responsive interaction and error states |
| [IaC inspector proposal](inspector-design.md) · [Interactive preview](inspector-preview.html) | Proposed diagram-to-source navigation and a local Terraform example for design review |
| [Tests and verification](testing.md) | Commands, test coverage and integrations that still require live verification |
| [Assistant orchestration](assistant-orchestration.md) | App/engine boundaries, routing, idempotency and scenario evaluation |

The app owns identity enforcement, conversations, the browser UI and generated-code
history. The optional engine owns generation runs, validation and canonical artifacts.
Engine design and operational limits are documented in the sibling
[multi-agent system](../../multi-agent-system/docs/architecture-v2.md),
[production readiness](../../multi-agent-system/docs/production-readiness.md) and
[monthly cost](../../multi-agent-system/docs/monthly-cost.md) documents.
