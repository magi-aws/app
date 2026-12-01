# Application orchestration

The application owns the conversation. The existing multi-agent Terraform workflow
is a tool for generation, rather than the entry point for every user message.
The app has its own backend, composed in `iac_studio.web.create_web_app`.
The generation system is an optional integration, not the app's composition root.

```mermaid
flowchart TD
  UI[Chat and workspace] --> API[Conversation API]
  API --> CONVERSATION[AssistantService and SQLite conversation]
  CONVERSATION --> ROUTER[IntentRouter: policy and bounded model decision]
  ROUTER --> ADVICE[Explain or ask a clarification]
  ROUTER --> TOOLS[Application-owned tool boundary]
  TOOLS --> PORT[Engine capability port]
  PORT --> HTTP[HTTP adapter to independent system]
  PORT --> EMBEDDED[Optional in-process adapter]
  HTTP --> GENERATE[Run / project / cost engine API]
  EMBEDDED --> GENERATE
  GENERATE --> SYNC[Append actual child messages and results]
  SYNC --> CONVERSATION
```

## Module ownership

| Module in `backend/iac_studio/assistant/` | Responsibility |
| --- | --- |
| `routing.py` | Five allowed decisions, model JSON validation, bounded retry, fixture routing |
| `service.py` | Conversation use cases, contextual handoff, child-message synchronization |
| `tools.py` | Calls injected generation, inspection and cost services; no arbitrary commands |
| `repository.py` | SQLite transactions, optimistic versions, message ownership and replay |
| `routes.py` | HTTP submission adapter and Swagger request schemas |
| `evaluation.py` | Scenario runner, independent assertions and evidence reports |
| `cases.json` | Original regression conversations and expected results; included in the package |

Routes contain no SQL or model prompts. The app owns `http.py`, `contracts.py` and
its `llm/` adapters; importing and running it does not require `iac_agent`.
Only `engine/embedded.py`, the legacy embedded run-chat endpoint and the optional
scenario runner use the engine's Python internals. `engine/ports.py` defines the
capabilities used by the assistant. `engine/remote.py` calls public HTTP endpoints;
it never opens an engine database, loads its settings or starts its workers.

`IAC_ENGINE_MODE=disabled` is the default. HTTP mode uses `IAC_ENGINE_URL`, a separate
`IAC_ENGINE_TOKEN` and a bounded timeout. It sends no browser credentials or Origin
header upstream, follows no redirects and sanitizes upstream errors. Artifact URLs
returned to the browser always target the app; file requests are constructed from
validated IDs/names, never followed from an upstream URL. Commands retain their
idempotency keys and are sent once, with no automatic generation retry/fallback.

Conversations and last observed run context are stored by the app. The remote
system remains the source of runs, project revisions, costs and artifacts. When
unavailable, saved chat and cached run context remain readable with `engine_error`;
advice can continue, but engine actions return explicit errors. The browser retries
connection reads every five seconds without resubmitting work. Changing the engine
does not migrate old run IDs. In-process mode preserves the original shared-store
local setup. Terraform validation/repair remain engine responsibilities.

## Conversation behavior

Every new UI message uses the conversation API, including replies to generation
questions. `advise` explains or asks; `generate` creates a child run; `answer`
answers its current question; `inspect` reads Terraform; `cost` reads or explicitly
recalculates a saved scenario. A model can only select these actions. The backend
still verifies whether the selected tool can run in the current state.

An exact declared option can bypass the router model. Pasted HCL and monthly-cost
requests also have direct routes. Other messages use the configured model with
the last eight conversation messages, current question, requirements, answers,
generated source/checks, project reference and resolved attachments as context.
Only unused fields may be defaulted when a provider omits them: `task_request=null`
outside generation, and an empty `response` outside advice. Required task/answer
content, action names, field types and unknown fields are still checked. This avoids
repeating a valid advice call just because its unused null field was omitted.
The router makes at most two model attempts. Invalid decisions after that become
a clarification with `source=fallback` and a warning code; network/authentication
failures are reported as errors. A fallback never runs a guessed generation tool.

