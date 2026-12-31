import { useState } from 'react';
import { useAuth } from './AuthProvider';
import { useI18n } from '../../lib/i18n';
import { Icon } from '../../components/Icon';

export function useSignOut() {
  const { client, user, signOut } = useAuth();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  async function leave() {
    setBusy(true); setFailed(false);
    const { error } = signOut ? await signOut().then(() => ({ error: false }), () => ({ error: true }))
      : await client!.auth.signOut({ scope: 'local' });
    if (error) { setFailed(true); setBusy(false); }
    else { try { localStorage.removeItem('iac-studio.runs.' + user!.id); } catch { /* Session is already cleared. */ } }
  }
  return { available: !!user && !!(client || signOut), busy, failed, leave };
}

/** Small menu for the admin app. The workspace has a full account page. */
export function AccountControl() {
  const { user } = useAuth();
  const { t } = useI18n();
  const { available, busy, failed, leave } = useSignOut();
  if (!available) return null;
  return <details className="account-control"><summary aria-label={t('Account')} title={user!.email}><Icon name="user" size={17} /></summary>
    <div className="account-menu"><strong>{t('Signed in as')}</strong><span>{user!.email}</span>
      {failed && <p role="alert">{t('That did not work. Please try again.')}</p>}
      <button className="button secondary" type="button" disabled={busy} onClick={() => void leave()}>{t(busy ? 'Signing out…' : 'Sign out')}</button></div>
  </details>;
}
