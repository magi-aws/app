import { Fragment } from 'react';

function inline(text: string) {
  return text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g).map((part, index) =>
    part.startsWith('**') && part.endsWith('**') ? <strong key={index}>{part.slice(2, -2)}</strong>
      : part.startsWith('`') && part.endsWith('`') ? <code key={index}>{part.slice(1, -1)}</code>
        : <Fragment key={index}>{part}</Fragment>);
}

/** Format common chat emphasis and code blocks; all source remains escaped React text. */
export function MessageBody({ text }: { text: string }) {
  return <div className="message-body">{text.split(/(```[\s\S]*?```)/g).filter((part) => part.trim()).map((part, index) => {
    if (part.startsWith('```') && part.endsWith('```')) {
      const content = part.slice(3, -3).replace(/^(?:hcl|terraform|tf|json|bash|sh|python)?\s*\n/, '');
      return <pre key={index} className="message-code" tabIndex={0}><code>{content.trimEnd()}</code></pre>;
    }
    return <p key={index}>{inline(part.trim())}</p>;
  })}</div>;
}
