import { useI18n } from '../lib/i18n';
import { useEffect, useRef, useState } from 'react';
import type { Status } from '../lib/api';
import type { History } from '../app/run-state';
import { Icon, type IconName } from './Icon';
import { operationViews, type OperationsView } from '../app/navigation';

export function statusLabel(status?: Status) {
  if (!status || status === 'READY') return 'Ready';
  if (status === 'WAITING_FOR_INPUT') return 'Waiting for input';
  if (status === 'SUCCEEDED') return 'Complete';
  if (status === 'FAILED') return 'Run failed';
  return 'In progress';
}

export function Sidebar({ history, busy, open, onClose, onSelect, onGuide, page, onPage, view, onView, collapsed, onCollapse, onSearch, canObserve }: {
  history: History; busy: boolean; open: boolean; onClose: () => void;
  onSelect: (id: string | null) => void; onGuide: () => void;
  page: 'assistant' | 'observability'; onPage: (page: 'assistant' | 'observability') => void;
  view: OperationsView; onView: (view: OperationsView) => void;
  collapsed: boolean; onCollapse: () => void; onSearch: () => void;
  canObserve: boolean;
}) {
  const { t, locale } = useI18n();
  const navigation = useRef<HTMLElement>(null);
  const [menusOpen, setMenusOpen] = useState(page === 'observability');
  const [peeking, setPeeking] = useState(false);
  useEffect(() => { if (!collapsed) setPeeking(false); }, [collapsed]);
  useEffect(() => { if (page === 'observability') setMenusOpen(true); }, [page, view]);
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const controls = () => Array.from(navigation.current?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)') ?? [])
      .filter((button) => button.getClientRects().length > 0);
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
    {open && <button type="button" tabIndex={-1} className="navigation-backdrop" aria-label={t("Dismiss navigation")} onClick={onClose} />}
    <aside ref={navigation} className={`sidebar ${open ? 'is-open' : ''} ${collapsed && peeking ? 'is-peeking' : ''}`} aria-label={t("Recent chats")}
      onMouseEnter={() => { if (collapsed && innerWidth > 1050) setPeeking(true); }}
      onMouseLeave={() => { if (!navigation.current?.contains(document.activeElement)) setPeeking(false); }}
      onFocus={() => { if (collapsed && innerWidth > 1050) setPeeking(true); }}
      onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget) && !event.currentTarget.matches(':hover')) setPeeking(false); }}
      role={open ? 'dialog' : undefined} aria-modal={open ? true : undefined}>
      <div className="brand"><span className="brand-mark"><Icon name="logo" size={25} /></span>
        <div className="brand-copy"><strong>{t("MAGI")}<span>/</span>{t("AWS")}</strong><small>{t("Infrastructure studio")}</small></div>
        <button type="button" className="icon-button sidebar-close" aria-label={t("Close navigation")} onClick={onClose}><Icon name="close" /></button>
      </div>
      <button type="button" className="sidebar-search" aria-label={t("Quick search")} onClick={onSearch} title={t("Quick search (/)")}>
        <Icon name="search" size={18} /><span>{t("Quick search")}</span><kbd>/</kbd>
      </button>
      <button className="button new-run" type="button" aria-label={t("New chat")} title={t("New chat")} onClick={() => onSelect(null)} disabled={busy}>
        <Icon name="plus" size={18} /><span className="sidebar-nav-label">{t("New chat")}</span><span className="new-chat-shortcut" aria-hidden="true"><Icon name="chat" size={15} /></span>
      </button>
      <div className="sidebar-section"><span className="sidebar-label">{t("Workspace")}</span>
        <button type="button" className="sidebar-current" title={t("Assistant")} aria-label={t("Assistant")} aria-current={page === 'assistant' ? 'page' : undefined} onClick={() => onPage('assistant')}><Icon name="sparkles" size={18} /><span className="sidebar-nav-label">{t("Assistant")}</span></button>
        {canObserve && <><div className="sidebar-group-heading">
          <button type="button" className="sidebar-current" title={t("Observability")} aria-label={t("Observability")} aria-current={page === 'observability' ? 'page' : undefined}
            onClick={() => { onPage('observability'); setMenusOpen(true); if (collapsed && innerWidth > 1050) onCollapse(); }}>
            <Icon name="activity" size={18} /><span className="sidebar-nav-label">{t("Observability")}</span></button>
          <button type="button" className="sidebar-group-toggle" aria-label={menusOpen ? t("Collapse observability menu") : t("Expand observability menu")}
            aria-expanded={menusOpen} aria-controls="observability-sections" onClick={() => setMenusOpen((current) => !current)}><Icon name="chevron" size={15} /></button>
        </div>
        <nav className="sidebar-subnav" id="observability-sections" aria-label={t("Observability sections")} hidden={!menusOpen}>
          {operationViews.map((item) => <button key={item.id} type="button" aria-current={page === 'observability' && view === item.id ? 'page' : undefined}
            onClick={() => onView(item.id)}><Icon name={item.icon} size={15} />{t(item.label)}</button>)}
        </nav></>}
      </div>
      <nav aria-label={t("Chat history")} className="recent">
        <h2 className="sidebar-label">{t("Recent conversations ")}<span>{history.runs.length ? history.runs.length : ''}</span></h2>
        {history.runs.length === 0 && <div className="history-empty"><Icon name="chat" size={18} />
          <p>{t("No conversations yet")}</p><small>{t("Your saved requests will appear here.")}</small></div>}
        {history.runs.map((run) => <button key={run.id} type="button" className="recent-run"
          aria-current={run.id === history.active ? 'page' : undefined} title={run.prompt}
          onClick={() => onSelect(run.id)} disabled={busy}>
          <Icon name="chat" size={16} /><span className="recent-copy"><span>{run.prompt}</span><small>{t(statusLabel(run.status))}</small></span>
        </button>)}
      </nav>
      <div className="sidebar-bottom">
        <button type="button" className="guide-link" aria-label={t("Quick guide")} title={t("Quick guide")} onClick={onGuide}><Icon name="book" size={17} /><span className="sidebar-nav-label">{t("Quick guide")}</span></button>
        <button type="button" className="sidebar-collapse" aria-label={collapsed ? t("Expand sidebar") : t("Collapse sidebar")} title={t("Toggle sidebar (t s)")} onClick={onCollapse}>
          <Icon name="sidebar" size={18} /><span className="sidebar-nav-label">{collapsed ? t("Expand sidebar") : t("Collapse sidebar")}</span><kbd>{t("t s")}</kbd></button>
        <div className="workspace-identity" title={t("Personal workspace")}><span><Icon name="layers" size={18} /></span>
          <div className="sidebar-nav-label"><strong>{t("Personal workspace")}</strong><small>{canObserve ? t("Administrator") : t("Workspace member")}</small></div></div>
      </div>
    </aside>
  </>;
}

