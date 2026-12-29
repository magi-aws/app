/** The MAGI mark: three ribbons, one per role, that overlap into an M. Colours follow the theme. */
export function BrandMark({ size = 24 }: { size?: number }) {
  return <svg className="brand-symbol" width={size} height={size} viewBox="3 3 42 42" fill="none"
    strokeWidth="9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path className="brand-link" d="M10 12 24 28 38 12" />
    <path className="brand-left" d="M10 36V12" />
    <path className="brand-right" d="M38 12V36" />
  </svg>;
}
