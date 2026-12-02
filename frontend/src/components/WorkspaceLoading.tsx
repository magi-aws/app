import { useI18n } from '../lib/i18n';

/** Reserve the workspace geometry while identity and readiness are checked. */
export function WorkspaceLoading({ chrome = false }: { chrome?: boolean }) {
  const { t } = useI18n();
  const workspace = <main className="workspace workspace-loading" aria-busy="true" aria-label={t('Loading workspace…')}>
    <span className="visually-hidden" role="status">{t('Loading workspace…')}</span>
    <div className="workspace-heading" aria-hidden="true"><div className="loading-lines"><span /><span /></div></div>
    <div className="mobile-panels loading-mobile-panels" aria-hidden="true"><span /></div>
    <div className="workspace-panels" aria-hidden="true">
      <div className="assistant"><div className="section-header loading-lines"><span /></div><div className="loading-lines loading-content"><span /><span /><span /></div></div>
      <div className="result"><div className="result-heading loading-lines"><span /></div><div className="loading-lines loading-content"><span /><span /><span /></div></div>
    </div>
  </main>;
  if (!chrome) return workspace;
  let collapsed = false;
  try { collapsed = localStorage.getItem('magi.sidebar.collapsed') === 'true'; } catch { /* Use the default shell width. */ }
  return <div className="layout workspace-loading-shell" data-sidebar-collapsed={collapsed}>
    <div className="sidebar" aria-hidden="true"><div className="loading-lines"><span /><span /><span /></div></div>
    <div className="shell"><div className="topbar" aria-hidden="true" />{workspace}</div>
  </div>;
}