const starters: { icon: IconName; title: string; description: string; prompt: string; color: string }[] = [
  { icon: 'server', title: 'Web server infrastructure', description: 'Plan compute, networking and access.', prompt: 'Create a server to run my website.', color: 'compute' },
  { icon: 'bucket', title: 'Private S3 storage', description: 'Configure a private, versioned bucket.', prompt: 'Create a private S3 bucket with versioning.', color: 'storage' },
  { icon: 'compass', title: 'Compare AWS services', description: 'Understand EC2 and ECS trade-offs.', prompt: 'What is the difference between EC2 and ECS?', color: 'advice' },
];

export function Welcome({ onChoose, disabled }: { onChoose: (text: string) => void; disabled: boolean }) {
  const { t, locale } = useI18n();
  return <div className="chat-empty">
    <div className="welcome-mark" aria-hidden="true"><Icon name="logo" size={26} /></div>
    <span className="welcome-label">{t("Build with MAGI")}</span>
    <h2>{t("What would you like to build?")}</h2>
    <p>{t("Describe your workload or ask about AWS. Review the generated Terraform before deploying.")}</p>
    <div className="starter-prompts" aria-label={t("Suggested starting points")}>
      {starters.map((starter) => <button key={t(starter.title)} type="button" className="starter-prompt" disabled={disabled}
        onClick={() => onChoose(t(starter.prompt))}>
        <span className={`starter-icon ${starter.color}`}><Icon name={starter.icon} size={19} /></span>
        <span><strong>{t(starter.title)}</strong><small>{t(starter.description)}</small></span>
      </button>)}
    </div>
    <p className="starter-hint">{t("Choose a starting point to edit your request.")}</p>
  </div>;
}
