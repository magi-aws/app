export type Status = 'RECEIVED' | 'REQUIREMENTS' | 'WAITING_FOR_INPUT' | 'DESIGN' | 'GENERATING'
  | 'WAITING_TERRAFORM' | 'VALIDATING' | 'REPAIRING' | 'FINALIZING' | 'SUCCEEDED' | 'FAILED' | 'READY';

export interface SystemHealth {
  status: 'healthy' | 'degraded';
  checked_at: string;
  checks: { id: string; name: string; status: 'up' | 'down' | 'not_configured' | 'unverified';
    detail: string; checked_at: string; latency_ms: number | null; error_code?: string }[];
}

export interface OperationsSnapshot {
  observed_at: string;
  health: SystemHealth;
  activity_error?: { code: string };
  app: { provider: string; storage: string };
  engine: { mode: 'disabled' | 'http' | 'embedded'; error: { code: string } | null; report: {
    provider: string; validation: string; workflow: string; storage: string; jobs: string;
    langfuse: { configured: boolean; coverage: string; delivery_verified: boolean };
    tracing?: { provider: 'disabled' | 'langfuse' | 'langsmith'; configured: boolean; coverage: string; delivery_verified: boolean };
    metrics: { configured: boolean };
  } | null };
  dashboards: { langfuse: string | null; metrics: string | null; logs: string | null; tracing?: string | null };
  summary: { conversations: number; decisions: number; errors: number; average_route_ms: number | null };
  events: { conversation_id: string; at: string; action: string; source: string; elapsed_ms: number;
    run_id?: string; trace_id?: string; error_code?: string; warning_code?: string }[];
}

export async function getOperations(signal: AbortSignal): Promise<OperationsSnapshot> {
  return (await request('/api/v1/operations', { signal: AbortSignal.any([signal, AbortSignal.timeout(10_000)]) })).json();
}

export async function getSystemStatus(signal: AbortSignal): Promise<SystemHealth> {
  return (await request('/api/v1/status', { signal: AbortSignal.any([signal, AbortSignal.timeout(10_000)]) })).json();
}

interface RunState {
  run_id: string;
  run_version: number;
  status: Status;
}

export interface Question {
  fields?: Question[];
  selected?: string[];
  confirmed?: boolean;
  inferred?: boolean;
  intro?: string;
  id: string;
  prompt: string;
  reason: string;
  grounds?: Ground[];
  options: { label: string; value: string; description?: string; recommended?: boolean; fallback?: boolean }[];
}

export interface Check {
  id: string;
  status: 'PASS' | 'FAIL' | 'SKIPPED' | 'UNKNOWN' | 'WARNING';
  required: boolean;
  description?: string;
  evidence?: { file?: string; terraform_address?: string; reason?: string };
}

export interface RunError {
  code: string;
  message?: string;
  retryable?: boolean;
}

export interface ContextRef {
  kind: 'resource' | 'terraform' | 'check';
  id: string;
}

export interface Thinking {
  goal: string; known: { text: string; assumed: boolean }[]; needs: { name: string; why: string }[];
  missing: string[]; options: { name: string; why: string; chosen: boolean }[];
}

export type ChatMessage = { role: 'user'; text: string; context?: ContextRef[];
  answers?: { field: string; question: string; ids: string[]; labels?: string[]; custom: string }[] } | (
  { role: 'assistant'; language?: 'en' | 'vi';
    thinking?: Thinking; overview?: string[]; why?: { need: string; label: string; reason: string; rejected: string[] } } & (
    { kind: 'question'; question: Question }
    | { kind: 'error'; error: RunError }
    | { kind: 'result'; choices?: string; region: string | null; workloads: string[]; passed: number; required: number }
    | { kind: 'text'; text: string }
  )
);

interface Assumption {
  field: string;
  value: unknown;
  reason: string;
}

export interface Requirements {
  profile?: string;
  assumptions: Assumption[];
  dod?: { id: string; required: boolean }[];
  spec: {
    vpc_cidr?: string;
    subnet_cidrs?: string[];
    instance_type?: string;
  };
}

export interface Activity { id: number; agent: 'Planner' | 'Writer' | 'Reviewer' | 'Draw'; kind: 'reason' | 'model' | 'tool' | 'code' | 'check' | 'draw';
  name: string; status: 'running' | 'done' | 'failed' | 'skipped'; at: number; ms?: number; data?: Record<string, number | string | boolean | null> }

