import { useId } from 'react';

/** The MAGI mark: a cloud (AWS) with a prompt (code) and a spark (AI). */
export function BrandMark({ size = 24 }: { size?: number }) {
  const id = useId();
  return <svg className="brand-symbol" width={size} height={size} viewBox="2 -1 46 46" fill="none" aria-hidden="true">
    <defs>
      <mask id={`${id}m`}><rect width="48" height="48" fill="#fff" /><circle cx="38.5" cy="11.5" r="9.2" fill="#000" /></mask>
    </defs>
    <path className="brand-cloud" mask={`url(#${id}m)`} d="M14 40a10.5 10.5 0 0 1-1.6-20.9A13 13 0 0 1 37.2 18.6 11 11 0 0 1 36 40Z" />
    <path className="brand-prompt" strokeWidth="4.2" strokeLinecap="round" strokeLinejoin="round" d="M16 22 22.5 28.5 16 35M26.5 35h7" />
    <path className="brand-spark" strokeLinejoin="round" d="M38.5 3.9Q39.72 10.28 46.1 11.5Q39.72 12.72 38.5 19.1Q37.28 12.72 30.9 11.5Q37.28 10.28 38.5 3.9Z" />
  </svg>;
}
