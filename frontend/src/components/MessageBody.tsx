import { Fragment } from 'react';
import { placeName } from '../lib/words';

function inline(text: string) {
  return text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\(https:\/\/docs\.aws\.amazon\.com\/[^)\s]+\))/g).map((part, index) => {
    // Only AWS documentation becomes a link; any other address stays plain text.
    const link = /^\[([^\]]+)\]\((https:\/\/docs\.aws\.amazon\.com\/[^)\s]+)\)$/.exec(part);
    if (link) return <a key={index} href={link[2]} target="_blank" rel="noreferrer">{link[1]}</a>;
    return part.startsWith('**') && part.endsWith('**') ? <strong key={index}>{part.slice(2, -2)}</strong>
      : part.startsWith('`') && part.endsWith('`') ? <code key={index}>{part.slice(1, -1)}</code>
        : <Fragment key={index}>{part}</Fragment>;
  });
}

function parseChoices(paragraph: string) {
  const match = paragraph.match(/^(You chose|Defaults|Bạn đã chọn|Mặc định) — (.+)\.$/);
  if (!match) return;
  const rows = match[2].split(/, (?=[^,=]+ = )/).map(row => row.match(/^(.+?) = (.+)$/));
  if (rows.every(row => row !== null)) return { label: match[1], rows };
}

/** Keep the original explanation and defaults available with the selected values. */
export function MessageBody({ text, summary }: { text: string; summary?: boolean }) {
  const [first, ...rest] = text.split(/\n{2,}/);
  const groups = summary ? rest.map(parseChoices).filter(group => group !== undefined) : [];
  if (!groups.length) return <div className="message-body"><Paragraphs text={text} /></div>;

  const language = /^(Bạn|Mặc)/.test(groups[0].label) ? 'vi' : 'en';
  const values = groups.flatMap(group => group.rows.map(row => row[2]));
  const region = values.find(value => placeName(value, language) !== value);
  const size = values.find(value => /^[a-z]\d\w*\./.test(value));
  const protocol = values.map(value => value.match(/\bHTTPS?\b/i)?.[0]).find(Boolean);
  const preview = [region && placeName(region, language).split(' (')[0], size, protocol].filter(Boolean);
  return <div className="message-body">
    <Paragraphs text={first} />
    <details className="choices">
      <summary><span>{(preview.length ? preview : values.slice(0, 2)).join(', ')}</span> · {language === 'vi' ? 'Xem lựa chọn' : 'View choices'}</summary>
      {groups.map(({ label, rows }, index) => <section key={index} className="choice-summary">
        <strong className={/^(Defaults|Mặc định)$/.test(label) ? 'default-badge' : ''}>{label}</strong>
        <dl>{rows.map((row, i) => <div key={i}><dt>{row[1]}</dt><dd>{placeName(row[2], language)}</dd></div>)}</dl>
      </section>)}
      <Paragraphs text={rest.filter(paragraph => !parseChoices(paragraph)).join('\n\n')} />
    </details>
  </div>;
}

/** Format common chat emphasis and code blocks; all source remains escaped React text. */
function Paragraphs({ text }: { text: string }) {
  return <>{text.split(/(```[\s\S]*?```)/g).filter((part) => part.trim()).map((part, index) => {
    if (part.startsWith('```') && part.endsWith('```')) {
      const content = part.slice(3, -3).replace(/^(?:hcl|terraform|tf|json|bash|sh|python)?\s*\n/, '');
      return <pre key={index} className="message-code" tabIndex={0}><code>{content.trimEnd()}</code></pre>;
    }
    return part.trim().split(/\n{2,}/).map((paragraph, position) => {
      const key = index + '-' + position;
      const lines = paragraph.split('\n');
      if (lines.every(line => /^[-*] /.test(line))) return <ul key={key}>{lines.map((line, i) => <li key={i}>{inline(line.slice(2))}</li>)}</ul>;
      return <p key={key}>{inline(paragraph)}</p>;
    });
  })}</>;
}
