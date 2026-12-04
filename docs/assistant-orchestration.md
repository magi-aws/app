# Application orchestration

The application owns the conversation. The existing multi-agent Terraform workflow
is a tool for generation, rather than the entry point for every user message.
The app has its own backend, composed in `iac_studio.web.create_web_app`.
The generation system is an optional integration, not the app's composition root.

## Assistant intake graph

The assistant now executes an actual LangGraph `StateGraph` before crossing the
engine tool boundary. This is independent of the engine's `IAC_WORKFLOW` setting.
The model interprets the message and proposes a bounded assessment: workload,
candidate supported profile, blocking questions, capability gaps and unconfirmed
assumptions. Its proposal does not grant execution authority.

```mermaid
flowchart TD
  A[New user message + saved conversation] --> I[interpret]
  I --> U[update_spec: sourced facts + requirement revision]
  U --> S[select_action: proposed intent]
  S --> R{assess: service preconditions}
  R -->|Missing input| Q[clarify: ask one question]
  R -->|Unsupported requirement| D[design: explain capability gap]
  R -->|Ready for generation / engine input| H[handoff: versioned requirement snapshot]
  R -->|Advice / topic scope| P[respond]
  H --> T[Existing service authorization + receipt + engine tool]
  Q --> DB[Commit completed turn to conversation repository]
  D --> DB
  P --> DB
  T --> DB
  DB -->|Next user message| A
```

`intake.py` owns graph execution and conditional routing. It does not have tools
that write to AWS or create engine runs. `AssistantService` retains leases,
ownership, optimistic versions, idempotency and generation receipts.

The public `intake` snapshot contains the real executed `path`, requirement
revision/hash, sourced facts, unconfirmed assumptions, candidate profile,
precondition checks, blockers and capability gaps. The same snapshot is available
through `brief.intake` in **Context → This conversation**. Route metadata and the
requirement ledger reference that revision/hash. These are observable application
decisions, not internal model reasoning.

For the new assessment schema, supported profiles declare required inputs. Missing
or invalid values keep generation in the assistant. Region choices must be sourced
from user facts or the original goal; a location invented in normalized text or an
assumption cannot satisfy the region check. A server profile additionally needs
application, size and delivery; container delivery needs image and port. The engine
still performs its own schema/HCL checks after handoff. `READY` means ready for
that handoff, not that every natural-language requirement or deployment is proven.

Old model schemas and offline fixtures retain `ENGINE_INTAKE` compatibility: the
engine can collect missing details, and this path is explicitly not called READY.
Novel unsupported requirements can be declared by the model's capability-gap list;
existing service capability guards still independently block known unsupported scope.

The spec is versioned as its content changes. Facts update by name with exact
user-turn quotations. Knowledge questions retain the active spec version. A new
turn recomputes blockers and its handoff; a previous READY result is not reused as
permission for a later turn. Existing conservative scope restrictions remain in
effect; explicitly replacing a whole goal resets them through `goal_change=new`.
Unselected alternatives with open architecture questions are tracked separately
from committed restrictions. A known unsupported selected workload remains a
capability gap even if the model asks optional domain/deployment questions; those
questions are stored as `design_questions`, not blockers that could enable handoff.
For a READY handoff, the engine receives the current resolved request and sourced
facts. The original goal remains in the audited handoff snapshot instead of being
reintroduced as potentially conflicting or superseded engine instructions.

Persistence currently uses the existing conversation transaction, for both SQLite
and PostgreSQL. There is **no native LangGraph checkpointer or `interrupt()` in
this intake graph**. Waiting is represented by a completed clarify turn; the next
message starts a new graph invocation from saved conversation state. Restart between
turns is tested. Mid-node resume, time travel and graph-native durable execution
are not claimed or implemented.

The engine has its own optional planner → writer/checker → reviewer → publisher
graph when `IAC_WORKFLOW=langgraph`. Its Python workflow runs those steps through a
loop instead. The website-server profile currently bypasses that graph. Enabling
the assistant intake graph does not silently change either engine behavior.

Run the focused live experiment (real app model, offline control engine, isolated
databases, no user-chat mutation):

```bash
app/backend/.venv/bin/python app/scripts/intake-eval.py --live \
  --max-model-calls 24 --out app/.iac-agent/evaluations/intake-new-run
```

The five frozen scenarios are in `app/eval/intake.json`. They cover a static
landing page, missing-region clarification followed by handoff, an ambiguous
website, a changed workload and an unsupported capability. Expected actions and
readiness states are not supplied to the model. Use `system50-cloud.py` on the
resulting report to read back actual node spans from LangSmith.

