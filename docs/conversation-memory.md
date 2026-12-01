# Conversation context and account memory

The assistant now separates the current conversation's durable task brief from
explicit account preferences. The model itself does not acquire permanent memory:
the application stores user-sourced facts in SQL and supplies the relevant context
to each routing call. Internal chain-of-thought is neither requested nor stored.

## The reported failure

The enterprise request specified Singapore and Frankfurt, four VPCs per region,
EKS/Aurora/TGW and other services, modular Terraform, and recovery targets. Previously:

- The router saw only the last few messages and could lose the original request.
- Terse replies were interpreted without a durable active goal.
- The composer changed to a 1,000-character limit while a question was pending,
  silently cutting a pasted replacement requirement before it reached the API.
- An inspection response could list Terraform addresses without addressing proposed
  diagram corrections. A passing small-template checklist did not establish that
  the original enterprise scope had been delivered.

The composer now retains its 8,000-character request limit. A complete goal pasted
while a small task is waiting is treated as a requirement, not as a region answer.
The application keeps the original scope and does not authorize a supported
single-region substitute. An independent engine scope check also rejects explicit
multi-region/multi-VPC requests before either fixture or model intake.

## Two kinds of memory

| Kind | Stored data | Lifetime and retrieval |
| --- | --- | --- |
| Conversation brief | Verbatim active objective and source turn, regions, audience, explicit DR mode/network ranges/RTO/RPO, latest requested corrections, delivery mode and already asked planning questions | In the owned conversation payload; survives reload, process restart and a long chat |
| Account preferences | Preferred reply language, preferred regions, response detail and an explicitly saved project context | In `user_memory`, keyed by verified account ID; loaded freshly for that account on each turn when enabled |

The brief is rebuilt from user messages for older conversations that have no stored
brief. It is not inferred from assistant answers. The router receives the durable
brief plus a bounded recent-message window and current artifact evidence. The
verbatim original goal remains available when its source turn falls outside that
window. Structured decisions persist independently; the correction text window
contains the latest eight entries. Full message history remains in the conversation.
This is a bounded working-context implementation, not semantic search over every
historical detail or an unlimited-context promise.

For unsupported enterprise scope, fixture behavior supplies a design/module outline,
retains known regions and audience, asks targeted missing decisions, and avoids
repeating the initial intake question. Model decisions are checked too: they cannot
turn that goal into generation, a pending template answer or a misleading cost for
another scope. Explicitly starting a **new separate task** allows a supported package
without erasing the earlier messages. Merely saying “Singapore” or “build it” is not
permission to remove Frankfurt or the other services.

Requested route-table/ENI/S3-endpoint corrections are retained and acknowledged as
requested changes, not announced as implemented changes. Existing smaller artifacts
remain available with a scope-mismatch notice. Their passing checks describe that
run only, not the whole saved goal. Full enterprise Terraform generation and AWS
apply are still outside the current generator; RTO/RPO values remain unverified
design targets.

## User controls

Open **Context** in the Assistant header. **This conversation** shows the goal,
known decisions, corrections and work mode. It works in local mode as well.

**Saved for you** requires an authenticated account. A shared local API token or
anonymous administrator is not a personal identity, so it cannot create a profile
shared by all local visitors. With Supabase Auth enabled, the verified `sub` becomes
the owner. Even an administrator's memory API returns only that administrator's own
profile; the endpoint accepts no alternate user ID.

Users may save, edit, disable or clear preferences. Nothing is automatically promoted
from conversation history into account memory. **Use this goal in saved preferences**
copies the goal into an editable form; **Save preferences** is the actual write.
Current task requirements override saved defaults. Saved project context does not
silently become a new conversation's task: explicitly ask “Tiếp tục dự án đã lưu” or
“Continue my saved project” to resume it. A missing/disabled profile is not fabricated.

Disabling preserves the stored preferences but stops supplying them to the model.
Clearing removes their values and keeps a revisioned empty tombstone, so an old
browser cannot resurrect them with a stale save. Existing conversations and briefs
remain separate records. Deleting saved preferences does not erase old chats.

## Storage and API

`UserMemory` reuses the conversation adapter's connection boundary, so SQLite and
PostgreSQL share the same parameterized SQL and revision contract. Both create:

```sql
CREATE TABLE IF NOT EXISTS user_memory (
    owner_id TEXT PRIMARY KEY,
    version INTEGER NOT NULL,
    payload TEXT NOT NULL
);
```

| Endpoint | Behavior |
| --- | --- |
| `GET /api/v1/me/memory` | Current account's version, enabled flag and explicit preferences |
| `POST /api/v1/me/memory` | Save `{expected_version, enabled, preferences}` with compare-and-swap revision checking |
| `POST /api/v1/me/memory/clear` | Clear current values with `{expected_version}`; disable future retrieval |

Anonymous access returns `401 MEMORY_REQUIRES_ACCOUNT`. Unknown fields or invalid
values return `400 INVALID_MEMORY`; stale writes return `409 STALE_MEMORY`. Existing
credential detection also applies to saved project context. SQL ownership and scoped
transaction locks apply on reads/writes, including PostgreSQL. Profile storage
failures are reported explicitly; optional memory retrieval fails soft so ordinary
conversation context remains usable. No preference data is added to admin activity
metadata or passed to the separate engine as account authorization.

## Module flow

```mermaid
sequenceDiagram
  participant UI as Workspace
  participant App as Assistant service
  participant SQL as Conversation / memory repositories
  participant Router as Intent router
  participant Engine as Generation engine
  UI->>App: Message + expected version + idempotency key
  App->>SQL: Claim owned turn
  App->>SQL: Read current account preferences, if enabled
  App->>App: Update durable brief from user facts
  App->>Router: Current message + brief + recent context + preferences as data
  Router-->>App: Typed action
  alt Unsupported goal / scope conflict
    App-->>App: Continue design assistance; no reduced generation
  else Supported generation
    App->>Engine: Delegate supported requirement
    Engine->>Engine: Independent scope check, frozen requirements and validation
    Engine-->>App: Actual status / artifacts / error
  end
  App->>SQL: Finish turn: messages, brief, decisions and run references
  App-->>UI: Snapshot + brief + scope-mismatch status
```

Relevant code: `assistant/brief.py`, `assistant/routing.py`, `assistant/service.py`,
`memory/service.py`, `memory/routes.py`, `features/memory/MemoryDialog.tsx`, and the
engine's `scope.py`. See [code organization](code-organization.md),
[identity](auth.md) and [system flows](system-flows.md).

## Verification

Tests replay the reported requirements and terse follow-ups, a long conversation
beyond the recent context window, restart recovery, model-proposed scope reduction,
replacement goals pasted into pending questions, diagram correction requests,
explicit separate tasks, account isolation (including admins), concurrent profile
writes, clearing/stale saves, real HTTP identity, and PostgreSQL persistence.
Browser tests cover the 8,000-character composer, visible context after reload,
320px/dark layouts, explicit saves, SDK Authorization headers, restoration and clear.
The fixture conversation evaluation includes the full enterprise regression.
