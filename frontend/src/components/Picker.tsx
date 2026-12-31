import { useId, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Icon } from './Icon';

type Option = [string, string];

type PickerProps = {
  label: string; value: string; options: Option[]; onChange: (value: string) => void;
  disabled?: boolean; children?: ReactNode;
};

/** Short preference lists fit directly in the settings popover. */
export function Preference({ label, value, options, onChange }: PickerProps) {
  return <fieldset className="preference" onKeyDown={event => {
    const buttons = event.currentTarget.querySelectorAll('button');
    const index = event.key === 'Home' ? 0 : event.key === 'End' ? options.length - 1
      : options.findIndex(([, name]) => name.toLowerCase().startsWith(event.key.toLowerCase()));
    if (index >= 0) { event.preventDefault(); buttons[index].focus(); }
  }}>
    <legend>{label}</legend>
    {options.map(([key, name]) => <button className="button secondary" key={key} type="button" value={key}
      aria-pressed={key === value} onClick={() => onChange(key)}>{name}</button>)}
  </fieldset>;
}

export function Picker({ label, value, options, onChange, disabled, children }: PickerProps) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const search = useRef({ text: '', time: 0 });
  const [active, setActive] = useState(-1);
  const selected = options.findIndex(([key]) => key === value);
  const open = active >= 0;
  const bounds = open ? trigger.current?.getBoundingClientRect() : undefined;
  function move(index: number) {
    setActive(index);
    requestAnimationFrame(() => document.getElementById(id + index)?.scrollIntoView({ block: 'nearest' }));
  }
  function choose(index: number) {
    setActive(-1);
    onChange(options[index][0]);
  }
  return <>
    <button ref={trigger} className="picker" type="button" role="combobox" disabled={disabled}
      aria-label={label} title={label} aria-expanded={open} aria-controls={open ? id : undefined}
      aria-activedescendant={open ? id + active : undefined} value={value}
      onBlur={() => setActive(-1)} onClick={() => move(open ? -1 : Math.max(selected, 0))}
      onKeyDown={event => {
        const { key } = event;
        if (key === 'Escape' && open) { event.stopPropagation(); setActive(-1); }
        else if (key === 'Enter' || key === ' ') open ? choose(active) : move(Math.max(selected, 0));
        else if (key === 'Home') move(0);
        else if (key === 'End') move(options.length - 1);
        else if (key === 'ArrowDown' || key === 'ArrowUp') {
          move(Math.max(0, Math.min(options.length - 1, (open ? active : selected) + (key === 'ArrowDown' ? 1 : -1))));
        } else if (key.length === 1 && !event.metaKey && !event.ctrlKey && !event.altKey) {
          const now = Date.now();
          const text = (now - search.current.time < 600 ? search.current.text : '') + key.toLowerCase();
          search.current = { text, time: now };
          const index = options.findIndex(([, name]) => name.toLowerCase().startsWith(text));
          if (index >= 0) move(index);
        } else return;
        event.preventDefault();
      }}>
      {children}<span>{options[selected]?.[1] ?? label}</span><Icon name="chevron" size={12} />
    </button>
    {bounds && createPortal(<div className="picker-menu" id={id} role="listbox" aria-label={label}
      style={{ left: Math.max(0, Math.min(bounds.left, innerWidth - Math.max(280, bounds.width))), minWidth: bounds.width,
        ...(bounds.bottom < innerHeight / 2 ? { top: bounds.bottom + 6 } : { bottom: innerHeight - bounds.top + 6 }) }}
      onMouseDown={event => event.preventDefault()}>
      {options.map(([key, name], index) => <div key={key} id={id + index} role="option"
        aria-selected={key === value} data-value={key} data-active={active === index}
        onClick={() => choose(index)}>{name}{key === value && <Icon name="check" size={14} />}</div>)}
    </div>, document.body)}
  </>;
}