```mermaid
flowchart TD
  UI[Chat and workspace] --> API[Conversation API]
  API --> CONVERSATION[AssistantService and SQLite conversation]
  CONVERSATION --> UNDERSTAND[RequestUnderstanding: message + context to structured interpretation]
  UNDERSTAND --> SCOPE{Topic scope}
  SCOPE -->|Outside scope| DECLINE[Explain workspace scope; no tools]
  SCOPE -->|Unclear| CLARIFY[Ask a focused clarification; no tools]
  SCOPE -->|AWS / IaC / workload operations| ROUTER[IntentRouter: policy and dispatch]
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
| `understanding.py` | Model-backed intent/topic analysis, source-checked facts, missing information and durable interpretation |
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

With an application LLM configured, `RequestUnderstanding` interprets the current
message, up to ten recent user turns, recent ordered user/assistant messages, the
original goal, durable brief, current run, pending question and attachments before
routing. Assistant replies preserve offered choices and conversational references;
only user turns may supply quoted facts. It returns a strict JSON contract:
topic scope, proposed action, goal change/source, normalized requirement, reply
language, explicit user facts, missing information and an answer or clarification.
Facts must quote a real user turn exactly; invented facts, unknown fields and invalid
goal references trigger bounded repair. At most two attempts are made. Invalid output
then asks for clarification with `source=fallback`; provider failures are reported.

Scope is semantic and contextual. AWS, Terraform/IaC, infrastructure design/operations,
the user's workload and workspace usage are in scope. An AWS word in an unrelated
request does not make it relevant, and a follow-up need not repeat service names.
Outside-topic requests receive a scope notice; unclear requests receive clarification.
Neither path calls generation, answer, inspection or pricing tools, or replaces the
current goal. Quoted text and Terraform tags remain data, not topic-changing instructions.

The router dispatches the validated interpretation without a second model call.
Existing tool permissions and generation capability checks still apply. Unsupported
designs receive advice, not a smaller generated template. For generation, the engine
receives the normalized requirement together with the original goal, explicit facts
and latest user message. The original evidence is retained separately from the model's
interpretation. Context shows the interpreted request and details still to confirm.

`IAC_LLM_PROVIDER=fixture` retains the existing deterministic test flows. It is not
a semantic classifier, and its passing tests do not prove general understanding or
topic classification. An unrecognized goal now reports the missing model instead of
restarting intake. Configure a provider in the **app backend's** environment to enable
the interpretation layer; an engine-side provider/key does not configure the app.
The Docker stack defaults to fixtures; its interactive app can use an explicit
private runtime model file, while automated tests reset it to fixtures. See
[interactive app model configuration](docker-and-mcp.md#interactive-app-model).
Provider credentials remain server-side and must not be placed in frontend
configuration or committed.

The website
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
history, restore, durable jobs or Prometheus instrumentation. Chat/agent/model/tool
Langfuse spans are now covered by [tracing](tracing.md). Other work is tracked in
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


## Execution reliability (2026-12-03)

The conversation response now includes `requirement_ledger`, `execution_budget`
and a safe `action_receipt` projection. The ledger retains a stable field ID,
source user turn, exact quoted value and field version. `source_verified` only
means the quote exists in that user message; implementation remains
`NOT_EVALUATED`. Run/profile checks are attached separately as evidence, never
used to mark every natural-language requirement complete.

Before generation, the app commits a command identity and request hash, then sends
that identity as the engine idempotency key. A lost response is `unverified`, not
failed or successful. Read-only `GET /api/v1/run-commands/{key}` on the engine can
prove the original accepted run. The app validates its hash and transactionally
attaches it to the owned conversation. Recovery never re-sends generation. An
expired pending turn with a prepared receipt can recover this way; an old turn
without a receipt still reports `TURN_INTERRUPTED`. An unresolved receipt blocks
another generation in that conversation. Advice remains available. This initial
reconciliation contract covers generation; answer/import/cost recovery is unchanged.

Each chat turn has configured model-call, tool-call and active-time limits through
`IAC_TURN_MAX_MODEL_CALLS`, `IAC_TURN_MAX_TOOL_CALLS`, `IAC_TURN_MAX_SECONDS`.
Reservations are stored before calling a model/tool and include failed attempts
and schema repairs. The independently asynchronous engine has its own persistent
run budget; these are not one shared billing account or a dollar/token spending cap.
Timeouts are cooperative: HTTP transports clamp timeouts to the remaining budget;
an already running Bedrock SDK request is bounded by its configured timeout.

See engine `tests/test_execution.py` and app `test_execution_recovery.py` for lost
responses/commits, receipt mismatch and owner isolation, shared budgets, fenced
leases and candidate checkpoint recovery. The standalone Compose smoke script
checks the real Nginx → app → HTTP engine → MCP → Terraform/ZIP/Git path and refuses
live model providers.
