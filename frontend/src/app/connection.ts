import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, getReadiness } from '../lib/api';

interface Connection { phase: 'checking' | 'ready' | 'failed'; problem: unknown; checking: boolean; hasConnected: boolean; retryAt: number; role: 'admin' | 'user' | null; }

/** Retry only read-only readiness checks; never replay user mutations. */
export function useBackendConnection() {
  const [state, setState] = useState<Connection>({ phase: 'checking', problem: null, checking: true, hasConnected: false, retryAt: 0, role: null });
  const [refresh, setRefresh] = useState(0);
  const notBefore = useRef(0);
  const retry = useCallback(() => { notBefore.current = 0; setRefresh((value) => value + 1); }, []);
  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    let attempts = 0;
    async function check() {
      const remaining = notBefore.current - Date.now();
      if (remaining === Infinity) return;
      if (remaining > 0) { timer = window.setTimeout(check, remaining); return; }
      setState((current) => ({ ...current, checking: true }));
      try {
        if (!navigator.onLine) throw new ApiError(0, 'BROWSER_OFFLINE', '');
        const readiness = await getReadiness(controller.signal);
        if (controller.signal.aborted) return;
        attempts = 0;
        setState({ phase: 'ready', problem: null, checking: false, hasConnected: true, retryAt: 0, role: readiness.role });
        timer = window.setTimeout(check, 30_000);
      } catch (problem) {
        if (controller.signal.aborted) return;
        const access = problem instanceof ApiError && [401, 403].includes(problem.status);
        const delay = Math.max(problem instanceof ApiError ? problem.retryAfter * 1000 : 0, Math.min(30_000, 5000 * 2 ** attempts++));
        notBefore.current = access ? Infinity : Date.now() + delay;
        setState((current) => ({ ...current, phase: 'failed', problem, checking: false, retryAt: access ? 0 : notBefore.current }));
        if (!access) timer = window.setTimeout(check, delay);
      }
    }
    void check();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [refresh]);
  useEffect(() => {
    const failure = (event: Event) => {
      const problem = (event as CustomEvent<ApiError>).detail;
      const access = [401, 403].includes(problem.status);
      notBefore.current = access ? Infinity : Date.now() + Math.max(5000, problem.retryAfter * 1000);
      setState((current) => ({ ...current, phase: 'failed', problem, checking: false, retryAt: access ? 0 : notBefore.current }));
      setRefresh((value) => value + 1);
    };
    const offline = () => failure(new CustomEvent('offline', { detail: new ApiError(0, 'BROWSER_OFFLINE', '') }));
    const resume = () => {
      if (document.visibilityState === 'visible' && (notBefore.current === Infinity || Date.now() >= notBefore.current)) retry();
    };
    window.addEventListener('focus', resume);
    document.addEventListener('visibilitychange', resume);
    window.addEventListener('magi:api-unavailable', failure);
    window.addEventListener('offline', offline);
    window.addEventListener('online', retry);
    return () => { window.removeEventListener('focus', resume); document.removeEventListener('visibilitychange', resume); window.removeEventListener('magi:api-unavailable', failure); window.removeEventListener('offline', offline); window.removeEventListener('online', retry); };
  }, [retry]);
  return { ...state, available: state.phase === 'ready', retry };
}
