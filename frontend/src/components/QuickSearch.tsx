import { useI18n } from '../lib/i18n';
import { useEffect, useRef, useState } from 'react';
import { Icon, type IconName } from './Icon';
import { operationViews, type Destination } from '../app/navigation';
import type { History } from '../app/run-state';

type SearchItem = { id: string; label: string; description: string; group: string; icon: IconName; disabled?: boolean; choose: () => void };

export function QuickSearch({ open, onClose, history, busy, onNavigate, onSelectRun, onGuide, canObserve }: {
  open: boolean; onClose: () => void; history: History; busy: boolean;
  onNavigate: (destination: Destination) => void; onSelectRun: (id: string | null) => void; onGuide: () => void;
  canObserve: boolean;
}) {
  const { t, locale } = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const items: SearchItem[] = [
    { id: 'assistant', label: 'Assistant', description: 'Return to your conversation', group: 'Pages', icon: 'sparkles', choose: () => onNavigate({ page: 'assistant', view: 'overview' }) },
    ...(canObserve ? operationViews : []).map((view): SearchItem => ({ id: view.id, label: view.label, description: 'Observability', group: 'Pages', icon: view.icon,
      choose: () => onNavigate({ page: 'observability', view: view.id }) })),
    { id: 'new', label: 'New chat', description: 'Start a new conversation', group: 'Actions', icon: 'plus', disabled: busy, choose: () => onSelectRun(null) },
    { id: 'guide', label: 'Quick guide', description: 'Usage and keyboard shortcuts', group: 'Actions', icon: 'book', choose: onGuide },
    ...history.runs.map((run): SearchItem => ({ id: `run-${run.id}`, label: run.prompt, description: 'Saved conversation', group: 'Recent conversations', icon: 'chat', disabled: busy, choose: () => onSelectRun(run.id) })),
  ];
  const filtered = items.filter((item) => !item.disabled && `${item.id.startsWith('run-') ? item.label : t(item.label)} ${t(item.label)} ${t(item.description)}`.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
  const selected = Math.min(active, Math.max(0, filtered.length - 1));
  useEffect(() => {
    if (open) { setQuery(''); setActive(0); dialog.current?.showModal(); }
    else dialog.current?.close();
  }, [open]);
  useEffect(() => {
    if (open) document.getElementById(`quick-search-option-${selected}`)?.scrollIntoView({ block: 'nearest' });
  }, [selected, query, open]);
  function dismiss() {
    setQuery('');
    setActive(0);
    dialog.current?.close();
    onClose();
  }
  function choose(item: SearchItem) {
    dismiss();
    item.choose();
  }
  return <dialog ref={dialog} className="quick-search" aria-labelledby="quick-search-title"
    onClose={() => { if (!dialog.current?.open) onClose(); }} onCancel={(event) => { event.preventDefault(); dismiss(); }}
    onClick={(event) => { if (event.target === event.currentTarget) dismiss(); }}>
    <div className="quick-search-content">
      <h2 id="quick-search-title" className="visually-hidden">{t("Quick search")}</h2>
      <div className="quick-search-input"><Icon name="search" size={21} />
        <input autoFocus role="combobox" aria-label={t("Search pages and conversations")} placeholder={t("Search pages and conversations…")}
          value={query} aria-autocomplete="list" aria-controls="quick-search-results" aria-expanded="true"
          aria-activedescendant={filtered.length ? `quick-search-option-${selected}` : undefined}
          onChange={(event) => { setQuery(event.target.value); setActive(0); }}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) return;
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
              event.preventDefault();
              if (filtered.length) setActive((selected + (event.key === 'ArrowDown' ? 1 : -1) + filtered.length) % filtered.length);
            }
            if (event.key === 'Enter' && filtered[selected]) { event.preventDefault(); choose(filtered[selected]); }
          }} />
        <button className="icon-button" type="button" aria-label={t("Close quick search")} onClick={dismiss}><Icon name="close" size={18} /></button>
      </div>
      <div className="quick-search-results" id="quick-search-results" role="listbox" aria-label={t("Search results")}>
        {filtered.map((item, index) => <div key={item.id} role="presentation">
          {(index === 0 || filtered[index - 1].group !== item.group) && <p className="quick-search-group" role="presentation">{t(item.group)}</p>}
          <button type="button" role="option" id={`quick-search-option-${index}`} aria-selected={index === selected} tabIndex={-1}
            className="quick-search-option" onMouseMove={() => setActive(index)} onClick={() => choose(item)}>
            <Icon name={item.icon} size={19} /><span><strong>{item.id.startsWith('run-') ? item.label : t(item.label)}</strong><small>{t(item.description)}</small></span>
            {index === selected && <kbd aria-hidden="true">{t("Enter")}</kbd>}
          </button>
        </div>)}
      </div>
      {filtered.length === 0 && <p className="quick-search-empty" role="status">{t("No matching pages or conversations.")}</p>}
      <footer><span><kbd>↑</kbd><kbd>↓</kbd>{t(" Navigate")}</span><span><kbd>{t("Enter")}</kbd>{t(" Open")}</span><span><kbd>{t("Esc")}</kbd>{t(" Close")}</span></footer>
    </div>
  </dialog>;
}
