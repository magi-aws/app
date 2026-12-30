import { useEffect, useState } from 'react';
import { useI18n } from '../../lib/i18n';
import type { FormAnswer, Question } from '../../lib/api';

export function AppQuestions({ fields, send, storageKey }: {
  fields: Question[]; storageKey: string; send: (text: string, rows: FormAnswer[]) => void;
}) {
  const vi = useI18n().language === 'vi';
  const plan = fields[0].id === 'plan';
  const key = 'magi.app.' + storageKey;
  const [values, setValues] = useState<Record<string, string[]>>(() => {
    try {
      const stored = sessionStorage.getItem(key);
      if (stored) return JSON.parse(stored);
    } catch { /* Storage may be disabled. */ }
    return Object.fromEntries(fields.map(q => [q.id, q.selected ?? []]));
  });
  useEffect(() => {
    try { sessionStorage.setItem(key, JSON.stringify(values)); } catch { /* In-memory only. */ }
  }, [key, values]);
  const visible = fields.filter(q => !values.needs?.includes('pages') || ['needs', 'region'].includes(q.id));
  const pending = visible.filter(q => !q.confirmed && q.id !== 'priorities');
  const answered = pending.filter(q => values[q.id]?.length).length;
  const label = (q: Question) => q.options.filter(o => values[q.id]?.includes(o.value)).map(o => o.label).join(', ');
  function choices(q: Question) {
    return <div className="survey-options">{q.options.map(o => {
      const checked = values[q.id]?.includes(o.value);
      const multi = q.id === 'needs' || q.id === 'priorities';
      return <label key={o.value} className={o.value === 'unknown' ? 'quiet' : ''}>
        <input type={multi ? 'checkbox' : 'radio'} name={q.id} checked={!!checked} onChange={() => {
          const rest = (values[q.id] ?? []).filter(v => !['pages', 'unknown', o.value].includes(v));
          setValues({ ...values, [q.id]: multi && checked ? values[q.id].filter(v => v !== o.value)
            : multi && !['pages', 'unknown'].includes(o.value) ? [...rest, o.value] : [o.value] });
        }} />
        <span>{o.label}
          {q.selected?.includes(o.value) && !q.confirmed && <small>{q.inferred ? vi ? 'Mình đoán' : 'My guess' : vi ? 'Bạn đã nói' : 'You said'}</small>}
          {o.recommended && <strong className="default-badge">{vi ? 'Gợi ý' : 'Suggested'}</strong>}
          {o.description && <small>{o.description}</small>}
        </span>
      </label>;
    })}</div>;
  }
  return <form className={'survey survey-form app-questions' + (plan ? ' plan-options' : '')}
    aria-label={vi ? 'Thiết kế ứng dụng' : 'App design'} onSubmit={event => {
      event.preventDefault();
      if (answered !== pending.length) return;
      const rows = visible.filter(q => values[q.id]?.length);
      send(rows.map(label).join(' · '), rows.map(q => ({
        field: q.id, ids: values[q.id], custom: '', chosen_by_magi: false,
      })));
    }}>
    {!plan && <div className="survey-progress"><progress value={answered} max={pending.length} />{answered}/{pending.length}</div>}
    <div className="app-facts">{visible.filter(q => q.confirmed).map(q =>
      <details key={q.id}><summary>{vi ? 'Bạn đã nói' : 'You said'} · {label(q)}</summary>{choices(q)}</details>)}</div>
    {pending.map(q => <fieldset key={q.id}>
      <legend><h2>{q.prompt}</h2></legend>
      <p>{q.reason}</p>
      {choices(q)}
    </fieldset>)}
    {visible.filter(q => q.id === 'priorities').map(q => <details key={q.id}>
      <summary>{q.prompt}</summary><p>{q.reason}</p>{choices(q)}
    </details>)}
    <div className="survey-actions"><button className="button primary" disabled={answered !== pending.length}>
      {plan ? vi ? 'Dùng mẫu có sẵn để thử' : 'Use the available test template'
        : vi ? 'Đúng rồi, tiếp tục' : 'Looks right, continue'}
    </button></div>
  </form>;
}
