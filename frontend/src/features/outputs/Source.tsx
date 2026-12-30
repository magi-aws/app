import { Fragment, useEffect, useRef } from "react";
import type { SourceBlock } from "../../lib/api";

// Highlight only complete tokens. Keep the exact source text selectable.
const tokens = /("(?:[^"\\]|\\.)*"|#.*|\/\/.*|\b(?:(?:aws|var|local|data|module|each)_?\w*(?:\.\w+)+)|\b(?:resource|provider|variable|output|terraform|data|locals|true|false|null)\b|\b\d+(?:\.\d+)?\b)/g;

function highlight(line: string, yaml = false): React.ReactNode {
  const key = yaml && /^(\s*(?:- )?)([\w:.]+)(?=:(?:\s|$))/.exec(line);
  if (key) return <>{key[1]}<span className="keyword">{key[2]}</span>{highlight(line.slice(key[0].length))}</>;
  const name = !yaml && /^(\s*)([\w-]+)(?=\s*=[^=])/.exec(line);
  if (name) return <>{name[1]}<span className="attribute">{name[2]}</span>{highlight(line.slice(name[0].length))}</>;
  return line.split(tokens).map((part, i) =>
    i % 2 === 0 ? part : <span key={i} className={part.startsWith('"') ? 'literal' : /^[#/]/.test(part) ? 'comment' : /^\d/.test(part) ? 'number' : part.includes('.') ? 'reference' : 'keyword'}>{part}</span>
  );
}

export function Source({ text, label, first = 1, blocks = [], active, onSelect, yaml = false }: {
  text: string; label?: string; first?: number; blocks?: SourceBlock[];
  yaml?: boolean; active?: Pick<SourceBlock, 'start_line' | 'end_line'> & Partial<SourceBlock>; onSelect?: (block: SourceBlock) => void;
}) {
  const pre = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (!active || !pre.current) return;
    const start = pre.current.querySelector<HTMLElement>('.highlight');
    if (!start) return;
    const element = pre.current;
    const reveal = () => {
      element.scrollLeft = 0;
      element.scrollTop += start.getBoundingClientRect().top - element.getBoundingClientRect().top - element.clientHeight / 4;
    };
    reveal();
    start.querySelector<HTMLButtonElement>('button[aria-current="true"]')?.focus({ preventScroll: true });
    const observer = new ResizeObserver(reveal);
    observer.observe(element);
    return () => observer.disconnect();
  }, [active]);

  return <pre ref={pre} aria-label={label} className="code source" tabIndex={0}
    style={{ counterReset: 'line ' + (first - 1) }}><code>{text.split('\n').map((line, index, lines) => {
    const number = first + index;
    const selected = active && number >= active.start_line && number <= active.end_line;
    const declarations = blocks.filter(block => block.start_line === number);
    const chars = declarations.length ? Array.from(line) : [];
    let cursor = 0;
    return <span key={index} className={'source-line' + (selected ? ' highlight' : '')}>
      {declarations.map(block => {
        const start = block.start_column - 1;
        const prefix = chars.slice(cursor, start).join('');
        cursor = block.end_line === number ? block.end_column - 1 : chars.length;
        return <Fragment key={block.address}>{highlight(prefix)}<button className="declaration" type="button"
          aria-label={block.address} aria-current={block.address === active?.address} onClick={() => onSelect?.(block)}>{highlight(chars.slice(start, cursor).join(''))}</button></Fragment>;
      })}{highlight(cursor ? chars.slice(cursor).join('') : line, yaml)}{index < lines.length - 1 && '\n'}
    </span>;
  })}</code></pre>;
}
