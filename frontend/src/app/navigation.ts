import { useEffect, useState, type KeyboardEvent } from 'react';
import type { IconName } from '../components/Icon';

export const outputViews = [
  { id: 'architecture', label: 'Architecture', icon: 'layers' },
  { id: 'terraform', label: 'Source code', icon: 'code' },
  { id: 'checklist', label: 'Problems', icon: 'shield' },
  { id: 'cost', label: 'Monthly cost', icon: 'wallet' },
  { id: 'activity', label: 'Agents', icon: 'activity' },
] as const satisfies readonly { id: string; label: string; icon: IconName }[];
export type OutputView = typeof outputViews[number]['id'];
export interface Destination {
  output?: OutputView; codeHistory?: boolean; panel?: 'conversation' | 'workspace';
}

function readDestination(): Destination {
  const address = location.pathname.replace(/^\/c\/[^/]+/, '#/assistant') + location.search;
  const [path, query = ''] = (location.hash || address).split('?');
  const output = path.match(/^#\/assistant\/(architecture|terraform|checklist|cost|activity)(\/history)?$/);
  if (!output) return {};
  return { output: output[1] as OutputView,
    codeHistory: output[1] === 'terraform' && !!output[2],
    panel: new URLSearchParams(query).get('panel') === 'conversation' ? 'conversation' : 'workspace' };
}

/** Outputs have their own URLs; reads never trigger a mutation. */
export function useNavigation() {
  const [destination, setDestination] = useState(readDestination);
  useEffect(() => {
    const update = () => setDestination(readDestination());
    window.addEventListener('hashchange', update);
    window.addEventListener('popstate', update);
    return () => {
      window.removeEventListener('hashchange', update);
      window.removeEventListener('popstate', update);
    };
  }, []);
  function navigate(next: Destination) {
    const value = { ...destination, ...next };
    const hash = value.output ? `#/assistant/${value.output}${value.output === 'terraform' && value.codeHistory ? '/history' : ''}${value.panel === 'conversation' ? '?panel=conversation' : ''}` : '#/assistant';
    const chat = location.pathname.match(/^\/c\/[^/]+/)?.[0];
    if (chat) {
      const path = hash.replace('#/assistant', chat);
      if (location.pathname + location.search !== path) history.pushState(null, '', path);
    } else if (window.location.hash !== hash) window.location.hash = hash;
    setDestination(value);
  }
  return [destination, navigate] as const;
}

/** Arrow keys move focus and activate a view without entering the content. */
export function navigateViewKeys(event: KeyboardEvent<HTMLElement>) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key) || event.altKey || event.ctrlKey || event.metaKey) return;
  const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'));
  const index = buttons.indexOf(event.target as HTMLButtonElement);
  if (index === -1) return;
  event.preventDefault();
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1
    : (index + (event.key === 'ArrowRight' ? 1 : -1) + buttons.length) % buttons.length;
  buttons[next]?.focus();
  buttons[next]?.click();
}