export interface Snapshot extends RunState {
  activity?: Activity[];
  draft_source?: string;
  stage?: Status;
  question_set?: { id: string; questions: Question[] };
  requirements?: Requirements;
  assumptions?: Assumption[];
  report?: { checks: Check[]; profile: string; candidate_sha256?: string };
  artifacts?: Record<string, string>;
  error?: RunError;
  messages?: ChatMessage[];
}

export interface ProjectInspection {
  project_id: string;
  revision: number;
  nodes: string[];
  content_hash: string;
  parsed: boolean;
  artifacts: Record<string, string>;
}

export interface Survey { questions?: {field: string; ids: string[]; prompt: string; example?: string}[]; noun?: string; goal: string; history: string[]; next?: string; access?: string; link?: boolean; recovery?: string; region?: string; traffic?: string; missing?: string[]; fields?: string[]; defaults?: string[] }
export interface IntakeSnapshot {
  steps?: { survey?: Survey };
  runtime: 'langgraph'; native_checkpointer: boolean; persistence: string; path: string[];
  spec: { revision: number; sha256: string; goal: string; request: string; workload: string; profile: string | null;
    facts: { name: string; quote: string; source_turn: number }[]; assumptions: string[]; changed_fields: string[] };
  readiness: { question?: Question; status: string; branch: string; proposed_action: string; blocking_questions: string[];
    design_questions?: string[]; capability_gaps: string[]; checks: { field: string; status: string }[] };
}
export interface ConversationBrief {
  language?: 'en' | 'vi';
  intake?: IntakeSnapshot;
  objective?: string; objective_source?: 'conversation' | 'saved_preference';
  interpreted_request?: string; missing_information?: string[];
  mode?: 'design_only' | 'supported_generation'; regions?: string[]; unsupported?: string[];
  updates?: string[]; decisions?: Record<string, { value: string; source_turn: number }>;
}
export interface UserMemory {
  version: number; enabled: boolean;
  preferences: { preferred_language?: 'en' | 'vi'; preferred_regions?: string[];
    communication_style?: 'concise' | 'detailed'; project_context?: string };
}
export interface Ground { text: string; title: string; url: string }
export interface FormAnswer { field: string; ids: string[]; custom: string; chosen_by_magi: boolean }
export interface ConversationSnapshot {
  suggestions?: { group: string; labels?: Record<string, string>; label: string; id: string }[];
  card?: { llmops?: boolean; revision: number; services: string[]; defaults?: string[]; region: string; settings: string[]; reason: string; cloudformation: boolean; notice?: string; cost?: string; alerts?: string[]; why?: { need: string; picks: string[]; source: 'you' | 'guess' }[]; grounds?: Ground[]; editor?: Question[] };
  proposal?: { scope: string; reasons?: Record<string, string>; changes: Record<string, string | boolean | number>; version: number };
  intake?: IntakeSnapshot;
  brief?: ConversationBrief;
  output_scope_mismatch?: boolean;
  conversation_id: string;
  version: number;
  messages: ChatMessage[];
  busy: boolean;
  engine_error?: RunError | null;
  code_version_error?: RunError | null;
  run: Snapshot | null;
  run_ids: string[];
  project: ProjectInspection | null;
  routes: { action: string; source: string; run_id?: string; error_code?: string; warning_code?: string; elapsed_ms: number }[];
}

export async function renameConversation(id: string, title: string) {
  await request(`/api/v1/conversations/${id}/title`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title }),
  });
}

export async function deleteConversation(id: string) {
  await request(`/api/v1/conversations/${id}`, { method: 'DELETE' });
}

export async function getConversation(id: string, signal: AbortSignal): Promise<ConversationSnapshot> {
  return (await request(`/api/v1/conversations/${id}`, { signal })).json();
}

export async function createConversation(text: string, context: ContextRef[], key: string, runId?: string, answers?: FormAnswer[]): Promise<ConversationSnapshot> {
  return (await request('/api/v1/conversations', {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key, 'Accept-Language': document.documentElement.lang },
    body: JSON.stringify({ text, context, answers, ...(runId ? { run_id: runId } : {}) }),
  })).json();
}

export async function sendConversationMessage(current: ConversationSnapshot, text: string, context: ContextRef[], key: string, answers?: FormAnswer[]): Promise<ConversationSnapshot> {
  return (await request(`/api/v1/conversations/${current.conversation_id}/messages`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key, 'Accept-Language': current.brief?.language ?? document.documentElement.lang },
    body: JSON.stringify({ text, context, answers, expected_version: current.version }),
  })).json();
}

