import type { cognitoSession, Welcome } from './Cognito';
import { AuthForm } from './AuthForm';
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import type { Session, SupabaseClient, User } from '@supabase/supabase-js';
import { ApiError, setAccessToken } from '../../lib/api';
import { ServiceState } from '../../components/ServiceState';
import { WorkspaceLoading } from '../../components/WorkspaceLoading';

interface AuthState { client: SupabaseClient | null; user: Pick<User, 'id' | 'email'> | null; signOut?: () => Promise<void>; changePassword?: () => Promise<void>; }
type CognitoSession = { component: typeof import('./Cognito').Cognito; session: ReturnType<typeof cognitoSession> };
export const AuthContext = createContext<AuthState>({ client: null, user: null });
export const useAuth = () => useContext(AuthContext);
let initialization: Promise<SupabaseClient | CognitoSession | null> | undefined;
function initialize() {
  return initialization ??= (async () => {
    let response: Response;
    try {
      response = await fetch('/api/v1/auth/config', { cache: 'no-store', signal: AbortSignal.timeout(8000) });
    } catch (problem) {
      if (problem instanceof DOMException && problem.name === 'AbortError') throw problem;
      const code = problem instanceof DOMException && problem.name === 'TimeoutError' ? 'REQUEST_TIMEOUT'
        : !navigator.onLine ? 'BROWSER_OFFLINE' : 'AUTH_CONFIG_UNAVAILABLE';
      throw new ApiError(0, code, '');
    }
    if (!response.ok) {
      const retryAfter = Number(response.headers.get('Retry-After')) || 0;
      throw new ApiError(response.status, 'AUTH_CONFIG_UNAVAILABLE', '', Math.min(300, Math.max(0, retryAfter)));
    }
    const config = await response.json().catch(() => null);
    if (config?.provider === 'disabled') return null;
    if (config?.provider === 'cognito') {
      const { Cognito, cognitoSession } = await import('./Cognito');
      return { component: Cognito, session: cognitoSession(config) };
    }
    if (config?.provider !== 'supabase' || !config.url || !config.publishable_key) {
      throw new ApiError(500, 'AUTH_CONFIG_INVALID', '');
    }
    const { createClient } = await import('@supabase/supabase-js');
    return createClient(config.url, config.publishable_key, { auth: {
      flowType: 'pkce', persistSession: true, autoRefreshToken: true, detectSessionInUrl: true,
    } });
  })().catch((error) => { initialization = undefined; throw error; });
}

export function AuthProvider({ children, welcome }: { children: ReactNode; welcome?: Welcome }) {
  const [cognito, setCognito] = useState<CognitoSession | null>(null);
  const [client, setClient] = useState<SupabaseClient | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const [problem, setProblem] = useState<unknown>(null);
  const [retry, setRetry] = useState(0);
  const [recovery, setRecovery] = useState(false);
  const [expired, setExpired] = useState(false);
  const [callbackAttempt] = useState(() => {
    const url = new URL(window.location.href);
    return url.searchParams.has('code') || url.searchParams.has('error') || /(?:error|error_code)=/.test(url.hash);
  });
  const [invalidLink, setInvalidLink] = useState(false);
  useEffect(() => {
    let active = true;
    let unsubscribe: (() => void) | undefined;
    setProblem(null);
    void initialize().then(async (auth) => {
      if (!active) return;
      if (auth && 'component' in auth) { setCognito(auth); return; }
      setClient(auth);
      if (!auth) { setAccessToken(null); setSession(null); setReady(true); return; }
      const subscription = auth.auth.onAuthStateChange((event, value) => {
        if (!active) return;
        setAccessToken(value?.access_token ?? null);
        setSession(value);
        if (event === 'SIGNED_IN') setExpired(false);
        if (event === 'PASSWORD_RECOVERY') setRecovery(true);
        if (event === 'SIGNED_OUT') setRecovery(false);
      });
      unsubscribe = () => subscription.data.subscription.unsubscribe();
      const { data, error } = await auth.auth.getSession();
      if (!active) return;
      if (error && !callbackAttempt) throw error;
      if (callbackAttempt && !data.session) {
        setInvalidLink(true);
        const url = new URL(window.location.href);
        for (const key of ['code', 'error', 'error_description', 'error_code']) url.searchParams.delete(key);
        if (/(?:error|error_code)=/.test(url.hash)) url.hash = '';
        window.history.replaceState(window.history.state, '', url);
      }
      setAccessToken(data.session?.access_token ?? null);
      setSession(data.session);
      setReady(true);
    }).catch((error) => { if (active) setProblem(error); });
    return () => { active = false; unsubscribe?.(); };
  }, [retry]);
  useEffect(() => {
    if (!problem) return;
    if (problem instanceof ApiError && (problem.code === 'AUTH_CONFIG_INVALID'
      || problem.status >= 400 && problem.status < 500 && ![408, 429].includes(problem.status))) return;
    const delay = Math.max(5000, problem instanceof ApiError ? problem.retryAfter * 1000 : 0);
    const timer = window.setTimeout(() => setRetry((value) => value + 1), delay);
    return () => window.clearTimeout(timer);
  }, [problem]);
  useEffect(() => {
    if (!client) return;
    const invalid = () => {
      setExpired(true);
      setAccessToken(null);
      setSession(null);
      void client.auth.signOut({ scope: 'local' });
    };
    window.addEventListener('magi:session-invalid', invalid);
    return () => window.removeEventListener('magi:session-invalid', invalid);
  }, [client]);
  if (cognito) return <cognito.component auth={cognito.session} welcome={welcome}>{children}</cognito.component>;
  return <AuthContext.Provider value={{ client, user: session?.user ?? null }}>
    {problem ? <main className="auth-shell"><ServiceState variant="page" problem={problem} onRetry={() => setRetry((value) => value + 1)} /></main>
      : !ready ? <WorkspaceLoading chrome />
      : client && (!session || recovery) ? <AuthForm client={client} recovery={recovery} expired={expired} invalidLink={invalidLink}
        onRecovered={() => { setRecovery(false); setExpired(false); }} /> : children}
  </AuthContext.Provider>;
}

