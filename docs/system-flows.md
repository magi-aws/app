# Module flows

## Components and data ownership

```mermaid
flowchart LR
  Browser[React workspace: EN / VI] -->|same-origin API + optional Bearer session| API[FastAPI application]
  Browser -->|login, register, recovery, refresh, logout| Auth[Supabase Auth: optional]
  API -->|live identity or public-key discovery| Auth
  API --> Memory[Account memory: explicit, account-scoped preferences]
  API --> Brief[Durable user-sourced conversation brief]
  API --> Conversations[Conversation repository: SQLite or PostgreSQL + owner_id]
  API --> Router[Assistant intent router + configured LLM]
  Router --> Tools[Application tool boundary]
  Tools --> Adapter[Engine port: disabled / HTTP / embedded]
  Adapter --> Engine[Multi-agent system]
  Engine --> Artifacts[Canonical runs, Terraform, diagrams, reports]
  API -->|successful run observed| Versions[VersionStore port]
  Versions --> Git[Local Git: one repository per conversation]
  API --> Health[Bounded dependency probes]
  Health --> Monitoring[Engine / Langfuse / metrics / logs]
```

Supabase Auth can be enabled independently of the engine and code storage. It does
not move conversation data to Supabase Database or generated artifacts to Supabase
Storage. Provider credentials, engine tokens and monitoring tokens remain in the
backend. Only the Supabase publishable/anon key is returned as browser configuration.

## Startup and identity

```mermaid
sequenceDiagram
  participant UI as Browser
  participant App as Application API
  participant Auth as Supabase Auth
  participant DB as Conversation database
  UI->>App: GET /api/v1/auth/config (public)
  alt Auth disabled
    App-->>UI: provider: disabled
  else Supabase enabled
    App-->>UI: provider, URL, publishable key
    UI->>Auth: Restore/refresh session or sign in
    Auth-->>UI: Access token + user
  end
  UI->>App: GET /api/v1/ready (+ session when enabled)
  opt Supabase enabled
    alt Remote mode, legacy HS256, or signed admin identity
      App->>Auth: GET /auth/v1/user (Bearer access token)
      Auth-->>App: Verified identity + current app_metadata
    else JWKS mode for asymmetric user JWT
      opt Public-key cache empty, expired, or unknown key
        App->>Auth: GET /auth/v1/.well-known/jwks.json
        Auth-->>App: Bounded public-key set
      end
      App->>App: Verify signature, issuer, audience, expiry and subject
    end
  end
  App->>DB: Read-only readiness check
  App-->>UI: ready + role + capabilities, or structured error
  UI->>App: GET /api/v1/conversations (account-scoped history)
```

Readiness checks application data, not generation capability. With the engine
`disabled`, the app remains ready for advice; generation returns a capability error.
Remote-mode Supabase outages fail protected requests closed with `503 AUTH_UNAVAILABLE`.
JWKS mode can verify ordinary users using unexpired cached public keys; expired key
caches and privileged live lookups fail closed during an outage.
It does not silently switch to development access. See [Auth](auth.md).

## Conversation, clarification and generation

```mermaid
sequenceDiagram
  participant UI as Workspace
  participant App as Assistant service
  participant DB as Conversation repository
  participant Engine as Engine adapter
  participant Git as VersionStore
  UI->>App: POST /conversations (text, Idempotency-Key)
  App->>DB: Create owned conversation + claim turn
  App->>DB: Load account preferences, if enabled
  App->>App: Update durable brief and enforce original scope
  App->>App: Route advice / generation / answer / inspection / cost
  App->>Engine: Delegate supported action
  Engine-->>App: Run ID / pending question / output
  App->>DB: Finish turn; save messages, run IDs and version
  App-->>UI: Conversation snapshot + public progress stage
  loop Active run, about once per second
    UI->>App: GET /conversations/{id}
    App->>Engine: Read current run
    App->>DB: Synchronize newly observed messages and run state
    opt Run succeeded
      App->>Git: Save allowed source bytes; deduplicate unchanged tree
    end
    App-->>UI: Current stage, question or completed artifacts
  end
  opt Requirements need clarification
    UI->>App: POST /conversations/{id}/messages (answer, expected_version, key)
    App->>Engine: Resume existing run
  end
```

The UI shows progress such as Requirements, Design, Terraform and Verification,
plus questions and results. It does not display private model chain-of-thought.
Admin activity records are routing metadata and durations, not a reasoning transcript.

Each mutation carries explicit user intent. The repository uses optimistic versions,
idempotency keys and a bounded turn lease. A timeout does not prove that a generation
failed to start. The UI checks current state and never automatically resubmits a
message, starts a run or recalculates a billable estimate. Drafts remain in memory
while navigating or after an ordinary service failure; reload/logout clears them.

## Outputs, code versions and cost