export interface MonthlyUsage {
  monthly_hours: number;
  operating_system: 'Linux' | 'Windows';
  root_disk_gb: number;
  s3_storage_gb: number;
  s3_put_requests: number;
  s3_get_requests: number;
}

export interface MonthlyCost {
  provider?: 'aws-calculator' | 'aws-public';
  status: 'NOT_ESTIMATED' | 'NOT_CONFIGURED' | 'UNAVAILABLE' | 'PARTIAL';
  currency: 'USD';
  monthly_subtotal: string | null;
  region: string | null;
  source_sha256: string;
  usage: MonthlyUsage;
  has_ec2: boolean;
  has_s3: boolean;
  /** False when every server's disk size is already set in the code. */
  root_disk_editable?: boolean;
  assumptions: string[];
  exclusions: string[];
  message?: string;
  estimated_at?: string;
  calculator_url: string;
  lines: { key: string; address: string; label: string; amount: number; unit: string;
    status?: 'PRICED' | 'UNPRICED'; monthly_cost?: string | null; reason?: string; price_source?: string; price_published_at?: string; price_fetched_at?: string }[];
}

export async function getMonthlyCost(runId: string, signal: AbortSignal): Promise<MonthlyCost> {
  return (await request(`/api/v1/runs/${runId}/cost`, { signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]) })).json();
}

export async function estimateMonthlyCost(runId: string, usage: MonthlyUsage, key: string, signal?: AbortSignal): Promise<MonthlyCost> {
  return (await request(`/api/v1/runs/${runId}/cost`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
    body: JSON.stringify({ usage }),
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(12000)]) : AbortSignal.timeout(12000),
  })).json();
}

export interface DeploymentSettings { enabled: boolean; approval_required: true; }
export type DeploymentStatus = 'PLANNING' | 'AWAITING_APPROVAL' | 'APPLYING' | 'APPLIED' | 'NO_CHANGES'
  | 'FAILED' | 'APPLY_FAILED' | 'EXPIRED' | 'RECONCILIATION_REQUIRED';
export interface DeploymentSnapshot {
  deployment_id: string;
  run_id: string;
  run_version: number;
  status: DeploymentStatus;
  expected_account_id: string;
  account_id?: string;
  region?: string;
  plan_sha256?: string;
  plan_expires_at?: string;
  actions?: { address: string; actions: string[] }[];
  action_counts?: { create: number; update: number; delete: number; replace: number; read: number };
  error?: { code: string; message: string };
}

export async function getDeploymentSettings(signal?: AbortSignal): Promise<DeploymentSettings> {
  const response = await request('/api/v1/integrations/deployments', {
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(8000)]) : AbortSignal.timeout(8000),
  });
  const value = await response.json();
  if (typeof value?.enabled !== 'boolean' || value?.approval_required !== true) throw new ApiError(502, 'INVALID_RESPONSE', '');
  return value;
}

export async function createDeployment(runId: string, expectedRunVersion: number, expectedAccountId: string,
  variables: Record<string, string>): Promise<DeploymentSnapshot> {
  return (await request(`/api/v1/runs/${runId}/deployments`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_run_version: expectedRunVersion, expected_account_id: expectedAccountId, variables }),
    signal: AbortSignal.timeout(15_000),
  })).json();
}

export async function getDeployment(id: string, signal: AbortSignal): Promise<DeploymentSnapshot> {
  return (await request(`/api/v1/deployments/${id}`, { signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]) })).json();
}

export async function approveDeployment(value: DeploymentSnapshot): Promise<DeploymentSnapshot> {
  if (!value.plan_sha256) throw new ApiError(400, 'PLAN_HASH_MISSING', '');
  return (await request(`/api/v1/deployments/${value.deployment_id}/apply`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_version: value.run_version, plan_sha256: value.plan_sha256, confirmation: 'APPLY' }),
    signal: AbortSignal.timeout(15_000),
  })).json();
}

export interface GraphNode {
  blueprint?: boolean;
  id: string;
  parent: string;
  type: string;
}

export interface DiagramGraph {
  access?: { paths: string[]; sources: string[]; danger: string[] };
  region: string;
  nodes: GraphNode[];
  edges?: { kind: string; cell?: string; access?: { role: string; actions: string[] } | null }[];
}