First-turn generation preserves the user's original request verbatim. A contextual
follow-up includes the actual user instruction and the router's resolved requirement.
This keeps the original intent and language available to the generator. The website
intake also distinguishes missing application information from the user's explicit
choice that they do not know the stack yet.
An explicitly excluded website-hosting requirement also cannot switch a private S3
task into the public EC2 website profile.

For example, `Tạo S3 private` starts a run asking for a region. `AWS region là gì?`
returns advice without consuming the question or modifying the answers. `Singapore`
then resumes that same run. Asking what `t3.micro` and `t3.small` mean works the same
way while the website size choice remains pending.

An explicit new Terraform package gets a new child run in the same conversation;
previous run IDs and artifacts remain stored. The workspace currently displays
the active package. An ambiguous request to add another resource should first ask
whether to edit the existing package or create a separate one. Existing legacy
run chats are adopted on their next message without losing old messages/results.

Advice can discuss a broader AWS design than the generator can implement. Current
generation still covers isolated VPC/EC2/private S3 and one public HTTP EC2 website
server with SSM and prepare/public-container delivery. ECS/ALB/RDS, multiple EC2,
SSH and general Terraform migrations are not made generatable by this routing
change. They receive design assistance and questions instead of a false success.
Generated code does not mean deployed infrastructure. Inspection is symbolic and
is not `terraform validate`; a partial inspection stays visible as partial.

Cost replies use the saved cost service result. Without pricing evidence there is
no numeric estimate. Advice does not claim it retrieved live AWS documentation.
Knowledge retrieval/MCP is a later adapter, not a capability implied by this slice.

## HTTP and persistence contracts

Studio `/docs` has an **Assistant** section. These routes inherit the existing API
token, origin and Host policies; the standalone core entry point retains its run API.

| Method and path | Body / result |
| --- | --- |
| `POST /api/v1/conversations` | `{text, context?: [], run_id?: existingRun}` → conversation snapshot |
| `GET /api/v1/conversations/{id}` | Snapshot, with synchronized child messages |
| `POST /api/v1/conversations/{id}/messages` | `{text, context: [], expected_version}` → updated snapshot |

`Idempotency-Key` is supported on both POST routes. Reuse with a different body is
409; replay does not repeat a completed model/tool action. A snapshot includes
`conversation_id`, `version`, `messages`, `busy`, `run`, `run_ids`, `project` and the
last twenty `routes`. A route records action/source, elapsed milliseconds, child ID
and any error/warning code. It is local diagnostic evidence, not full agent tracing.

`assistant_conversations` stores conversation state independently of a run.
`assistant_commands` stores request hashes and replay state. Existing core run,
project and cost tables remain the source of their own domain data. SQLite writers
claim a turn transactionally; another request cannot own that turn. No database
transaction stays open during a provider call. Versions reject stale writes.

Child status and appended child messages come from the same observed snapshot, so
the UI cannot stop polling at success before receiving the matching result. GET
synchronization never appends the same child-message range twice. Route results
are stored even when a model/tool reports failure; success is never inferred.

A turn has a three-minute lease. Expiry reports `TURN_INTERRUPTED` and directs the
user to a new conversation instead of polling forever or silently repeating an
external call. This is not durable job recovery or cancellation. A worker queue,
checkpoints and cross-service reconciliation are still needed for production.

## Scenario verification

The thirteen committed scenarios have twenty-five steps. Expectations are supplied
only to the grader, never to the router/model. They check:

| Conversation | Expected result |
| --- | --- |
| Compare EC2/ECS; beginner greeting | Advice, no Terraform run |
| Vague website server request | Ask about application, publish no files |
| Private S3 with versioning | Actual HCL has S3/public-access block/versioning; no EC2/VPC |
| Ask what a region means while choosing one | Keep answers and question; Singapore resumes same run |
| Six-turn website preparation | Explain sizes without choosing; t3.small/public HTTP/SSM HCL and explicit app-installation limitation |
| New independent package | New Tokyo run, both child IDs retained |
| Ambiguous resource addition | Clarify without replacing the existing run |
| Paste Terraform, then inspect it again | Persist and reuse the same symbolic project |
| Two EC2 with SSH | Design assistance; no unsupported generation attempt |
| Ask for apply | Explain supported actions; no execution |
| Ask for monthly cost before generation | Ask for source; no fabricated price |
| Ask what S3 is, then create 'that' in Tokyo | Resolve conversation context into an S3 run in Tokyo |

