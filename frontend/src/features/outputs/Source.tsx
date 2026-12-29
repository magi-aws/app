import { Fragment } from 'react';

// Highlight only complete tokens. Keep the exact source text selectable.
const tokens = /("(?:[^"\\]|\\.)*"|#.*|\/\/.*|\b(?:resource|provider|variable|output|terraform|data|locals|true|false|null)\b)/g;

export function Source({ text, label }: { text: string; label?: string }) {
  return <pre aria-label={label} className="code source" tabIndex={0}><code>{text.split('\n').map((line, index) =>
    <Fragment key={index}>{index > 0 && '\n'}<span className="source-line">{line.split(tokens).map((part, i) =>
      i % 2 === 0 ? part : <span key={i} className={part.startsWith('"') ? 'literal' : /^[#/]/.test(part) ? 'comment' : 'keyword'}>{part}</span>
    )}</span></Fragment>
  )}</code></pre>;
}
