const key = 'magi.first-prompt';

/** Keep what a visitor typed while they sign in. It stays in this tab only. */
export function keepPrompt(text: string) {
  try {
    if (text.trim()) sessionStorage.setItem(key, JSON.stringify({ text: text.trim(), at: Date.now() }));
    else sessionStorage.removeItem(key);
  } catch { /* Signing in still works without it. */ }
}

/** Read it once. An hour later the visitor has moved on. */
export function takePrompt(): string {
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return '';
    sessionStorage.removeItem(key);
    const kept = JSON.parse(raw) as { text?: unknown; at?: unknown } | null;
    return typeof kept?.text === 'string' && typeof kept.at === 'number' && Date.now() - kept.at < 3_600_000 ? kept.text : '';
  } catch { return ''; }
}
