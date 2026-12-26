import { useRef, type ReactNode } from 'react';
import { Dialog, DialogContent } from '../../components/arc/dialog/dialog';
import { useI18n } from '../../lib/i18n';

export function ConsoleDialog({ open, onOpenChange, title, description, children, className = '' }: {
  open: boolean; onOpenChange: (open: boolean) => void; title: string;
  description?: string; children: ReactNode; className?: string;
}) {
  const { t } = useI18n();
  const opener = useRef<HTMLElement | null>(null);
  const wasOpen = useRef(false);
  // Capture before descendants mount: their autofocus can run before Radix's open event.
  if (open && !wasOpen.current) opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  wasOpen.current = open;
  return <Dialog open={open} onOpenChange={onOpenChange}>
    <DialogContent {...(description ? {} : { 'aria-describedby': undefined })}
      title={title} description={description} closeLabel={t('Close dialog')}
      container={document.querySelector<HTMLElement>('.ops-app')}
      className={`console-dialog ${className}`}
      onCloseAutoFocus={event => {
        event.preventDefault();
        if (document.querySelector('[role="dialog"][data-state="open"]')) return;
        const target = [opener.current, document.querySelector<HTMLElement>('.console-top-search'), document.querySelector<HTMLElement>('.console-search-trigger')]
          .find(element => element?.isConnected && element.getClientRects().length > 0 && getComputedStyle(element).visibility !== 'hidden');
        target?.focus({ preventScroll: true });
      }}>
      {children}
    </DialogContent>
  </Dialog>;
}
