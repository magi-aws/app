import { useEffect, useState } from 'react';
import type { IconName } from '../src/components/Icon';

export const adminViews = [
  { id: 'overview', label: 'Overview', icon: 'layers', group: 'Operations' },
  { id: 'activity', label: 'Activity', icon: 'chat', group: 'Operations' },
  { id: 'connections', label: 'Connections', icon: 'server', group: 'Operations' },
  { id: 'traces', label: 'Traces', icon: 'traces', group: 'Monitoring' },
  { id: 'metrics', label: 'Metrics', icon: 'activity', group: 'Monitoring' },
  { id: 'logs', label: 'Logs', icon: 'terminal', group: 'Monitoring' },
  { id: 'feedback', label: 'Feedback inbox', icon: 'chat', group: 'Support' },
  { id: 'notifications', label: 'Notifications', icon: 'bell', group: 'Support' },
] as const satisfies readonly { id: string; label: string; icon: IconName; group: string }[];

export type AdminView = typeof adminViews[number]['id'];

function read(): AdminView {
  const id = window.location.hash.replace(/^#\//, '');
  return adminViews.find((view) => view.id === id)?.id ?? 'overview';
}

export function useAdminView() {
  const [view, setView] = useState(read);
  useEffect(() => {
    const update = () => setView(read());
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);
  return [view, (next: AdminView) => { window.location.hash = `#/${next}`; setView(next); }] as const;
}
