import { Fragment } from 'react';
import { placeName } from '../lib/words';

function inline(text: string) {
  return text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g).map((part, index) =>
    part.startsWith('**') && part.endsWith('**') ? <strong key={index}>{part.slice(2, -2)}</strong>
      : part.startsWith('`') && part.endsWith('`') ? <code key={index}>{part.slice(1, -1)}</code>
        : <Fragment key={index}>{part}</Fragment>);
}

/** Format common chat emphasis and code blocks; all source remains escaped React text. */
export function MessageBody({ text, summary }: { text: string; summary?: boolean }) {
  return <div className="message-body">{text.split(/(```[\s\S]*?```)/g).filter((part) => part.trim()).map((part, index) => {
    if (part.startsWith('```') && part.endsWith('```')) {
      const content = part.slice(3, -3).replace(/^(?:hcl|terraform|tf|json|bash|sh|python)?\s*\n/, '');
      return <pre key={index} className="message-code" tabIndex={0}><code>{content.trimEnd()}</code></pre>;
    }
    return part.trim().split(/\n{2,}/).map((paragraph, position) => {
      const key = index + '-' + position;
      const group = summary && paragraph.match(/^(You chose|Defaults|Bạn đã chọn|Mặc định) — (.+)\.$/);
      if (group) {
        const rows = group[2].split(/, (?=[^,=]+ = )/).map(row => row.match(/^(.+?) = (.+)$/));
        if (rows.every(Boolean)) return <section key={key} className="choice-summary">
          <strong className={/^(Defaults|Mặc định)$/.test(group[1]) ? 'default-badge' : ''}>{group[1]}</strong>
          <dl>{rows.map((row, i) => row && <div key={i}><dt>{row[1]}</dt><dd>{placeName(row[2], /^[A-Z]/.test(group[1]) && !/^(Bạn|Mặc)/.test(group[1]) ? 'en' : 'vi')}</dd></div>)}</dl>
        </section>;
      }
      const lines = paragraph.split('\n');
      if (lines.every(line => /^[-*] /.test(line))) return <ul key={key}>{lines.map((line, i) => <li key={i}>{inline(line.slice(2))}</li>)}</ul>;
      return <p key={key}>{inline(paragraph)}</p>;
    });
  })}</div>;
}
