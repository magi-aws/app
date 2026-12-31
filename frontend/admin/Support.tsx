import { useState } from 'react';
import { useI18n } from '../src/lib/i18n';
import { FeedbackMeta, FeedbackText, formatTime, statuses, types, useAction, usePage, type Feedback } from '../src/features/support/shared';

const inbox = '/api/v1/admin/feedback';
const notices = '/api/v1/admin/notifications';

function Thread({ item, refresh }: { item: Feedback; refresh: () => void }) {
  const { t } = useI18n();
  const [reply, setReply] = useState('');
  const action = useAction();
  const path = inbox + '/' + item.id;
  const closed = item.status === 'closed';
  return <article className="support-card">
    <FeedbackText item={item} />
    <small>{item.owner_id === 'local' ? t('Local user') : item.owner_id}</small>
    {item.conversation_id && <small>{t('Chat session ID')} · <code>{item.conversation_id}</code></small>}
    <form onSubmit={event => {
      event.preventDefault();
      void action.run(path + '/reply', () => { setReply(''); refresh(); }, { message: reply });
    }}>
      {!closed && <label>{t('Reply')}<textarea rows={3} maxLength={2000} required disabled={action.busy}
        value={reply} onChange={e => setReply(e.target.value)} /></label>}
      <div className="support-actions">
        {!closed && <button className="button primary" disabled={action.busy || !reply.trim()}>{t('Send reply')}</button>}
        <button type="button" className="button secondary" disabled={action.busy}
          onClick={() => void action.run(path + (closed ? '/reopen' : '/close'), refresh)}>{t(closed ? 'Reopen' : 'Close')}</button>
      </div>
      {action.alert}
    </form>
  </article>;
}

function Threads({ query }: { query: string }) {
  const { t } = useI18n();
  const page = usePage<Feedback>(inbox + '?' + query);
  const [active, setActive] = useState('');
  const selected = page.items.find(item => item.id === active);
  return <div className="support-columns">
    <section className="support-card">
      {page.empty && <small>{t('No messages yet.')}</small>}
      {page.items.map(item => <button className="support-item" key={item.id} aria-current={item === selected}
        onClick={() => setActive(item.id)}>
        <FeedbackMeta item={item} />
        <strong className="support-summary">{item.message}</strong>
      </button>)}
      {page.pager}
    </section>
    {selected ? <Thread key={selected.id} item={selected} refresh={() => page.refresh()} />
      : <small className="feedback-placeholder">{t('Select a message to view it.')}</small>}
  </div>;
}

export function FeedbackInbox() {
  const { t } = useI18n();
  const [status, setStatus] = useState('');
  const [type, setType] = useState('');
  const [version, setVersion] = useState(0);
  const query = new URLSearchParams({ ...(status && { status }), ...(type && { type }) }).toString();
  return <main className="operations-page">
    <header className="operations-heading"><h1>{t('Feedback inbox')}</h1></header>
    <div className="support-ui support-stack">
      <div className="support-actions support-toolbar">
        <select aria-label={t('Status')} value={status} onChange={e => setStatus(e.target.value)}>
          <option value="">{t('All statuses')}</option>
          {Object.entries(statuses).map(([key, label]) => <option key={key} value={key}>{t(label)}</option>)}
        </select>
        <select aria-label={t('Type')} value={type} onChange={e => setType(e.target.value)}>
          <option value="">{t('All types')}</option>
          {Object.entries(types).map(([key, label]) => <option key={key} value={key}>{t(label)}</option>)}
        </select>
        <button className="button secondary" onClick={() => setVersion(v => v + 1)}>{t('Refresh')}</button>
      </div>
      <Threads key={query + version} query={query} />
    </div>
  </main>;
}

type Announcement = {
  id: string; title: string; message: string; recipient: string | null;
  read_count: number; created_at: string; withdrawn_at: string | null;
};

function Recipients({ value, choose }: { value: string; choose: (id: string) => void }) {
  const { t } = useI18n();
  const page = usePage<{ owner_id: string }>(inbox + '/recipients');
  const ids = page.items.map(item => item.owner_id);
  if (value && !ids.includes(value)) ids.unshift(value);
  return <>
    <label>{t('Recipient')}<select required value={value} onChange={e => choose(e.target.value)}>
      <option value="">{t('Choose a sender')}</option>
      {ids.map(id => <option key={id} value={id}>{id === 'local' ? t('Local user') : id}</option>)}
    </select></label>
    {page.pager}
  </>;
}

export function Announcements() {
  const { t, locale } = useI18n();
  const [recipient, setRecipient] = useState<string | null>(null);
  const [title, setTitle] = useState('');
  const [message, setMessage] = useState('');
  const [preview, setPreview] = useState(false);
  const action = useAction();
  const sent = usePage<Announcement>(notices);
  const audience = (id: string | null) => id === null ? t('Everyone') : id === 'local' ? t('Local user') : id;
  return <main className="operations-page">
    <header className="operations-heading"><h1>{t('Send a notification')}</h1></header>
    <div className="support-ui support-columns announcements">
      <div className="support-card">
        {preview ? <>
          <h3>{t('Preview')}</h3><small>{t('Audience')} · {audience(recipient)}</small>
          <strong>{title}</strong><p>{message}</p>
          <div className="support-actions">
            <button className="button secondary" disabled={action.busy} onClick={() => setPreview(false)}>{t('Edit')}</button>
            <button className="button primary" disabled={action.busy} onClick={() => void action.run(notices, () => {
              setPreview(false); setTitle(''); setMessage(''); setRecipient(null); sent.refresh(true);
            }, { title, message, recipient })}>{t('Confirm send')}</button>
          </div>
        </> : <form onSubmit={event => { event.preventDefault(); setPreview(true); }}>
          <label>{t('Title')}<input required maxLength={120} value={title} onChange={e => setTitle(e.target.value)} /></label>
          <label>{t('Notification message')}<textarea required rows={4} maxLength={1000} value={message} onChange={e => setMessage(e.target.value)} /></label>
          <label>{t('Audience')}<select value={recipient === null ? 'everyone' : 'one'}
            onChange={e => setRecipient(e.target.value === 'everyone' ? null : '')}>
            <option value="everyone">{t('Everyone')}</option><option value="one">{t('One user')}</option>
          </select></label>
          {recipient !== null && <Recipients value={recipient} choose={setRecipient} />}
          <button className="button primary" disabled={action.busy || !title.trim() || !message.trim() || recipient === ''}>{t('Preview')}</button>
        </form>}
        {action.alert}
      </div>
      <section className="support-stack">
        <div className="support-actions support-toolbar"><h3>{t('Sent notifications')}</h3>
          <button className="button secondary" onClick={() => sent.refresh()}>{t('Refresh')}</button></div>
        {sent.empty && <small>{t('No notifications yet.')}</small>}
        {sent.items.map(item => <article className="support-card" key={item.id}>
          <small>{formatTime(item.created_at, locale)} · {audience(item.recipient)} · {t('Read by {{count}}', { count: item.read_count })}</small>
          <strong>{item.title}</strong><p>{item.message}</p>
          {item.withdrawn_at ? <small>{t('Withdrawn')}</small> :
            <button className="button secondary" disabled={action.busy}
              onClick={() => void action.run(notices + '/' + item.id, () => sent.refresh(), undefined, 'DELETE')}>{t('Withdraw')}</button>}
        </article>)}
        {sent.pager}
      </section>
    </div>
  </main>;
}
