import { Download } from '../../components/Download';
import { useI18n } from '../../lib/i18n';
import { useEffect, useRef, useState } from 'react';
import type { ContextRef, DiagramGraph } from '../../lib/api';
import { ResourceInspector } from './ResourceInspector';
import { Icon } from '../../components/Icon';
import { useDiagramExport } from './diagram-export';

export function ArchitectureCanvas({ runId, xml, download, graph, onAttach, onAsk }: {
  runId: string; xml: string; download: string; graph?: DiagramGraph; onAttach: (ref: ContextRef) => void;
  onAsk: (ref: ContextRef, question: string) => void;
}) {
  const { t } = useI18n();
  const frame = useRef<HTMLIFrameElement>(null);
  const [ready, setReady] = useState(false);
  const [format, setFormat] = useState<'drawio' | 'png' | 'svg'>('png');
  const [details, setDetails] = useState(false);
  const exports = useDiagramExport(frame);
  const [error, setError] = useState(false);
  const [selection, setSelection] = useState('');
  const selected = graph?.nodes.find((node) => node.id === selection && node.type !== 'internet');
  const hasTraffic = graph?.edges?.some((edge) => edge.kind === 'traffic');
  useEffect(() => {
    frame.current?.contentWindow?.postMessage({ type: 'magi.drawio.select', id: selection }, location.origin);
  }, [selection]);

  useEffect(() => {
    function receive(event: MessageEvent) {
      if (event.origin !== location.origin || event.source !== frame.current?.contentWindow || !event.data) return;
      if (event.data.type === 'magi.drawio.rendered' && event.data.width > 0 && event.data.height > 0) {
        setReady(true);
      }
      if (event.data.type === 'magi.drawio.details') setDetails(event.data.visible === true);
      if (event.data.type === 'magi.drawio.error') setError(true);
      if (event.data.type === 'magi.drawio.cell' && typeof event.data.id === 'string') {
        setSelection(event.data.id === 'vpc-icon' ? 'aws_vpc.app' : event.data.id.replace(/:cidr$/, ''));
      }
    }
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
  }, []);

  function send(data: object) {
    frame.current?.contentWindow?.postMessage(data, location.origin);
  }

  return (
    <>
      <div className="canvas-tools" aria-label={t("Architecture controls")}>
        {graph?.nodes.length ? <select aria-label={t("Select resource")} value={selected?.id ?? ''} onChange={(event) => setSelection(event.target.value)}>
          <option value="">{t("Select resource")}</option>
          {graph.nodes.filter((node) => node.type !== 'internet').map((node) => <option key={node.id} value={node.id}>{node.id}</option>)}
        </select> : null}
        <div className="zoom-controls">
          <button type="button" aria-label={t("Zoom out")} disabled={!ready} onClick={() => send({ type: 'magi.drawio.zoom', action: 'out' })}>−</button>
          <button type="button" aria-label={t("Zoom in")} disabled={!ready} onClick={() => send({ type: 'magi.drawio.zoom', action: 'in' })}>+</button>
          <button type="button" disabled={!ready} onClick={() => send({ type: 'magi.drawio.zoom', action: 'fit' })}>{t("Fit")}</button>
        </div>
      </div>
      <div className="diagram-actions">
        <button type="button" className="button secondary" disabled={!ready || exports.busy} aria-pressed={details} onClick={() => {
          setDetails(!details); send({ type: 'magi.drawio.details', visible: !details, id: selection });
        }}>{t("Show configuration")}</button>
        <div className="diagram-export">
          <select aria-label={t("Export format")} value={format} disabled={exports.busy} onChange={(event) => setFormat(event.target.value as typeof format)}>
            <option value="png">PNG</option><option value="svg">SVG</option><option value="drawio">Draw.io</option>
          </select>
          {format === 'drawio' ? <Download href={download} className="diagram-download">{t("Download .drawio")}</Download>
            : <button className="button secondary" type="button" disabled={!ready || exports.busy} onClick={() => void exports.download(format)}>{t(exports.busy ? 'Exporting…' : 'Download image')}</button>}
          <button className="button secondary" type="button" disabled={!ready || exports.busy} onClick={() => void exports.copy()}>{t("Copy image")}</button>
        </div>
      </div>
      {exports.notice && <p className="card-note muted" role="status">{t(exports.notice)}</p>}
      {error && <p className="card-note muted" role="alert">{t("The preview could not load. You can download the original Draw.io file.")}</p>}
      <iframe ref={frame} className="drawio-frame" title={t("AWS architecture canvas")} src="/assets/drawio/viewer.html"
        onLoad={() => send({ type: 'magi.drawio.open', xml })} />
      <p className="diagram-legend"><Icon name="chat" size={14} />{t("Click a resource, then ")}<strong>{t("Ask MAGI")}</strong>{t(" to explore it.")}{hasTraffic && t(' Blue arrows show configured requests and responses; runtime connectivity is not verified.')}{details && t(' Dashed arrows show Terraform references.')}</p>
      {selected && <ResourceInspector key={`${runId}:${selected.id}`} runId={runId} node={selected}
        onSelect={setSelection} onAttach={onAttach} onAsk={onAsk} onClose={() => setSelection('')} />}
      <details className="xml-source"><summary>{t("Draw.io XML")}</summary><pre className="code" tabIndex={0}><code>{xml}</code></pre></details>
    </>
  );
}

export function ArchitecturePlaceholder({ failed, onStart }: { failed: boolean; onStart: () => void }) {
  const { t, locale } = useI18n();
  return <div className="architecture-empty">
    <div className="architecture-empty-canvas" aria-hidden="true">
      <span className="blueprint-node blueprint-node-cloud"><Icon name="cloud" size={22} /></span>
      <span className="blueprint-connector" />
      <div className="blueprint-branches"><span className="blueprint-node"><Icon name="server" size={22} /></span><span className="blueprint-node"><Icon name="bucket" size={22} /></span></div>
    </div>
    <strong>{failed ? t("No architecture generated") : t("Your infrastructure starts here")}</strong>
    <p>{failed ? t("Review the run error in the conversation, then adjust your request.") : t("Describe a workload in the assistant. Your architecture diagram will appear after the design is generated.")}</p>
    <button className="button secondary" type="button" onClick={onStart}><Icon name="chat" size={16} />{failed ? t("Return to assistant") : t("Describe infrastructure")}</button>
    <div className="output-formats"><span><Icon name="layers" size={14} />{t("Draw.io diagram")}</span><span><Icon name="code" size={14} />{t("Terraform source")}</span><span><Icon name="shield" size={14} />{t("Verification report")}</span></div>
  </div>;
}
