import { useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { Icon } from '../../components/Icon';
import { useI18n } from '../../lib/i18n';
import { FeedbackText, formatTime, types, useAction, usePage, type Feedback } from './shared';

function Dialog({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const { t } = useI18n();
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} className="memory-dialog support-dialog" aria-label={title} onCancel={close}>
    <header><h2>{title}</h2><button className="icon-button" aria-label={t('Close dialog')} onClick={close}>
      <Icon name="close" size={18} /></button></header>
    <div className="support-ui support-stack">{children}</div>
  </dialog>;
}

export function HelpDialog({ conversationId, close }: { conversationId?: string; close: () => void }) {
  const { t } = useI18n();
  const [message, setMessage] = useState('');
  const [type, setType] = useState('problem');
  const [attach, setAttach] = useState(false);
  const [sent, setSent] = useState(false);
  const page = usePage<Feedback>('/api/v1/feedback');
  const action = useAction();
  return <Dialog title={t('Help & feedback')} close={close}>
    <form onSubmit={event => {
      event.preventDefault();
      void action.run('/api/v1/feedback', () => {
        setMessage(''); setAttach(false); setSent(true); page.refresh(true);
      }, { type, message, conversation_id: attach ? conversationId : undefined });
    }}>
      <div className="feedback-types" role="group" aria-label={t('Type')}>
        {Object.entries(types).map(([key, label]) =>
          <button type="button" key={key} aria-pressed={type === key} disabled={action.busy}
            onClick={() => setType(key)}>{t(label)}</button>)}
      </div>
      <label>{t('Message')}<textarea required rows={4} maxLength={2000} disabled={action.busy} value={message}
        onChange={e => { setMessage(e.target.value); setSent(false); }} /></label>
      {conversationId && <label className="support-actions"><input type="checkbox" checked={attach}
        onChange={e => setAttach(e.target.checked)} />{t("Attach this conversation's link")}</label>}
      <div className="support-actions feedback-submit">
        {sent && <span role="status">{t('Message sent.')}</span>}
        <button className="button primary" disabled={!message.trim() || action.busy}>{t('Send')}</button>
      </div>
      {action.alert}
    </form>
    <h3>{t('Your messages')}</h3>
    {page.empty && <small>{t('No messages yet.')}</small>}
    {page.items.map(item => <article className="support-card" key={item.id}><FeedbackText item={item} /></article>)}
    {page.pager}
  </Dialog>;
}

type Notice = { id: string; title: string | null; message: string; is_read: boolean; created_at: string };

function relativeTime(value: string, locale: string) {
  const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(value)) / 60000));
  const formatter = new Intl.RelativeTimeFormat(locale, { style: 'short', numeric: 'auto' });
  if (!minutes) return formatter.format(0, 'second');
  if (minutes < 60) return formatter.format(-minutes, 'minute');
  if (minutes < 1440) return formatter.format(-Math.floor(minutes / 60), 'hour');
  return formatter.format(-Math.floor(minutes / 1440), 'day');
}

export function NotificationBell() {
  const { t, locale } = useI18n();
  const bell = useRef<HTMLButtonElement>(null);
  const [expanded, setExpanded] = useState('');
  const page = usePage<Notice>('/api/v1/notifications', true);
  const action = useAction();
  return <>
    <button ref={bell} popoverTarget="notifications" className="icon-button support-bell"
      aria-label={t('Notifications, {{count}} unread', { count: page.unread })} title={t('Notifications')}>
      <Icon name="bell" size={18} />{page.unread > 0 && <span>{page.unread}</span>}
    </button>
    <div id="notifications" popover="auto" role="dialog" aria-label={t('Notifications')}
      className="support-ui notice-panel" onToggle={event => {
        if (event.newState === 'open') page.refresh(true);
        else { setExpanded(''); bell.current?.focus(); }
      }}>
      <div className="support-actions support-toolbar">
        <h2>{t('Notifications')}</h2>
        <button disabled={action.busy || !page.unread}
          onClick={() => void action.run('/api/v1/notifications/read-all', () => page.refresh())}>{t('Mark all read')}</button>
      </div>
      {action.alert}
      {page.empty && <small>{t('No notifications yet.')}</small>}
      {page.items.map(item => <article key={item.id}>
        <button className="support-item" aria-expanded={expanded === item.id} disabled={action.busy} onClick={() => {
          setExpanded(expanded === item.id ? '' : item.id);
          if (!item.is_read) void action.run('/api/v1/notifications/' + item.id + '/read', () => page.refresh());
        }}>
          {!item.is_read && <span className="notice-dot"><span className="visually-hidden">{t('Unread')}</span></span>}
          <strong>{item.title ?? t('Admin reply')}</strong>
          <time dateTime={item.created_at} title={formatTime(item.created_at, locale)}>{relativeTime(item.created_at, locale)}</time>
          <span className="notice-message">{item.message}</span>
        </button>
      </article>)}
      {page.pager}
    </div>
  </>;
}
