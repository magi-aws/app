import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import type { IconName } from '../components/Icon';

export const operationViews = [
  { id: 'overview', label: 'Overview', icon: 'layers' },
  { id: 'traces', label: 'Traces', icon: 'traces' },
  { id: 'metrics', label: 'Metrics', icon: 'activity' },
  { id: 'logs', label: 'Logs', icon: 'terminal' },
  { id: 'connections', label: 'Connections', icon: 'server' },
] as const satisfies readonly { id: string; label: string; icon: IconName }[];

export type OperationsView = typeof operationViews[number]['id'];
export const outputViews = [
  { id: 'architecture', label: 'Architecture', icon: 'layers' },
  { id: 'terraform', label: 'Terraform', icon: 'code' },
  { id: 'checklist', label: 'Checklist', icon: 'shield' },
  { id: 'cost', label: 'Monthly cost', icon: 'wallet' },
] as const satisfies readonly { id: string; label: string; icon: IconName }[];
export type OutputView = typeof outputViews[number]['id'];
export interface Destination {
  page: 'assistant' | 'observability'; view: OperationsView;
  output?: OutputView; codeHistory?: boolean; panel?: 'conversation' | 'workspace';
}

function readDestination(): Destination {
  const [path, query = ''] = window.location.hash.split('?');
  const operation = path.match(/^#\/observability\/(overview|traces|metrics|logs|connections)$/);
  if (operation) return { page: 'observability', view: operation[1] as OperationsView };
  const output = path.match(/^#\/assistant\/(architecture|terraform|checklist|cost)(\/history)?$/);
  if (!output) return { page: 'assistant', view: 'overview' };
  return { page: 'assistant', view: 'overview', output: output[1] as OutputView,
    codeHistory: output[1] === 'terraform' && !!output[2],
    panel: new URLSearchParams(query).get('panel') === 'conversation' ? 'conversation' : 'workspace' };
}

/** Outputs and admin pages share one URL model; reads never trigger a mutation. */
export function useNavigation() {
  const [destination, setDestination] = useState(readDestination);
  const assistant = useRef<Pick<Destination, 'output' | 'codeHistory' | 'panel'>>({});
  if (destination.page === 'assistant') assistant.current = { output: destination.output, codeHistory: destination.codeHistory, panel: destination.panel };
  useEffect(() => {
    const update = () => setDestination(readDestination());
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);
  function navigate(next: Destination) {
    const value = next.page === 'assistant' ? { ...assistant.current, ...next } : next;
    const hash = value.page === 'assistant'
      ? value.output ? `#/assistant/${value.output}${value.output === 'terraform' && value.codeHistory ? '/history' : ''}${value.panel === 'conversation' ? '?panel=conversation' : ''}` : '#/assistant'
      : `#/observability/${value.view}`;
    if (window.location.hash !== hash) window.location.hash = hash;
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
