import { useRef, useState } from 'react';
import { ThemePicker } from '../../app/theme';
import { Icon } from '../../components/Icon';
import { deleteConversation } from '../../lib/api';
import { LanguagePicker, useI18n } from '../../lib/i18n';
import { useSignOut } from './AccountControl';
import { useAuth } from './AuthProvider';

export function AccountPage({ chats, onBack, onHelp, onMemory, onDeleted }: {
  chats: string[]; onBack: () => void; onHelp: () => void; onMemory: () => void; onDeleted: (ids: string[]) => void;
}) {
  const { user, changePassword } = useAuth();
  const { t } = useI18n();
  const { busy, failed, leave } = useSignOut();
  const [notice, setNotice] = useState('');
  const [deleting, setDeleting] = useState(false);
  const confirm = useRef<HTMLDialogElement>(null);
  async function removeAll() {
    setDeleting(true); setNotice('');
    const removed: string[] = [];
    for (const id of chats) {
      try { await deleteConversation(id); removed.push(id); } catch { /* A running chat stays; the notice says so. */ }
    }
    onDeleted(removed);
    setNotice(removed.length === chats.length ? 'All your chats were deleted.' : 'Some chats could not be deleted. Wait for them to finish, then try again.');
    setDeleting(false);
  }
  return <main className="account-page" aria-labelledby="account-title">
    <button type="button" className="account-back" onClick={onBack}><Icon name="arrow" size={16} />{t('Back to chat')}</button>
    <header>{user && <span className="profile-initial" aria-hidden="true">{(user.email ?? '?')[0].toUpperCase()}</span>}
      <div><h1 id="account-title">{t(user ? 'Your account' : 'Settings')}</h1>{user && <p>{user.email}</p>}</div></header>
    {(notice || failed) && <p className="account-notice" role={failed ? 'alert' : 'status'}>{t(failed ? 'That did not work. Please try again.' : notice)}</p>}
    {changePassword && <section><h2>{t('Sign-in')}</h2>
      <div className="account-row"><div><strong>{t('Password')}</strong><p>{t('We email you a code, then you choose a new password.')}</p></div>
        <button type="button" className="button secondary" onClick={() => void changePassword().catch(() => setNotice('That did not work. Please try again.'))}>{t('Change password')}</button></div>
    </section>}
    <section><h2>{t('Appearance')}</h2>
      <div className="account-row"><div><strong>{t('Interface language')}</strong></div><LanguagePicker inline /></div>
      <div className="account-row"><div><strong>{t('Theme')}</strong></div><ThemePicker inline /></div>
    </section>
    {user && <section><h2>{t('Your data')}</h2>
      <div className="account-row"><div><strong>{t('Saved memory')}</strong><p>{t('Used in every chat, such as the reply language or your project.')}</p></div>
        <button type="button" className="button secondary" onClick={onMemory}>{t('View and edit')}</button></div>
      <div className="account-row"><div><strong>{t('Chats')}</strong><p>{t('{{count}} saved. Other people cannot open them.', { count: chats.length })}</p></div>
        <button type="button" className="button account-danger" disabled={!chats.length || deleting} onClick={() => confirm.current?.showModal()}>{t(deleting ? 'Deleting…' : 'Delete all chats')}</button></div>
    </section>}
    <div className="actions">
      <button type="button" className="button secondary" onClick={onHelp}>{t("Help & feedback")}</button>
      {user && <button type="button" className="button secondary account-leave" disabled={busy} onClick={() => void leave()}>{t(busy ? 'Signing out…' : 'Sign out')}</button>}
    </div>
    <dialog className="memory-dialog account-confirm" ref={confirm} aria-label={t('Delete all chats')}>
      <h2>{t('Delete all {{count}} chats?', { count: chats.length })}</h2>
      <p>{t('Their code, diagrams and prices are deleted too. This cannot be undone. Backups keep a copy for up to 7 days.')}</p>
      <form method="dialog" className="actions"><button className="button secondary" autoFocus>{t('Cancel')}</button>
        <button className="button account-danger" onClick={() => void removeAll()}>{t('Delete all chats')}</button></form>
    </dialog>
  </main>;
}
