import { useEffect, useRef, useState } from 'react';
import { ApiError, request } from '../../lib/api';
import { useI18n } from '../../lib/i18n';
import './support.css';

export const types = { problem: 'Problem', idea: 'Idea', question: 'Question' };
export const statuses = { new: 'New', answered: 'Answered', closed: 'Closed' };
export type Feedback = {
  id: string; owner_id: string; type: keyof typeof types; status: keyof typeof statuses;
  message: string; conversation_id: string | null; reply: string | null; created_at: string;
};
type Page<T> = { items: T[]; more: boolean; unread?: number };
const size = 10;

export function usePage<T>(path: string, poll = false) {
  const { t } = useI18n();
  const [data, setData] = useState<Page<T>>();
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const [failed, setFailed] = useState(false);
  function refresh(first = false) {
    if (first) setOffset(0);
    setVersion(v => v + 1);
  }
  useEffect(() => {
    let controller: AbortController | undefined;
    let timer: number | undefined;
    function load() {
      clearTimeout(timer);
      controller?.abort();
      if (poll && document.hidden) return;
      if (poll) timer = window.setTimeout(load, 60_000);
      controller = new AbortController();
      const { signal } = controller;
      const url = path + (path.includes('?') ? '&' : '?') + 'limit=' + size + '&offset=' + offset;
      request(url, { signal }).then(response => response.json()).then((page: Page<T>) => {
        if (signal.aborted) return;
        setFailed(false);
        setData(page);
        if (!page.items.length && offset) setOffset(0);
      }).catch(() => { if (!signal.aborted) setFailed(true); });
    }
    load();
    if (poll) {
      window.addEventListener('focus', load);
      document.addEventListener('visibilitychange', load);
    }
    return () => {
      controller?.abort();
      clearTimeout(timer);
      window.removeEventListener('focus', load);
      document.removeEventListener('visibilitychange', load);
    };
  }, [path, version, offset, poll]);
  const pager = failed ? <button type="button" className="button secondary" onClick={() => refresh()}>{t('Try again')}</button>
    : (offset > 0 || data?.more) && <div className="support-actions">
      <button type="button" className="button secondary" disabled={!offset} onClick={() => setOffset(offset - size)}>{t('Previous')}</button>
      <button type="button" className="button secondary" disabled={!data?.more} onClick={() => setOffset(offset + size)}>{t('Next')}</button>
    </div>;
  return { items: data?.items ?? [], unread: data?.unread ?? 0, empty: !failed && data?.items.length === 0, pager, refresh };
}

export function useAction() {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const pending = useRef<{ payload: string; key: string } | null>(null);
  async function run(path: string, done: () => void, value?: object, method = 'POST') {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const body = JSON.stringify(value);
      const payload = path + body;
      if (pending.current?.payload !== payload) pending.current = { payload, key: crypto.randomUUID() };
      await request(path, { method, body, headers: body ? {
        'Content-Type': 'application/json', 'Idempotency-Key': pending.current.key,
      } : {} });
      pending.current = null;
      done();
    } catch (problem) {
      setError(problem instanceof ApiError && problem.code === 'FEEDBACK_LIMIT'
        ? 'You can send up to five messages per hour.' : 'That did not work. Please try again.');
    } finally { setBusy(false); }
  }
  return { run, busy, alert: error && <p role="alert">{t(error)}</p> };
}

export function formatTime(value: string, locale: string) {
  return new Date(value).toLocaleString(locale, { dateStyle: 'short', timeStyle: 'short' });
}

export function FeedbackMeta({ item }: { item: Feedback }) {
  const { t, locale } = useI18n();
  return <small className="feedback-meta">
    {t(types[item.type])}
    <span>{t(statuses[item.status])}</span>
    <time dateTime={item.created_at}>{formatTime(item.created_at, locale)}</time>
  </small>;
}

export function FeedbackText({ item }: { item: Feedback }) {
  const { t } = useI18n();
  return <>
    <FeedbackMeta item={item} />
    <p>{item.message}</p>
    {item.reply && <div className="support-reply"><strong>{t('Admin reply')}</strong><p>{item.reply}</p></div>}
  </>;
}
