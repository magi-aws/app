import { useState } from 'react';
import { useAuth } from './AuthProvider';
import { useI18n } from '../../lib/i18n';
import { Icon } from '../../components/Icon';

export function AccountControl({ onMemory }: { onMemory?: () => void }) {
  const { client, user, signOut } = useAuth();
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  if ((!client && !signOut) || !user) return null;
  const actions = <><strong>{t('Signed in as')}</strong><span>{user.email}</span>
      {onMemory && <button type="button" className="button secondary" onClick={onMemory}>{t('Saved memory')}</button>}
      {failed && <p role="alert">{t('Could not sign out. Please try again.')}</p>}
      <button className="button secondary" type="button" disabled={busy} onClick={async () => {
        setBusy(true); setFailed(false);
        const { error } = signOut ? await signOut().then(() => ({ error: false }), () => ({ error: true }))
          : await client!.auth.signOut({ scope: 'local' });
        if (error) { setFailed(true); setBusy(false); }
        else { try { localStorage.removeItem('iac-studio.runs.' + user.id); } catch { /* Session is already cleared. */ } }
      }}>{t(busy ? 'Signing out…' : 'Sign out')}</button></>;
  if (onMemory) return actions;
  return <details className="account-control"><summary aria-label={t('Account')} title={user.email}><Icon name="user" size={17} /></summary>
    <div className="account-menu">{actions}</div>
  </details>;
}
