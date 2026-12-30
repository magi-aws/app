import { useEffect, useState } from 'react';
import { ApiError, getRun, getConversation, type ConversationSnapshot, type Snapshot, type Status } from '../lib/api';
import { errorCopy } from '../lib/copy';

export const STORAGE_KEY = 'iac-studio.runs';

export interface RunEntry {
  id: string;
  prompt: string;
  status: Status;
  kind?: 'run' | 'conversation';
  title?: string;
  updated_at?: string;
}

export function useConversation(id: string | null) {
  const [value, setValue] = useState<ConversationSnapshot | null>(null);
  const [failure, setFailure] = useState<{ id: string; message: string; problem: unknown } | null>(null);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();
    let timer: number | undefined;
    async function load() {
      try {
        const current = await getConversation(id!, controller.signal);
        if (controller.signal.aborted) return;
        setValue(current);
        setFailure(null);
        if (current.engine_error?.code === 'ENGINE_UNAVAILABLE') timer = window.setTimeout(load, 5000);
        else if (current.busy || (current.run && isRunning(current.run.status))) timer = window.setTimeout(load, 1000);
      } catch (problem) {
        if (!controller.signal.aborted) {
          if (problem instanceof ApiError && problem.status === 404) setValue(null);
          setFailure({ id: id!, message: errorMessage(problem), problem });
        }
      }
    }
    void load();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [id, refresh]);
  return { conversation: value?.conversation_id === id ? value : null,
    error: failure?.id === id ? failure.message : null,
    problem: failure?.id === id ? failure.problem : null,
    accept: setValue, reload: () => setRefresh((current) => current + 1) };
}

export interface History {
  active: string | null;
  runs: RunEntry[];
}

const runId = /^[a-f0-9]{32}$/;
const currentStatuses = new Set<Status>([
  'RECEIVED', 'REQUIREMENTS', 'DESIGN', 'GENERATING', 'WAITING_TERRAFORM', 'VALIDATING', 'REPAIRING', 'FINALIZING',
]);

export function isRunning(status: Status) {
  return currentStatuses.has(status);
}

export function readHistory(key = STORAGE_KEY): History {
  try {
    const saved = JSON.parse(localStorage.getItem(key) ?? 'null');
    const runs = Array.isArray(saved?.runs) ? saved.runs.filter((entry: RunEntry) =>
      entry && typeof entry.id === 'string' && runId.test(entry.id) && typeof entry.prompt === 'string',
    ).slice(0, 20) : [];
    const active = runs.some((entry: RunEntry) => entry.id === saved?.active) ? saved.active : null;
    return { active, runs };
  } catch {
    return { active: null, runs: [] };
  }
}

export function errorMessage(error: unknown) {
  return error instanceof ApiError ? errorCopy(error) : 'Could not reach the API. Please try again.';
}

export function useRun(id: string | null) {
  const [run, setRun] = useState<Snapshot | null>(null);
  const [failure, setFailure] = useState<{ id: string; message: string; problem: unknown } | null>(null);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();
    let timer: number | undefined;
    async function load() {
      if (!id) return;
      try {
        const snapshot = await getRun(id, controller.signal);
        if (controller.signal.aborted) return;
        setRun(snapshot);
        setFailure(null);
        if (isRunning(snapshot.status)) timer = window.setTimeout(load, 2000);
      } catch (error) {
        if (!controller.signal.aborted) setFailure({ id, message: errorMessage(error), problem: error });
      }
    }
    void load();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [id, refresh]);

  return {
    snapshot: run?.run_id === id ? run : null,
    error: failure?.id === id ? failure.message : null,
    problem: failure?.id === id ? failure.problem : null,
    reload: () => {
      setFailure(null);
      setRefresh((count) => count + 1);
    },
    accept: (state: Snapshot) => {
      setRun(state);
      setFailure(null);
      setRefresh((count) => count + 1);
    },
  };
}
