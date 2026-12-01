import { useEffect, useRef } from 'react';
import type { Status } from './api';
import type { History } from './run-state';
import { Icon, type IconName } from './Icon';

export function statusLabel(status?: Status) {
  if (!status || status === 'READY') return 'Ready';
  if (status === 'WAITING_FOR_INPUT') return 'Waiting for input';
  if (status === 'SUCCEEDED') return 'Complete';
  if (status === 'FAILED') return 'Run failed';
  return 'In progress';
}

export function Sidebar({ history, busy, open, onClose, onSelect, onGuide, page, onPage }: {
  history: History; busy: boolean; open: boolean; onClose: () => void;
  onSelect: (id: string | null) => void; onGuide: () => void;
  page: 'assistant' | 'observability'; onPage: (page: 'assistant' | 'observability') => void;
}) {
  const navigation = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const controls = () => Array.from(navigation.current?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)') ?? []);
    controls()[0]?.focus();
    function keydown(event: KeyboardEvent) {
      if (event.key === 'Escape') { event.preventDefault(); onClose(); }
      if (event.key === 'Tab') {
        const buttons = controls();
        const first = buttons[0], last = buttons[buttons.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
        if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
      }
    }
    function resize() { if (innerWidth > 1050) onClose(); }
    window.addEventListener('keydown', keydown);
    window.addEventListener('resize', resize);
    return () => {
      window.removeEventListener('keydown', keydown);
      window.removeEventListener('resize', resize);
      previous?.focus();
    };
  }, [open, onClose]);

  return <>
    {open && <button type="button" tabIndex={-1} className="navigation-backdrop" aria-label="Dismiss navigation" onClick={onClose} />}
    <aside ref={navigation} className={`sidebar ${open ? 'is-open' : ''}`} aria-label="Recent chats"
      role={open ? 'dialog' : undefined} aria-modal={open ? true : undefined}>
      <div className="brand"><span className="brand-mark"><Icon name="logo" size={25} /></span>
        <div><strong>MAGI<span>—</span>AWS</strong><small>A little cloud clarity.</small></div>
        <button type="button" className="icon-button sidebar-close" aria-label="Close navigation" onClick={onClose}><Icon name="close" /></button>
      </div>
      <button className="button new-run" type="button" onClick={() => onSelect(null)} disabled={busy}>
        <Icon name="plus" size={18} /> New chat <span className="new-chat-shortcut" aria-hidden="true"><Icon name="chat" size={15} /></span>
      </button>
      <div className="sidebar-section"><span className="sidebar-label">WORKSPACE</span>
        <button className="sidebar-current" aria-current={page === 'assistant' ? 'page' : undefined} onClick={() => onPage('assistant')}><Icon name="sparkles" size={18} /><span>Assistant</span></button>
        <button className="sidebar-current" aria-current={page === 'observability' ? 'page' : undefined} onClick={() => onPage('observability')}><Icon name="activity" size={18} /><span>Observability</span></button>
      </div>
      <nav aria-label="Chat history" className="recent">
        <h2 className="sidebar-label">RECENT CONVERSATIONS <span>{history.runs.length ? history.runs.length : ''}</span></h2>
        {history.runs.length === 0 && <div className="history-empty"><Icon name="chat" size={24} />
          <p>A fresh start.</p><small>Your conversations will appear here.</small></div>}
        {history.runs.map((run) => <button key={run.id} type="button" className="recent-run"
          aria-current={run.id === history.active ? 'page' : undefined} title={run.prompt}
          onClick={() => onSelect(run.id)} disabled={busy}>
          <Icon name="chat" size={16} /><span className="recent-copy"><span>{run.prompt}</span><small>{statusLabel(run.status)}</small></span>
        </button>)}
      </nav>
      <div className="sidebar-bottom">
        <div className="sidebar-note"><span className="note-symbol"><Icon name="compass" size={20} /></span>
          <strong>You don’t need to be<br />a cloud expert.</strong><p>Start with an idea.<br />We’ll work out the details.</p></div>
        <button type="button" className="guide-link" onClick={onGuide}><Icon name="book" size={17} />Quick guide</button>
        <div className="workspace-identity"><span><Icon name="layers" size={18} /></span>
          <div><strong>Personal workspace</strong><small>AWS infrastructure</small></div></div>
      </div>
    </aside>
  </>;
}

const starters: { icon: IconName; title: string; description: string; prompt: string; color: string }[] = [
  { icon: 'server', title: 'Launch a website', description: 'Find a home for your next idea.', prompt: 'Create a server to run my website.', color: 'peach' },
  { icon: 'bucket', title: 'Store files privately', description: 'Start with a private S3 bucket.', prompt: 'Create a private S3 bucket with versioning.', color: 'mint' },
  { icon: 'compass', title: 'Explore my options', description: 'Make sense of EC2 and ECS.', prompt: 'What is the difference between EC2 and ECS?', color: 'lavender' },
];

export function Welcome({ onChoose, disabled }: { onChoose: (text: string) => void; disabled: boolean }) {
  return <div className="chat-empty">
    <div className="welcome-symbol"><Icon name="sparkles" size={28} /></div>
    <span className="eyebrow">BIG IDEAS START SMALL</span>
    <h2>What would you <br />like to build?</h2>
    <p>Tell me what you have in mind. <br />We’ll find the right way forward.</p>
    <div className="starter-prompts" aria-label="Suggested starting points">
      {starters.map((starter) => <button key={starter.title} type="button" className="starter-prompt" disabled={disabled}
        onClick={() => onChoose(starter.prompt)}>
        <span className={`starter-icon ${starter.color}`}><Icon name={starter.icon} size={19} /></span>
        <span><strong>{starter.title}</strong><small>{starter.description}</small></span>
      </button>)}
    </div>
  </div>;
}
