import { useEffect, useState } from 'react';
import { useI18n } from '../../lib/i18n';
import type { FormAnswer, Ground, Question } from '../../lib/api';

export function Grounds({ rows }: { rows?: Ground[] }) {
  return rows?.length ? <ul className="grounds">{rows.map(g => <li key={g.url}>
    {g.text} <a href={g.url} target="_blank" rel="noreferrer">{g.title}</a>
  </li>)}</ul> : null;
}

export function AppQuestions({ fields, send, storageKey }: {
  fields: Question[]; storageKey: string; send: (text: string, rows?: FormAnswer[]) => void;
}) {
  const vi = useI18n().language === 'vi';
  const plan = fields[0].id === 'plan';
  const open = fields[0].id === 'kind';
  const [idea, setIdea] = useState('');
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
  const facts = visible.filter(q => q.confirmed);
  const answered = pending.filter(q => values[q.id]?.length).length;
  const changed = (q: Question) => !q.confirmed || values[q.id]?.join() !== q.selected?.join();
  const ready = (open && !!idea.trim()) || (answered === pending.length && visible.some(changed)
    && (!values.needs || values.needs.length > 0));
  const label = (q: Question) => q.options.filter(o => values[q.id]?.includes(o.value)).map(o => o.label).join(', ');
  function choices(q: Question) {
    return <div className="survey-options">{q.options.map(o => {
      const checked = values[q.id]?.includes(o.value);
      const multi = q.id === 'needs' || q.id === 'priorities';
      return <label key={o.value} className={o.value === 'unknown' ? 'quiet' : ''}>
        <input type={multi ? 'checkbox' : 'radio'} name={q.id} checked={!!checked} onChange={() => {
          if (open) setIdea('');
          const rest = (values[q.id] ?? []).filter(v => !['pages', 'unknown', o.value].includes(v));
          setValues({ ...values, [q.id]: multi && checked ? values[q.id].filter(v => v !== o.value)
            : multi && !['pages', 'unknown'].includes(o.value) ? [...rest, o.value] : [o.value] });
        }} />
        <span>{o.label}
          {q.selected?.includes(o.value) && !q.confirmed && <small>{q.inferred ? vi ? 'Mình đoán' : 'My guess' : vi ? 'Bạn đã nói' : 'You said'}</small>}
          {o.recommended && <strong className="default-badge">{vi ? 'Gợi ý' : 'Suggested'}</strong>}
          {o.description && (plan ? o.description.split('\n').map((line, index) =>
            index === 2 ? <small key={line}>{line}</small> : <p key={line}>{line}</p>) : <small>{o.description}</small>)}
        </span>
      </label>;
    })}</div>;
  }
  return <form className={'survey survey-form app-questions' + (plan ? ' plan-options' : '')}
    aria-label={vi ? 'Thiết kế ứng dụng' : 'App design'} onSubmit={event => {
      event.preventDefault();
      if (!ready) return;
      if (open && idea.trim()) return send(idea.trim());
      const rows = visible.filter(q => changed(q) && values[q.id]?.length);
      send(rows.map(label).join(' · '), rows.map(q => ({
        field: q.id, ids: values[q.id], custom: '', chosen_by_magi: false,
      })));
    }}>
    {fields[0].intro && <p>{fields[0].intro}</p>}
    {facts.length > 0 && <details open={!pending.length} className="app-edit">
      <summary>{vi ? 'Sửa' : 'Edit'}</summary>
      {facts.map(q => <fieldset key={q.id}>
        <legend>{changed(q) ? vi ? 'Đã sửa' : 'Edited' : q.inferred ? vi ? 'Mình đoán' : 'My guess' : vi ? 'Bạn đã nói' : 'You said'} · {label(q)}</legend>
        {choices(q)}
      </fieldset>)}
    </details>}
    {pending.map(q => <fieldset key={q.id}>
      <legend><h2>{q.prompt}</h2></legend>
      <p>{q.reason}</p>
      <Grounds rows={q.grounds} />
      {choices(q)}
      {open && <input type="text" aria-label={q.prompt} placeholder={vi ? 'Viết câu trả lời của bạn' : 'Write your answer'}
        value={idea} onChange={event => { setIdea(event.target.value); setValues({ kind: [] }); }} />}
    </fieldset>)}
    {visible.filter(q => q.id === 'priorities').map(q => <details key={q.id}>
      <summary>{q.prompt}</summary><p>{q.reason}</p>{choices(q)}
    </details>)}
    <div className="survey-actions"><button className="button primary" disabled={!ready}>
      {plan ? vi ? 'Tiếp tục' : 'Continue'
        : vi ? 'Đúng rồi, tiếp tục' : 'Looks right, continue'}
    </button></div>
  </form>;
}
