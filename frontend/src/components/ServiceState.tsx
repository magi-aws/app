import { Component, useEffect, useState, type ErrorInfo, type ReactNode } from 'react';
import { ApiError } from '../lib/api';
import { Icon, type IconName } from './Icon';
import { useI18n } from '../lib/i18n';

export type FailureKind = 'conflict' | 'history' | 'connecting' | 'offline' | 'unavailable' | 'auth_unavailable' | 'auth_setup' | 'starting' | 'maintenance' | 'access' | 'forbidden' | 'limited' | 'timeout' | 'missing' | 'server' | 'render' | 'pricing';
export function failureKind(problem: unknown): FailureKind {
  if (problem instanceof ApiError) {
    if (problem.code === 'HISTORY_MISSING') return 'history';
    if (['STALE_CONVERSATION', 'TURN_IN_PROGRESS'].includes(problem.code)) return 'conflict';
    if (problem.code === 'COST_UNAVAILABLE') return 'pricing';
    if (problem.code === 'BROWSER_OFFLINE') return 'offline';
    if (problem.code === 'AUTH_CONFIG_INVALID') return 'auth_setup';
    if (problem.code === 'REQUEST_TIMEOUT' || problem.status === 504 || problem.status === 408) return 'timeout';
    if (problem.code === 'AUTH_CONFIG_UNAVAILABLE') return 'auth_unavailable';
    if (problem.code === 'MAINTENANCE_MODE') return 'maintenance';
    if (problem.code === 'BACKEND_NOT_READY') return 'starting';
    if (problem.status === 401) return 'access';
    if (problem.status === 403) return 'forbidden';
    if (problem.status === 429) return 'limited';
    if (problem.status === 404) return 'missing';
    if (problem.status === 0 || problem.status === 502 || problem.status === 503) return 'unavailable';
  }
  return 'server';
}

const copy: Record<FailureKind, { icon: IconName; title: string; description: string }> = {
  conflict: { icon: 'refresh', title: 'Another tab updated this conversation', description: 'Your draft is saved in this tab. Review the latest messages before sending.' },
  history: { icon: 'server', title: 'Code history is missing. Restore the matching backup.', description: '' },
  pricing: { icon: 'refresh', title: 'Price lookup unavailable', description: 'Price lookup is temporarily unavailable. Your saved infrastructure is still available; try calculating again.' },
  connecting: { icon: 'server', title: 'Connecting to MAGI', description: 'Checking the application service before loading your conversations.' },
  offline: { icon: 'cloud', title: 'You are offline', description: 'Check your internet connection. Your unsent message stays in this tab.' },
  unavailable: { icon: 'server', title: 'MAGI is temporarily unavailable', description: 'The application service cannot be reached right now. We will check the connection again shortly.' },
  auth_unavailable: { icon: 'shield', title: 'Sign-in service temporarily unavailable', description: 'The service that checks your sign-in could not be reached. Try again shortly; your saved workspace data is unchanged.' },
  auth_setup: { icon: 'shield', title: 'Sign-in setup needs attention', description: 'The sign-in service is not configured correctly. Ask your workspace administrator to check the authentication settings.' },
  starting: { icon: 'refresh', title: 'MAGI is getting ready', description: 'The service is running, but its data is not ready yet. Please wait while we check again.' },
  maintenance: { icon: 'compass', title: 'MAGI is under maintenance', description: 'Your draft stays in this tab while you wait.' },
  access: { icon: 'shield', title: 'Access could not be verified', description: 'Check access again. If this continues, contact your workspace administrator.' },
  forbidden: { icon: 'shield', title: 'Access is restricted', description: 'Your request is not allowed for this workspace. Contact your workspace administrator to check access.' },
  limited: { icon: 'activity', title: 'Too many requests', description: 'The service needs a short pause. Wait before trying this action again.' },
  timeout: { icon: 'refresh', title: 'The request took too long', description: 'The service did not respond in time. Check the latest state before submitting the action again.' },
  missing: { icon: 'search', title: 'This item is no longer available', description: 'It may have been removed or belong to another workspace. Choose another item or start a new conversation.' },
  server: { icon: 'help', title: 'We could not complete this request', description: 'An unexpected service error occurred. Retry when you are ready; your unsent message stays in this tab.' },
  render: { icon: 'help', title: 'This screen could not load', description: 'Reload the workspace to try again. Previously saved conversations can be reopened after reconnecting.' },
};

export function ServiceState({ problem, kind, variant = 'panel', onRetry, onSecondary, secondaryLabel = 'Quick guide', busy = false, retryAt = 0 }: {
  problem?: unknown; kind?: FailureKind; variant?: 'page' | 'panel' | 'banner'; onRetry?: () => void;
  onSecondary?: () => void; secondaryLabel?: string; busy?: boolean; retryAt?: number;
}) {
  const { t } = useI18n();
  const type = kind ?? failureKind(problem);
  const content = copy[type];
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!retryAt) return;
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [retryAt]);
  const seconds = Math.max(0, Math.ceil((retryAt - now) / 1000));
  const loading = type === 'connecting';
  const rateLimited = type === 'limited' && seconds > 0;
  return <section className={`service-state service-state-${variant} service-state-${type}`} role={loading ? 'status' : 'alert'} aria-busy={busy || loading}>
    <div className="service-state-symbol"><Icon name={content.icon} size={variant === 'banner' ? 20 : 28} /></div>
    <div className="service-state-copy"><span className="service-state-eyebrow">{t(loading ? 'APPLICATION SERVICE' : 'SERVICE NOTICE')}</span>
      {variant === 'page' ? <h1>{t(content.title)}</h1> : <h3>{t(content.title)}</h3>}
      <p>{t(content.description)}</p>
      {(seconds > 0 || busy) && <p className="service-state-retry" aria-live="off">{busy ? t('Checking connection…') : t('Next connection check in {{seconds}}s', { seconds })}</p>}
      {problem instanceof ApiError && (problem.requestId || problem.status > 0) && <details className="service-state-details"><summary>{t('Support details')}</summary>
        {problem.status > 0 && <span>{t('Response status')}{t(": HTTP ")}{problem.status}</span>}
        {problem.requestId && <span>{t('Reference')}: <code>{problem.requestId}</code></span>}
      </details>}
    </div>
    {!loading && <div className="service-state-actions">
      {onRetry && <button type="button" className="button primary" onClick={onRetry} disabled={busy || rateLimited}><Icon name="refresh" size={16} />
        {busy ? t('Checking…') : rateLimited ? t('Try again in {{seconds}}s', { seconds }) : t(type === 'access' || type === 'forbidden' ? 'Check access' : 'Try again')}</button>}
      {onSecondary && <button type="button" className="button secondary" onClick={onSecondary}>{t(secondaryLabel)}</button>}
    </div>}
    {loading && <div className="connection-skeleton" aria-hidden="true"><span /><span /><span /></div>}
  </section>;
}

export function LoadingState({ label = 'Loading workspace data…' }: { label?: string }) {
  const { t } = useI18n();
  return <div className="loading-state" role="status" aria-busy="true"><p>{t(label)}</p>
    <div className="data-skeleton" aria-hidden="true"><span /><span /><span /></div></div>;
}

class RenderBoundary extends Component<{ children: ReactNode; fallback: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(_error: Error, _info: ErrorInfo) { /* Raw exception details stay out of the user-facing screen. */ }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}
export function AppErrorBoundary({ children }: { children: ReactNode }) {
  return <RenderBoundary fallback={<main className="fatal-error"><ServiceState kind="render" variant="page" onRetry={() => window.location.reload()} /></main>}>{children}</RenderBoundary>;
}