export interface SourceBlock {
  address: string; node: string; role: string;
  start_column: number; end_column: number; start_line: number; end_line: number; start_byte: number; end_byte: number;
  pointer?: string;
}

export interface IndexedSource {
  provider?: SourceBlock;
  path: string; sha256: string; blocks: SourceBlock[]; text: string;
}

export async function getIndexedSource(path: string, signal: AbortSignal): Promise<IndexedSource> {
  const [source, response] = await Promise.all([
    request(path, { signal }),
    request(path.split('/artifacts/')[0] + '/source-index', { signal }),
  ]);
  const index: Omit<IndexedSource, 'text'> = await response.json();
  const bytes = await source.arrayBuffer();
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  if (!path.endsWith('/' + index.path) || index.sha256 !== Array.from(digest, b => b.toString(16).padStart(2, '0')).join('')) {
    throw new ApiError(409, 'SOURCE_MISMATCH', 'Published source does not match the architecture.');
  }
  return { ...index, text: new TextDecoder().decode(bytes) };
}

export interface ResourceDetails extends GraphNode {
  source_blocks: (SourceBlock & { path: string; sha256: string })[];
  region: string;
  configuration: Record<string, unknown>;
  related: { label: string; addresses: string[] }[];
  children?: Record<string, Record<string, unknown>>;
  lookups?: Record<string, string>;
  bucket_settings?: { public_access_blocked: boolean | null; encryption: string | null; versioning: string };
}

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string, readonly retryAfter = 0, readonly requestId = '', readonly language?: 'en' | 'vi') {
    super(message);
  }
}

let accessToken: string | null = null;
export function setAccessToken(value: string | null) { accessToken = value; }

export async function request(path: string, options?: RequestInit): Promise<Response> {
  if (!path.startsWith('/api/v1/')) throw new ApiError(400, 'INVALID_ENDPOINT', '');
  let response: Response;
  const token = accessToken;
  const headers = new Headers(options?.headers);
  if (token) headers.set('Authorization', 'Bearer ' + token);
  try { response = await fetch(path, { cache: 'no-store', redirect: 'error', ...options, headers }); }
  catch (problem) {
    if (problem instanceof DOMException && problem.name === 'AbortError') throw problem;
    const timeout = problem instanceof DOMException && problem.name === 'TimeoutError';
    const priceTimeout = timeout && /\/cost$/.test(path);
    const error = new ApiError(0, priceTimeout ? 'COST_UNAVAILABLE' : timeout ? 'REQUEST_TIMEOUT' : 'NETWORK_UNAVAILABLE', '');
    if (path !== '/api/v1/ready' && !priceTimeout) window.dispatchEvent(new CustomEvent('magi:api-unavailable', { detail: error }));
    throw error;
  }
  if (response.ok) return response;
  const body = await response.json().catch(() => null) as { error?: RunError } | null;
  const error = body?.error;
  const retry = response.headers.get('Retry-After') ?? '';
  const retryAfter = Math.min(300, Math.max(0, /^\d+$/.test(retry) ? Number(retry) : (Date.parse(retry) - Date.now()) / 1000 || 0));
  const requestId = response.headers.get('X-Request-ID') ?? '';
  const language = response.headers.get('Content-Language');
  const failure = new ApiError(response.status, error?.code ?? 'HTTP_ERROR', error?.message ?? `The API returned HTTP ${response.status}.`, retryAfter,
    /^[a-zA-Z0-9_-]{1,80}$/.test(requestId) ? requestId : '', language === 'vi' || language === 'en' ? language : undefined);
  if (path !== '/api/v1/ready' && ([401, 403].includes(response.status) || response.status === 429 && failure.code !== 'FEEDBACK_LIMIT' || error?.code === 'MAINTENANCE_MODE'
      || response.status >= 502 && !/^(ENGINE|MODEL|COST|VERSION|HISTORY|SUPPORT)_/.test(failure.code))) {
    window.dispatchEvent(new CustomEvent('magi:api-unavailable', { detail: failure }));
  }
  if (response.status === 401 && token && token === accessToken) window.dispatchEvent(new Event('magi:session-invalid'));
  throw failure;
}

export async function getReadiness(signal: AbortSignal): Promise<{ status: 'ready'; engine_mode: string; role: 'admin' | 'user' }> {
  const response = await request('/api/v1/ready', { signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]) });
  const value = await response.json().catch(() => null);
  if (value?.status !== 'ready' || !['admin', 'user'].includes(value?.role)) throw new ApiError(502, 'INVALID_RESPONSE', '');
  return value;
}

