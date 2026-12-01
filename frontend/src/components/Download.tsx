import { useState, type ReactNode } from 'react';
import { downloadArtifact } from '../lib/api';
import { useI18n } from '../lib/i18n';

/** Fetch through the authenticated API before handing a local Blob to the browser. */
export function Download({ href, children, className = '', label }: {
  href?: string; children: ReactNode; className?: string; label?: string;
}) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  if (!href) return null;
  return <span className="download-control"><a className={`button secondary ${className}`} href={href} download
    aria-label={label} aria-disabled={busy} aria-busy={busy} onClick={async (event) => {
      event.preventDefault();
      if (busy) return;
      setBusy(true); setFailed(false);
      try {
        const { blob, filename } = await downloadArtifact(href);
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url; link.download = filename; document.body.append(link); link.click(); link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch { setFailed(true); }
      finally { setBusy(false); }
    }}>{busy ? t('Downloading…') : children}</a>
    {failed && <small role="alert">{t('Download failed. Select download to try again.')}</small>}
  </span>;
}
