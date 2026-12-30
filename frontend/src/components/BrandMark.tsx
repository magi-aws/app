import { useId } from 'react';

const WRENCH = 'M-1.7-4.6A4.3 4.3 0 0 1-2.3-12V-8.3H2.3V-12A4.3 4.3 0 0 1 1.7-4.6V4.6A4.3 4.3 0 0 1 2.3 12V8.3H-2.3V12A4.3 4.3 0 0 1-1.7 4.6Z';

/** The MAGI mark: a black cloud (AWS), a wrench between code brackets, and a spark (AI). */
export function BrandMark({ size = 24 }: { size?: number }) {
  const id = useId();
  // The inner drawing grows at small sizes, where it would otherwise blur.
  const inner = size < 28 ? 'translate(23.3 29.6) scale(.92)' : 'translate(23 30.6) scale(.68)';
  return <svg className="brand-symbol" width={size} height={size} viewBox="1 -1 47 47" fill="none" aria-hidden="true">
    <defs>
      <mask id={`${id}m`}><rect x="-4" y="-4" width="56" height="56" fill="#fff" /><circle cx="38.5" cy="11.5" r="9.2" fill="#000" /></mask>
      <linearGradient id={`${id}b`} gradientUnits="userSpaceOnUse" x1="-12" y1="0" x2="12" y2="0"><stop stopColor="#b9a3ff" /><stop offset="1" stopColor="#38d5f5" /></linearGradient>
      <linearGradient id={`${id}s`} gradientUnits="userSpaceOnUse" x1="31" y1="4" x2="46" y2="19"><stop stopColor="#8b5cf6" /><stop offset="1" stopColor="#22b8e0" /></linearGradient>
    </defs>
    <path className="brand-cloud" mask={`url(#${id}m)`} d="M14 40a10.5 10.5 0 0 1-1.6-20.9A13 13 0 0 1 37.2 18.6 11 11 0 0 1 36 40Z" />
    <g transform={inner}>
      <path stroke={`url(#${id}b)`} strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" d="M-7-5-12 0-7 5M7-5 12 0 7 5" />
      <path fill="#fff" transform="rotate(18) scale(.82)" d={WRENCH} />
    </g>
    <path className="brand-spark" fill={`url(#${id}s)`} d="M38.5 3.9Q39.72 10.28 46.1 11.5Q39.72 12.72 38.5 19.1Q37.28 12.72 30.9 11.5Q37.28 10.28 38.5 3.9Z" />
  </svg>;
}