From `app/backend`:

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m iac_studio.assistant.evaluation \
  --out ../.iac-agent/evaluations/assistant-fixture.json
.venv/bin/python -m iac_studio.assistant.evaluation --live --env .env \
  --out ../.iac-agent/evaluations/assistant-live.json
```

Reports cannot overwrite existing output. `--case website-through-conversation`
selects one scenario. Each step saves its conversation and any generated files
next to the report. Reports count all model attempts and measured elapsed time;
they do not invent token usage or provider cost. AWS pricing calls are disabled in
this runner, and no AWS resource commands are executed.

The grader checks actual HCL resource types/attributes, regions, source literals,
question state, child identity/history and inspected project nodes. A workflow
`SUCCEEDED` flag alone does not pass a source assertion. Model fallbacks fail the
scenario rather than inflating its pass count. These are internal regressions,
not public benchmark scores, deployability proof or exhaustive semantic evaluation
of AWS advice. Browser tests exercise real HTTP, reload/resume and artifact flows.

Observed validation on 2026-11-30: 78 core Python tests, 24 Studio Python tests,
four browser workflows and two Vite proxy checks passed. Fixture and live DeepSeek
evaluations each passed all thirteen cases/twenty-five steps in their final runs.
The live run made 41 model calls. Reports and per-step source/conversation evidence
are saved locally under `app/.iac-agent/evaluations/` (ignored by Git).

Engine separation on 2026-12-01 adds independent app-model wire tests and HTTP
integration checks for different app/engine databases and tokens, app startup/chat
with engine imports prohibited, generation/clarification, attachments, pricing,
project revisions, downloads, service errors and restart during engine outage.
The browser fixture accepts `IAC_TEST_ENGINE_MODE=http` to start separate app and
engine processes and exercise the same UI contract. These checks use offline
providers, not live LLM/AWS calls.

Earlier live runs exposed omitted unused JSON fields, nested generation requests,
inferred unknown application details, negated website routing and ambiguous additions.
Those failures drove the parser feedback, independent intent checks and policy
regressions above. A single passing live run is not a reliability guarantee; keep
the failed reports and rerun this protocol when changing models/prompts or workloads.

## Remaining production work

The current shared provider and local token are single-user configuration. This
remaining scope does not add BYOK, object storage, generation-to-project revision
history, restore, durable jobs,
Langfuse spans or OTel/Prometheus instrumentation. Those are tracked separately in
[production readiness](../../multi-agent-system/docs/production-readiness.md).

## Identity, output versions and system behavior

The conversation service now sits behind the optional Supabase identity adapter and
account ownership policy. Completed generated source is captured through a replaceable
Git version-store adapter. Application readiness and admin dependency health are
separate from child-run progress. See [system flows](system-flows.md),
[Auth](auth.md), [code versions](generated-code-versions.md),
[workspace behavior](workspace-ui.md) and [tests](testing.md) for the full paths and
failure/recovery contracts.

## Durable conversation and account context

The router receives a durable user-sourced brief alongside its recent-message
window. Explicit account preferences are loaded separately and require identity;
they do not grant tool permissions. Multi-region goals remain design-only when
unsupported, and the engine independently rejects a direct single-region catalog
bypass. The composer preserves long replacement requirements in pending-question
mode. See [conversation and account memory](conversation-memory.md).

The 2026-12-01 fixture conversation evaluation now passes 14 scenarios / 29 steps,
including the enterprise request followed by terse replies. This verifies context
and scope preservation; it does not mean the enterprise Terraform was generated.
