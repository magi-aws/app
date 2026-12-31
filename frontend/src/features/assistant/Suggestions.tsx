import { createContext, useContext, useEffect } from 'react';
import { useI18n } from '../../lib/i18n';
import type { ConversationSnapshot } from '../../lib/api';

export const SuggestionContext = createContext<ConversationSnapshot | null>(null);

export function Suggestions({ group, send }: { group: string; send: (label: string) => void }) {
  const { language } = useI18n();
  const chat = useContext(SuggestionContext);
  const rows = chat?.suggestions?.filter(row => row.group === group).slice(0, 3) ?? [];
  const ids = rows.map(row => row.id).join(',');
  const key = 'magi.events.' + chat?.conversation_id;
  function record(event: string, values: string) {
    try {
      const events = JSON.parse(localStorage.getItem(key) ?? '[]');
      localStorage.setItem(key, JSON.stringify([...events, [event, values]].slice(-200)));
    } catch { /* Optional local metrics. */ }
  }
  useEffect(() => {
    if (ids) record('shown', ids);
  }, [ids, key]);
  if (!rows.length) return null;
  return <div className="actions question-options suggestions">{rows.map(row =>
    <button className="button secondary" key={row.id} type="button" onClick={() => {
      record('pressed', row.id);
      const others = rows.filter(item => item !== row).map(item => item.id);
      if (others.length) record('ignored', others.join(','));
      send(row.labels?.[language] ?? row.label);
    }}>{row.labels?.[language] ?? row.label}</button>)}</div>;
}
