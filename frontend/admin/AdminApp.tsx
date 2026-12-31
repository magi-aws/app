import { FeedbackInbox, Announcements } from './Support';
import { useEffect } from 'react';
import { useBackendConnection } from '../src/app/connection';
import { ThemePicker } from '../src/app/theme';
import { BrandMark } from '../src/components/BrandMark';
import { Icon } from '../src/components/Icon';
import { LoadingState, ServiceState } from '../src/components/ServiceState';
import { AccountControl } from '../src/features/auth/AccountControl';
import { useAuth } from '../src/features/auth/AuthProvider';
import { LanguagePicker, useI18n } from '../src/lib/i18n';
import { Dashboard } from './Dashboard';
import { adminViews, useAdminView } from './navigation';

/** Operators only. It has its own address, build and API, and never shows conversation content. */
export function AdminApp() {
  const { t } = useI18n();
  const { user } = useAuth();
  const connection = useBackendConnection();
  const [view, setView] = useAdminView();
  const title = t(adminViews.find((item) => item.id === view)!.label);
  useEffect(() => { document.title = `${t('MAGI Admin')} · ${title}`; }, [title, t]);
  const member = connection.role === 'user';

  return <div className="admin" data-connection={connection.phase}>
    <aside className="admin-sidebar">
      <div className="admin-brand"><BrandMark size={32} /><strong>MAGI</strong></div>
      <nav aria-label={t('Admin sections')}>{['Operations', 'Monitoring', 'Support'].map((group) => <div key={group} role="group" aria-label={t(group)}>
        <h2>{t(group)}</h2>
        {adminViews.filter((item) => item.group === group).map((item) => <button key={item.id} type="button" disabled={member}
          aria-current={view === item.id ? 'page' : undefined} onClick={() => setView(item.id)}><Icon name={item.icon} size={18} />{t(item.label)}</button>)}
      </div>)}</nav>
      {user && <p className="admin-identity"><Icon name="shield" size={17} /><span>{user.email}</span></p>}
    </aside>
    <div className="admin-shell">
      <header className="admin-topbar"><LanguagePicker /><ThemePicker /><AccountControl /></header>
      {!connection.hasConnected && connection.phase === 'failed' ? <main className="service-gate"><ServiceState variant="page" problem={connection.problem}
        busy={connection.checking} retryAt={connection.retryAt} onRetry={connection.retry} /></main>
        : !connection.hasConnected ? <main className="service-gate"><LoadingState label={t('Loading service status and activity…')} /></main>
          : member ? <main className="service-gate"><ServiceState kind="forbidden" variant="page" onRetry={connection.retry} /></main>
            : view === 'feedback' ? <FeedbackInbox />
            : view === 'notifications' ? <Announcements />
            : <Dashboard view={view} onView={setView} />}
    </div>
  </div>;
}
