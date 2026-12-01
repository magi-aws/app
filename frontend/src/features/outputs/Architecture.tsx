import { Download } from '../../components/Download';
import { useI18n } from '../../lib/i18n';
import { useEffect, useRef, useState } from 'react';
import type { ContextRef, DiagramGraph } from '../../lib/api';
import { ResourceInspector } from './ResourceInspector';
import { Icon } from '../../components/Icon';

export function ArchitectureCanvas({ runId, xml, download, graph, onAttach, onAsk }: {
  runId: string; xml: string; download: string; graph?: DiagramGraph; onAttach: (ref: ContextRef) => void;
  onAsk: (ref: ContextRef, question: string) => void;
}) {
  const { t, locale } = useI18n();
  const frame = useRef<HTMLIFrameElement>(null);
  const [size, setSize] = useState<{ width: number; height: number }>();
  const [viewportWidth, setViewportWidth] = useState(0);
  const [error, setError] = useState(false);
  const [selection, setSelection] = useState('');
  const selected = graph?.nodes.find((node) => node.id === selection);
  const hasConnectors = graph?.edges?.some((edge) => edge.kind !== 'contains');
  useEffect(() => {
    frame.current?.contentWindow?.postMessage({ type: 'magi.drawio.select', id: selection }, location.origin);
  }, [selection]);

  useEffect(() => {
    function receive(event: MessageEvent) {
      if (event.origin !== location.origin || event.source !== frame.current?.contentWindow || !event.data) return;
      if (event.data.type === 'magi.drawio.rendered' && event.data.width > 0 && event.data.height > 0) {
        setSize({ width: event.data.width, height: event.data.height });
      }
      if (event.data.type === 'magi.drawio.error') setError(true);
      if (event.data.type === 'magi.drawio.cell' && typeof event.data.id === 'string') {
        setSelection(event.data.id === 'vpc-icon' ? 'aws_vpc.app' : event.data.id.replace(/:cidr$/, ''));
      }
    }
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
  }, []);

  useEffect(() => {
    if (!frame.current) return;
    const observer = new ResizeObserver(([entry]) => setViewportWidth(entry.contentRect.width));
    observer.observe(frame.current);
    return () => observer.disconnect();
  }, []);

  function send(data: object) {
    frame.current?.contentWindow?.postMessage(data, location.origin);
  }

  const height = size && viewportWidth
    ? Math.max(184, Math.ceil(size.height * Math.min(1, (viewportWidth - 36) / size.width) + 48))
    : undefined;

  return (
    <>
      <div className="canvas-tools" aria-label={t("Architecture controls")}>
        {graph?.nodes.length ? <select aria-label={t("Select resource")} value={selected?.id ?? ''} onChange={(event) => setSelection(event.target.value)}>
          <option value="">{t("Select resource")}</option>
          {graph.nodes.map((node) => <option key={node.id} value={node.id}>{node.id}</option>)}
        </select> : null}
        <div className="zoom-controls">
          <button type="button" aria-label={t("Zoom out")} disabled={!size} onClick={() => send({ type: 'magi.drawio.zoom', action: 'out' })}>−</button>
          <button type="button" aria-label={t("Zoom in")} disabled={!size} onClick={() => send({ type: 'magi.drawio.zoom', action: 'in' })}>+</button>
          <button type="button" disabled={!size} onClick={() => send({ type: 'magi.drawio.zoom', action: 'fit' })}>{t("Fit")}</button>
        </div>
        <Download href={download} className="diagram-download">{t("Download .drawio")}</Download>
      </div>
      {error && <p className="card-note muted" role="alert">{t("The preview could not load. You can download the original Draw.io file.")}</p>}
      <iframe ref={frame} className="drawio-frame" title={t("AWS architecture canvas")} src="/assets/drawio/viewer.html" style={{ height }}
        onLoad={() => send({ type: 'magi.drawio.open', xml })} />
      <p className="diagram-legend"><Icon name="chat" size={14} />{t("Click a resource, then ")}<strong>{t("Ask MAGI")}</strong>{t(" to explore it.")}{hasConnectors && t(' Dashed arrows show Terraform references.')}</p>
      {selected && <ResourceInspector key={`${runId}:${selected.id}`} runId={runId} node={selected}
        onSelect={setSelection} onAttach={onAttach} onAsk={onAsk} onClose={() => setSelection('')} />}
      <details className="xml-source"><summary>{t("Draw.io XML")}</summary><pre className="code" tabIndex={0}><code>{xml}</code></pre></details>
    </>
  );
}

export function ArchitecturePlaceholder({ failed, onStart }: { failed: boolean; onStart: () => void }) {
  const { t, locale } = useI18n();
  return <div className="architecture-empty">
    <div className="architecture-empty-canvas" aria-hidden="true"><span><Icon name="layers" size={34} /></span></div>
    <strong>{failed ? t("No architecture generated") : t("Your infrastructure starts here")}</strong>
    <p>{failed ? t("Review the run error in the conversation, then adjust your request.") : t("Describe a workload in the assistant. Your architecture diagram will appear after the design is generated.")}</p>
    <button className="button secondary" type="button" onClick={onStart}><Icon name="chat" size={16} />{failed ? t("Return to assistant") : t("Describe infrastructure")}</button>
    <div className="output-formats"><span>{t("Draw.io diagram")}</span><span>{t("Terraform source")}</span><span>{t("Verification report")}</span></div>
  </div>;
}
