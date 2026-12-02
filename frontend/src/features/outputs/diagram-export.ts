import { useEffect, useRef, useState, type RefObject } from 'react';

export function useDiagramExport(frame: RefObject<HTMLIFrameElement | null>) {
  const pending = useRef(new Map<string, { resolve: (blob: Blob) => void; reject: () => void; timer: number }>());
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');

  useEffect(() => {
    function receive(event: MessageEvent) {
      if (event.origin !== location.origin || event.source !== frame.current?.contentWindow
          || event.data?.type !== 'magi.drawio.exported') return;
      const request = pending.current.get(event.data.requestId);
      if (!request) return;
      clearTimeout(request.timer);
      pending.current.delete(event.data.requestId);
      if (event.data.blob instanceof Blob && ['image/png', 'image/svg+xml'].includes(event.data.blob.type)) request.resolve(event.data.blob);
      else request.reject();
    }
    window.addEventListener('message', receive);
    return () => {
      window.removeEventListener('message', receive);
      for (const request of pending.current.values()) { clearTimeout(request.timer); request.reject(); }
      pending.current.clear();
    };
  }, [frame]);

  function request(format: 'png' | 'svg') {
    return new Promise<Blob>((resolve, reject) => {
      const requestId = crypto.randomUUID();
      const timer = window.setTimeout(() => { pending.current.delete(requestId); reject(); }, 15_000);
      pending.current.set(requestId, { resolve, reject, timer });
      frame.current?.contentWindow?.postMessage({ type: 'magi.drawio.export', format, requestId }, location.origin);
    });
  }

  async function download(format: 'png' | 'svg') {
    if (busy) return;
    setBusy(true); setNotice('');
    try {
      const blob = await request(format);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url; link.download = `architecture.${format}`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setNotice('Diagram downloaded.');
    } catch { setNotice('Could not export the image. You can download the Draw.io file instead.'); }
    finally { setBusy(false); }
  }

  async function copy() {
    if (busy) return;
    setBusy(true); setNotice('');
    try {
      if (!navigator.clipboard?.write || typeof ClipboardItem === 'undefined') throw new Error('Clipboard unavailable');
      // Keep clipboard.write in the click gesture; image rendering resolves asynchronously.
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': request('png') })]);
      setNotice('Image copied.');
    } catch { setNotice('Could not copy the image. Download PNG instead.'); }
    finally { setBusy(false); }
  }

  return { busy, notice, download, copy };
}