Architecture, source, checks, resources and downloads are read through the application
API, including when the engine runs remotely. The browser never needs an engine token.
In Supabase mode, the API verifies ownership before accessing a conversation, run,
project, artifact or Git version. Admins have diagnostic access across accounts.

A successful run is versioned when the assistant first synchronizes it. This is an
application read/synchronization hook, not an engine event consumer: a run that finishes
while no client is polling is captured when the conversation is next opened. Failed
Git capture preserves completed generation outputs and can be retried explicitly with
**Save current version**. See [code versions](generated-code-versions.md).

Monthly cost first loads the run's usage scenario. Calculation happens only after an
explicit request and requires the engine's AWS pricing integration. Missing credentials
produce a configuration state; the UI never supplies invented prices. Existing cost
and Terraform validation limitations remain in the engine documentation.

## Admin health and telemetry

```mermaid
flowchart TD
  Admin[Admin opens Observability] --> Operations[GET /api/v1/operations]
  Operations --> Local[Application + conversation database + saved activity metadata]
  Operations --> Parallel[Concurrent bounded health probes]
  Parallel --> Engine[HTTP engine observability or embedded report]
  Parallel --> Services[Explicit Langfuse / metrics / logs health URLs]
  Operations --> Snapshot[Safe health/configuration snapshot]
  Snapshot --> UI[Overview + Connections]
  UI -->|30 seconds while visible or manual refresh| Refresh[GET /api/v1/status]
  Refresh --> Parallel
  Refresh -->|failure| Stale[Keep previous results; mark stale]
```

`/healthz` is public liveness; `/api/v1/ready` is authenticated app readiness;
`/api/v1/status` and `/api/v1/operations` require admin. Each remote probe has a
three-second timeout, rejects redirects and avoids returning upstream bodies or tokens.
Engine status responses are limited to 64 KiB. Configuration alone does not prove
telemetry delivery or model availability; status checks do not make billable model calls.
Traces, metric charts and log exploration currently offer explicitly labelled sample
layouts. They are not live telemetry ingestion. Connections are read-only server
configuration rather than credential forms.

## Failures and recovery

| Failure | UI behavior | Recovery |
| --- | --- | --- |
| Backend unreachable before boot | Standalone connection screen | Retry read-only configuration/readiness |
| Conversation database not ready | Getting-ready screen | Bounded readiness retry, no database recreation by probe |
| Browser offline / backend outage after boot | Connection banner, editable draft, Send disabled | Readiness retry/online event; no mutation replay |
| Maintenance | Maintenance screen/banner | Read retry after server's delay; writes blocked by backend |
| Session invalid | Sign-in screen in Supabase mode | Explicit sign-in; failed action is not replayed |
| Forbidden admin view | Restricted view | Return to workspace; API also rejects request |
| Rate limit / timeout / unexpected error | Specific service state with safe support reference | Explicit retry; honor rate-limit delay |
| Missing conversation/artifact | Missing-item state | Choose another item or start a conversation |
| Artifact fetch failure | Error in the affected output panel | Retry that read only |
| Engine offline | Saved messages + last observed run, connection notice | Reconnect engine, reopen/read current state |
| Git unavailable | Generation outputs remain usable; version save error | Restore Git/storage, explicitly save again |
| React render failure | Application error boundary | Explicit page reload |
| Hosting origin unavailable | `frontend/public/unavailable.html` | Hosting/CDN must be configured to serve this static fallback |

Changing an engine mode, storage adapter or auth mode does not migrate existing data.
See the module documents for persistence and deployment boundaries, and
[tests](testing.md) for executable coverage of these flows.

## MCP references and explicit AWS verification

```mermaid
sequenceDiagram
  participant Admin as Administrator
  participant App as App API
  participant Engine as Engine adapter / workflow
  participant Docs as Terraform + AWS Knowledge MCP
  participant AWS as AWS API MCP
  Engine->>Docs: Search public catalog service names (provider version pinned)
  Docs-->>Engine: Untrusted reference text or bounded failure code
  Engine->>Engine: Generate and validate against frozen requirements
  Engine-->>App: Artifacts + knowledge.json provenance
  Admin->>App: Open Connections: admin-only status
  App->>Engine: Probe configured MCP sessions
  Engine-->>App: Connected / unavailable / not configured
  opt Admin explicitly selects Verify AWS identity
    App->>Engine: Fixed identity check
    Engine->>AWS: aws sts get-caller-identity
    AWS-->>App: Verified identity or unverified error
  end
```

The app PostgreSQL adapter stores conversations/commands only. Engine canonical
artifacts and jobs retain their separate SQLite boundary; generated source versions
remain in Git. See [Docker and MCP](docker-and-mcp.md) and
[code organization](code-organization.md).

Conversation goals now remain outside the bounded recent-message window. Personal
preferences are stored separately and require a verified account; see
[conversation and account memory](conversation-memory.md).