export interface CodeVersion { commit: string; created_at: string; message: string; run_id: string; }
export interface CodeHistory { branch: string; storage: string; versions: CodeVersion[]; }
export async function getCodeHistory(conversationId: string, signal: AbortSignal): Promise<CodeHistory> {
  return (await request(`/api/v1/conversations/${conversationId}/versions`, { signal })).json();
}
export async function saveCodeVersion(conversationId: string, runId: string): Promise<{ version: CodeVersion; created: boolean }> {
  return (await request(`/api/v1/conversations/${conversationId}/versions`, { method: 'POST',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ expected_run_id: runId }) })).json();
}
export async function getCodeVersion(conversationId: string, commit: string, signal: AbortSignal): Promise<{ commit: string; files: Record<string, string> }> {
  return (await request(`/api/v1/conversations/${conversationId}/versions/${commit}`, { signal })).json();
}
export async function getCodeDiff(conversationId: string, base: string, target: string, signal: AbortSignal, cloud = false): Promise<{ diff: string }> {
  const query = new URLSearchParams({ target, ...(cloud ? { cloud: "true" } : {}), ...(base ? { base } : {}) });
  return (await request(`/api/v1/conversations/${conversationId}/versions/diff?${query}`, { signal })).json();
}

export async function getRun(id: string, signal: AbortSignal): Promise<Snapshot> {
  const response = await request(`/api/v1/runs/${id}`, { signal });
  return response.json();
}

export async function getGraph(path: string, signal: AbortSignal): Promise<DiagramGraph> {
  return (await request(path, { signal })).json();
}

export async function getResource(runId: string, address: string, signal: AbortSignal): Promise<ResourceDetails> {
  return (await request(`/api/v1/runs/${runId}/resources/${encodeURIComponent(address)}`, { signal })).json();
}

export async function getTerraform(path: string, signal: AbortSignal): Promise<string> {
  return (await request(path, { signal })).text();
}

export async function listConversations(signal: AbortSignal): Promise<import('../app/run-state').RunEntry[]> {
  const rows = new Map<string, import('../app/run-state').RunEntry>();
  let cursor = '';
  do {
    const path = '/api/v1/conversations' + (cursor ? '?cursor=' + encodeURIComponent(cursor) : '');
    const value = await (await request(path, { signal })).json();
    for (const row of value.conversations) rows.set(row.id, row);
    cursor = value.cursor;
  } while (cursor);
  return [...rows.values()];
}

export async function downloadArtifact(path: string) {
  const response = await request(path);
  const filename = path.split('/').at(-1)?.split('?')[0] ?? 'download';
  return { blob: await response.blob(), filename: /^[A-Za-z0-9_.-]{1,80}$/.test(filename) ? filename : 'download' };
}

export interface McpStatus {
  checked_at: string;
  checks: { id: string; configured: boolean; status: 'up' | 'down' | 'not_configured'; tool_count?: number; account_verified: boolean }[];
}
export async function getMcpStatus(signal: AbortSignal): Promise<McpStatus> {
  return (await request('/api/v1/integrations/mcp', { signal: AbortSignal.any([signal, AbortSignal.timeout(20_000)]) })).json();
}
export async function verifyAwsIdentity(): Promise<{ verified: true; identity: { Account: string } }> {
  return (await request('/api/v1/integrations/mcp/aws-identity', { signal: AbortSignal.timeout(20_000) })).json();
}

export async function getUserMemory(signal: AbortSignal): Promise<UserMemory> {
  return (await request('/api/v1/me/memory', { signal })).json();
}
export async function saveUserMemory(value: UserMemory): Promise<UserMemory> {
  return (await request('/api/v1/me/memory', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_version: value.version, enabled: value.enabled, preferences: value.preferences }) })).json();
}
export async function clearUserMemory(version: number): Promise<UserMemory> {
  return (await request('/api/v1/me/memory/clear', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_version: version }) })).json();
}

export async function getEditSchema<T>(runId: string): Promise<T> {
  return (await request(`/api/v1/runs/${runId}/edits`)).json();
}

export async function editRun<T>(runId: string, body: object): Promise<T> {
  return (await request(`/api/v1/runs/${runId}/edits`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })).json();
}
