export type Status = 'RECEIVED' | 'REQUIREMENTS' | 'WAITING_FOR_INPUT' | 'DESIGN' | 'GENERATING'
  | 'VALIDATING' | 'REPAIRING' | 'FINALIZING' | 'SUCCEEDED' | 'FAILED';

export interface RunState {
  run_id: string;
  run_version: number;
  status: Status;
}

export interface Question {
  id: string;
  prompt: string;
  reason: string;
  options: { label: string; value: string }[];
}

export interface Answer {
  question_id: string;
  value: string;
}

export interface Check {
  id: string;
  status: 'PASS' | 'FAIL' | 'SKIPPED' | 'UNKNOWN';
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

export type ChatMessage = { role: 'user'; text: string; context?: ContextRef[] } | (
  { role: 'assistant' } & (
    { kind: 'question'; question: Question }
    | { kind: 'error'; error: RunError }
    | { kind: 'result'; region: string | null; workloads: string[]; passed: number; required: number }
    | { kind: 'text'; text: string }
  )
);

interface Assumption {
  field: string;
  value: unknown;
  reason: string;
}

export interface Requirements {
  assumptions: Assumption[];
  dod?: { id: string; required: boolean }[];
  spec: {
    vpc_cidr?: string;
    subnet_cidrs?: string[];
    instance_type?: string;
  };
}

export interface Snapshot extends RunState {
  stage?: Status;
  question_set?: { id: string; questions: Question[] };
  requirements?: Requirements;
  assumptions?: Assumption[];
  report?: { checks: Check[]; profile: string };
  artifacts?: Record<string, string>;
  error?: RunError;
  messages?: ChatMessage[];
}

export interface GraphNode {
  id: string;
  parent: string;
  type: string;
}

export interface DiagramGraph {
  region: string;
  nodes: GraphNode[];
  edges?: { kind: string }[];
}

export interface ResourceDetails extends GraphNode {
  region: string;
  configuration: Record<string, unknown>;
  related: { label: string; addresses: string[] }[];
  bucket_settings?: { public_access_blocked: boolean | null; encryption: string | null; versioning: string };
}

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message);
  }
}

async function request(path: string, options?: RequestInit): Promise<Response> {
  const response = await fetch(path, { cache: 'no-store', ...options });
  if (response.ok) return response;
  const body = await response.json().catch(() => null) as { error?: RunError } | null;
  const error = body?.error;
  throw new ApiError(response.status, error?.code ?? 'HTTP_ERROR', error?.message ?? `The API returned HTTP ${response.status}.`);
}

async function post<T extends RunState = RunState>(path: string, body: object, key: string): Promise<T> {
  const response = await request(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
    body: JSON.stringify(body),
  });
  return response.json();
}

export function createRun(text: string, key: string) {
  return post('/api/v1/runs', { text }, key);
}

export function answerRun(run: Snapshot, questionSet: string, answers: Answer[], key: string) {
  return post(`/api/v1/runs/${run.run_id}/answers`, {
    question_set_id: questionSet,
    expected_run_version: run.run_version,
    answers,
  }, key);
}

export function askAboutRun(run: Snapshot, text: string, context: ContextRef[], key: string) {
  return post<Snapshot>(`/api/v1/runs/${run.run_id}/chat`, {
    text,
    context,
    expected_run_version: run.run_version,
  }, key);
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
