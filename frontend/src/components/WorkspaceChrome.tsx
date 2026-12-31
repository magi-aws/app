import { useI18n } from '../lib/i18n';
import { useEffect, useRef, useState } from 'react';
import type { Status } from '../lib/api';
import type { History, RunEntry } from '../app/run-state';
import { Icon, type IconName } from './Icon';
import { BrandMark } from './BrandMark';
import { chatTime, chatTitle, groupChats } from '../lib/chat-list';

export function statusLabel(status?: Status) {
  if (!status || status === 'READY') return 'Ready';
  if (status === 'WAITING_FOR_INPUT') return 'Waiting for input';
  if (status === 'SUCCEEDED') return 'Complete';
  if (status === 'FAILED') return 'Run failed';
  return 'In progress';
}

export function Sidebar({ history, busy, open, onClose, onSelect, account, onAccount, onHelp, onGuide, collapsed, onCollapse, onSearch, onRename, onDelete }: {
  history: History; busy: boolean; open: boolean; onClose: () => void;
  onSelect: (id: string | null) => void;
  account?: string; onAccount: () => void; onHelp?: () => void; onGuide: () => void;
  collapsed: boolean; onCollapse: () => void; onSearch: () => void;
  onRename: (id: string, title: string) => Promise<void>; onDelete: (id: string) => void;
}) {
  const { t, language } = useI18n();
  const [editing, setEditing] = useState<string | null>(null);
  const [menuFor, setMenuFor] = useState<RunEntry | null>(null);
  const menu = useRef<HTMLDivElement>(null);
  const navigation = useRef<HTMLElement>(null);
  const [peeking, setPeeking] = useState(false);
  useEffect(() => { if (!collapsed) setPeeking(false); }, [collapsed]);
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

  function openMenu(run: RunEntry, button: HTMLButtonElement) {
    const place = button.getBoundingClientRect();
    setMenuFor(run);
    if (!menu.current) return;
    menu.current.showPopover();
    menu.current.style.left = `${place.left}px`;
    menu.current.style.top = `${Math.min(place.bottom + 4, innerHeight - menu.current.offsetHeight - 8)}px`;
    menu.current.querySelector('button')?.focus();
  }
  function rename(run: RunEntry, value: string) {
    setEditing(null);
    const title = value.trim();
    if (title && title !== chatTitle(run)) void onRename(run.id, title);
  }

  return <>
    {open && <button type="button" tabIndex={-1} className="navigation-backdrop" aria-label={t("Dismiss navigation")} onClick={onClose} />}
    <aside ref={navigation} className={`sidebar ${open ? 'is-open' : ''} ${collapsed && peeking ? 'is-peeking' : ''}`} aria-label={t("Recent chats")}
      onMouseEnter={() => { if (collapsed && innerWidth > 1050) setPeeking(true); }}
      onMouseLeave={() => { if (!navigation.current?.contains(document.activeElement)) setPeeking(false); }}
      onFocus={() => { if (collapsed && innerWidth > 1050) setPeeking(true); }}
      onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget) && !event.currentTarget.matches(':hover')) setPeeking(false); }}
      role={open ? 'dialog' : undefined} aria-modal={open ? true : undefined}>
      <div className="brand">{account
        ? <a className="brand-home" href="/home" title={t("Home page")} aria-label={t("Home page")}><span className="brand-mark"><BrandMark size={34} /></span><strong className="brand-copy">MAGI</strong></a>
        : <><span className="brand-mark"><BrandMark size={34} /></span><strong className="brand-copy">MAGI</strong></>}
        <button type="button" className="icon-button sidebar-collapse" aria-label={collapsed ? t("Expand sidebar") : t("Collapse sidebar")}
          title={t("Toggle sidebar (t s)")} onClick={onCollapse}><Icon name="sidebar" size={18} /></button>
        <button type="button" className="icon-button sidebar-close" aria-label={t("Close navigation")} onClick={onClose}><Icon name="close" /></button>
      </div>
      <button className="button new-run" type="button" aria-label={t("New chat")} title={t("New chat")} onClick={() => onSelect(null)} disabled={busy}>
        <Icon name="plus" size={18} /><span className="sidebar-nav-label">{t("New chat")}</span>
      </button>
      <button type="button" className="sidebar-search" aria-label={t("Quick search")} onClick={onSearch} title={t("Quick search (/)")}>
        <Icon name="search" size={18} /><span>{t("Quick search")}</span><kbd>/</kbd>
      </button>
      <nav aria-label={t("Chat history")} className="recent">
        {history.runs.length === 0 && <><h2 className="sidebar-label">{t("Recent conversations ")}</h2><div className="history-empty">
          <p>{t("No conversations yet")}</p><small>{t("Your saved requests will appear here.")}</small></div></>}
        {groupChats(history.runs).map(group => <section key={group.label} aria-label={t(group.label)}>
          <h2 className="sidebar-label">{t(group.label)}</h2>
          {group.runs.map(run => editing === run.id
            ? <input key={run.id} className="recent-rename" aria-label={t("Chat name")} defaultValue={chatTitle(run)} maxLength={80} autoFocus
              onFocus={event => event.target.select()} onBlur={event => rename(run, event.target.value)}
              onKeyDown={event => {
                if (event.nativeEvent.isComposing) return;
                if (event.key === 'Enter') { event.preventDefault(); rename(run, event.currentTarget.value); }
                if (event.key === 'Escape') { event.stopPropagation(); setEditing(null); }
              }} />
            : <div key={run.id} className="recent-row">
              <button type="button" className="recent-run" aria-current={run.id === history.active ? 'page' : undefined} title={run.prompt}
                onClick={() => onSelect(run.id)} disabled={busy}>
                <span className="recent-copy">{chatTitle(run)}</span>
                {run.status === 'FAILED' || run.status === 'WAITING_FOR_INPUT'
                  ? <small className={`recent-state ${run.status === 'FAILED' ? 'failed' : ''}`} title={t(statusLabel(run.status))}><span className="visually-hidden">{t(statusLabel(run.status))}</span></small>
                  : <small className="recent-time">{chatTime(run, language)}</small>}
              </button>
              {run.kind === 'conversation' && <button type="button" className="recent-more" disabled={busy}
                aria-label={t("Options for {{name}}", { name: chatTitle(run) })} onClick={event => openMenu(run, event.currentTarget)}><Icon name="more" size={16} /></button>}
            </div>)}
        </section>)}
      </nav>
      <div className="sidebar-bottom">
        <button type="button" className="sidebar-account" title={t("How to use")} aria-label={t("How to use")} onClick={onGuide}>
          <Icon name="help" size={18} /><span className="sidebar-nav-label">{t("How to use")}</span></button>
        {onHelp && <button type="button" className="sidebar-feedback" title={t("Help & feedback")} aria-label={t("Help & feedback")} onClick={onHelp}>
          <Icon name="chat" size={18} /><span className="sidebar-nav-label">{t("Help & feedback")}</span></button>}
        <button type="button" className="sidebar-account" title={account ?? t("Settings")} aria-label={t(account ? "Account" : "Settings")} onClick={onAccount}>
          {account ? <span className="profile-initial" aria-hidden="true">{account[0].toUpperCase()}</span> : <Icon name="settings" size={18} />}
          <span className="sidebar-nav-label">{account ?? t("Settings")}</span></button></div>
      <div ref={menu} popover="auto" className="chat-menu" role="group" aria-label={t("Chat options")}>
        <button type="button" onClick={() => { menu.current?.hidePopover(); setEditing(menuFor?.id ?? null); }}><Icon name="pencil" size={16} />{t("Rename")}</button>
        <button type="button" className="danger" onClick={() => { menu.current?.hidePopover(); if (menuFor) onDelete(menuFor.id); }}><Icon name="trash" size={16} />{t("Delete")}</button>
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
  const { t } = useI18n();
  return <div className="chat-empty">
    <div className="welcome-mark" aria-hidden="true"><BrandMark size={52} /></div>
    <span className="welcome-label">{t("Get started")}</span>
    <h2>{t("What would you like to build?")}</h2>
    <p>{t("Describe your workload or ask about AWS. Review the generated Terraform before deploying.")}</p>
    <div className="starter-prompts" aria-label={t("Suggested starting points")}>
      {starters.map((starter) => <button key={t(starter.title)} type="button" className="starter-prompt" disabled={disabled} title={t(starter.description)}
        onClick={() => onChoose(t(starter.prompt))}>
        <span className={`starter-icon ${starter.color}`}><Icon name={starter.icon} size={19} /></span>
        <span><strong>{t(starter.title)}</strong><small className="visually-hidden">{t(starter.description)}</small></span>
      </button>)}
    </div>
    <p className="starter-hint">{t("Choose a starting point to edit your request.")}</p>
  </div>;
}
