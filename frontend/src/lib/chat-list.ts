import type { Language } from './i18n';
import type { RunEntry } from '../app/run-state';

const place = 'Singapore|Tokyo|Osaka|Seoul|Mumbai|Sydney|Jakarta|Hong Kong|Frankfurt|London|Paris|Ireland|Ohio|Oregon|Virginia';
const filler = new RegExp('^(?:(?:mình|tôi|em|anh|i|we)\\s+)?(?:(?:đang\\s+)?(?:muốn|cần)\\s+|(?:want|need|would like)\\s+(?:to\\s+)?)?'
  + '(?:(?:hãy\\s+|please\\s+)?(?:tạo|làm|dựng|xây dựng|create|build|make|set up)\\s+(?:cho (?:tôi|mình)\\s+)?)?(?:(?:một|a|an)\\s+(?:cái\\s+)?)?', 'iu');

/** A short name for a chat: what it is about, then where. The full request stays in the tooltip. */
export function chatTitle(entry: Pick<RunEntry, 'prompt' | 'title'>) {
  if (entry.title) return entry.title;
  const prompt = entry.prompt.replace(/\s+/g, ' ').trim();
  let text = prompt;
  if (text.includes(' · ')) text = text.split(' · ')[0];
  const region = new RegExp(`\\b(${place})\\b`, 'i').exec(prompt)?.[1];
  if (region) text = text.replace(new RegExp(`\\s+(?:ở|tại|in)\\s+${region}(?=$|[\\s,.])`, 'iu'), '');
  text = text.split(/(?<=\?)|\.(?=\s|$)|[,:;(!\n]/)[0].replace(filler, '').trim() || prompt;
  if (text.length > 42) text = text.slice(0, 42).replace(/\s+\S*$/, '') + '…';
  return text.charAt(0).toLocaleUpperCase() + text.slice(1) + (region && !text.includes(region) ? ` · ${region}` : '');
}

const day = 86_400_000;
const groups = ['Today', 'Yesterday', 'Last 7 days', 'Older'] as const;

/** Chats by age. A chat created in this tab has no saved time yet, so it belongs to today. */
export function groupChats(runs: RunEntry[], now = new Date()) {
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const rows = groups.map(label => ({ label, runs: [] as RunEntry[] }));
  for (const run of runs) {
    const time = run.updated_at ? Date.parse(run.updated_at) : now.getTime();
    rows[!(time < midnight) ? 0 : time >= midnight - day ? 1 : time >= midnight - 6 * day ? 2 : 3].runs.push(run);
  }
  return rows.filter(row => row.runs.length > 0);
}

/** The time for a chat from the last day, otherwise its date. */
export function chatTime(run: RunEntry, language: Language, now = new Date()) {
  const time = run.updated_at ? new Date(run.updated_at) : null;
  if (!time || Number.isNaN(time.getTime())) return '';
  const recent = time.getTime() >= new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() - day;
  return new Intl.DateTimeFormat(language === 'vi' ? 'vi-VN' : 'en-GB', recent
    ? { hour: '2-digit', minute: '2-digit' } : { day: 'numeric', month: 'numeric' }).format(time);
}
