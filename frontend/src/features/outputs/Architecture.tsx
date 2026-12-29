import { AddComponent, EditDialog, useConfiguration } from './Configuration';
import { Picker } from '../../components/Picker';
import { Download } from '../../components/Download';
import { useI18n } from '../../lib/i18n';
import { useCallback, useEffect, useRef, useState } from 'react';
import type { ContextRef, DiagramGraph } from '../../lib/api';
import { ResourceInspector, type SourceProps } from './ResourceInspector';
import { diagramWords, resourceLabels } from '../../lib/words';
import { Icon } from '../../components/Icon';
import { useDiagramExport } from './diagram-export';

export function ArchitectureCanvas({ conversation, proposal, version, onEdited, onInterrupted, runId, xml, download, graph, onAttach, onAsk, selection, setSelection, ...source }: SourceProps & {
  version: number; onInterrupted: () => void; conversation?: string; proposal?: import('../../lib/api').ConversationSnapshot['proposal']; onEdited: () => void; selection: string; setSelection: (node: string) => void;
  runId: string; xml: string; download: string; graph?: DiagramGraph; onAttach: (ref: ContextRef) => void;
  onAsk: (ref: ContextRef, question: string) => void;
}) {
  const { t, language } = useI18n();
  const editor = useConfiguration(runId, version, onEdited, onInterrupted, conversation);
  const received = useRef<typeof proposal>(undefined);
  useEffect(() => {
    if (proposal && proposal !== received.current && editor.schema?.version === proposal.version && !editor.count) {
      received.current = proposal;
      setSelection(proposal.scope);
      editor.propose(proposal.scope, proposal.changes, proposal.reasons);
    }
  }, [proposal, editor.schema]);
  const frame = useRef<HTMLIFrameElement>(null);
  const [cropped, setCropped] = useState(false);
  const [ready, setReady] = useState(false);
  const [format, setFormat] = useState<'drawio' | 'png' | 'svg'>('png');
  const [details, setDetails] = useState(false);
  const exports = useDiagramExport(frame);
  const [error, setError] = useState(false);
  const selected = graph?.nodes.find((node) => node.id === selection && node.type !== 'internet');
  const hasTraffic = graph?.edges?.some((edge) => edge.kind === 'traffic');
  function closeInspector() {
    setSelection('');
    frame.current?.closest('.board')?.querySelector<HTMLButtonElement>('.picker')?.focus();
  }

  useEffect(() => {
    frame.current?.contentWindow?.postMessage({ type: 'magi.drawio.select', id: selection }, location.origin);
    if (!selection) return;
    function close(event: KeyboardEvent) {
      if (event.key !== 'Escape' || editor.dialog.current?.open || frame.current?.offsetWidth === 0) return;
      closeInspector();
    }
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [selection, ready]);

  useEffect(() => {
    function receive(event: MessageEvent) {
      if (event.origin !== location.origin || event.source !== frame.current?.contentWindow || !event.data) return;
      if (event.data.type === 'magi.drawio.rendered' && event.data.width > 0 && event.data.height > 0) {
        setReady(true);
      }
      if (event.data.type === 'magi.drawio.crop') setCropped(event.data.cropped === true);
      if (event.data.type === 'magi.drawio.details') setDetails(event.data.visible === true);
      if (event.data.type === 'magi.drawio.error') setError(true);
      if (event.data.type === 'magi.drawio.cell' && typeof event.data.id === 'string') {
        setSelection(event.data.id === 'vpc-icon' ? 'aws_vpc.app' : event.data.id.replace(/:cidr$/, ''));
      }
    }
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
  }, []);

  useEffect(() => {
    const nodes = editor.preview?.affected ?? Object.keys(editor.changes).map(key => editor.schema?.fields[key].node);
    send({ type: 'magi.drawio.draft', ids: nodes.includes('*') ? graph?.nodes.map(n => n.id) : nodes, label: t('Changed, not applied') });
  }, [editor.preview, editor.changes, editor.schema, ready, graph, t]);

  useEffect(() => {
    if (editor.preview && selection) {
      const blocks = editor.dialog.current?.querySelectorAll<HTMLElement>('[data-diff]');
      blocks?.forEach(block => { if (block.dataset.diff === selection) block.scrollIntoView({ block: 'nearest' }); });
    }
  }, [selection]);
  const preview = useCallback((id: string, value: string) => {
    frame.current?.contentWindow?.postMessage({ type: 'magi.drawio.value', id, value }, location.origin);
  }, []);

  function send(data: object) {
    frame.current?.contentWindow?.postMessage(data, location.origin);
  }

  return (
    <div className="architecture">
      <div className="board">
      <div className="canvas-tools" aria-label={t("Architecture controls")}>
        {graph?.nodes.length ? <Picker label={t("Select resource")} value={selected?.id ?? ''} onChange={setSelection}
          options={[[ '', t("Select resource") ], ...graph.nodes.filter(node => node.type !== 'internet').map((node): [string, string] => [node.id, `${t(resourceLabels[node.type] ?? node.type)} · ${node.id.split('.').slice(1).join('.') || node.id}`])]} /> : null}
        <AddComponent editor={editor} select={setSelection} />
        {editor.schema?.undo && !editor.preview && !editor.busy && !editor.count && <button onClick={() => editor.submit('preview', true)}>{t('Undo')}</button>}
        <div className="zoom-controls">
          <button type="button" aria-label={t("Zoom out")} disabled={!ready} onClick={() => send({ type: 'magi.drawio.zoom', action: 'out' })}>−</button>
          <button type="button" aria-label={t("Zoom in")} disabled={!ready} onClick={() => send({ type: 'magi.drawio.zoom', action: 'in' })}>+</button>
          <button type="button" disabled={!ready} onClick={() => send({ type: 'magi.drawio.zoom', action: 'fit' })}>{t("Fit")}</button>
        </div>

        <button type="button" className="button secondary" disabled={!ready || exports.busy} aria-pressed={details} onClick={() => {
          setDetails(!details); send({ type: 'magi.drawio.details', visible: !details, id: selection });
        }} aria-label={t("Show configuration")} title={t("Show configuration")}><Icon name="layers" size={16} /></button>
        <details className="diagram-export">
          <summary aria-label={t("Export")} title={t("Export")}><Icon name="download" size={16} /></summary>
          <div>
          <Picker label={t("Export format")} value={format} disabled={exports.busy} onChange={next => setFormat(next as typeof format)}
            options={[[ 'png', 'PNG' ], [ 'svg', 'SVG' ], [ 'drawio', 'Draw.io' ]]} />
          {format === 'drawio' ? <Download href={download} className="diagram-download">{t("Download .drawio")}</Download>
            : <button className="button secondary" type="button" disabled={!ready || exports.busy} onClick={() => void exports.download(format)}>{t(exports.busy ? 'Exporting…' : 'Download image')}</button>}
          <button className="button secondary" type="button" disabled={!ready || exports.busy} onClick={() => void exports.copy()}>{t("Copy image")}</button>
          </div>
        </details>
      </div>
      {exports.notice && <p className="card-note muted" role="status">{t(exports.notice)}</p>}
      {error && <p className="card-note muted" role="alert">{t("The preview could not load. You can download the original Draw.io file.")}</p>}
      {selected && cropped && <p className="canvas-crop">{t("More beyond the frame. Use Fit to see all.")}</p>}
      <iframe key={language} ref={frame} className="drawio-frame" title={t("AWS architecture canvas")} src="/assets/drawio/viewer.html"
        onLoad={() => send({ type: 'magi.drawio.open', xml: diagramWords(xml, language) })} />
      <p className="diagram-legend"><Icon name="chat" size={14} />{t("Click a resource, then ")}<strong>{t("Ask MAGI")}</strong>{t(" to explore it.")}{hasTraffic && t(' Blue arrows show configured requests and responses; runtime connectivity is not verified.')}{details && t(' Dashed arrows show Terraform references.')}</p>
      <details className="xml-source"><summary>{t("Draw.io XML")}</summary><pre className="code" tabIndex={0}><code>{xml}</code></pre></details>
      </div>
      {selected && <ResourceInspector editor={editor} {...source} key={`${runId}:${selected.id}`} runId={runId} node={selected} onPreview={preview}
        onSelect={setSelection} onAttach={onAttach} onAsk={onAsk} onClose={closeInspector} />}

      <EditDialog editor={editor} />
    </div>
  );
}

export function ArchitecturePlaceholder({ failed, onStart }: { failed: boolean; onStart: () => void }) {
  const { t } = useI18n();
  return <div className="architecture-empty">
    <strong>{failed ? t("No architecture generated") : t("Your infrastructure starts here")}</strong>
    <p>{failed ? t("Review the run error in the conversation, then adjust your request.") : t("Describe a workload in the assistant. Your architecture diagram will appear after the design is generated.")}</p>
    <button className="button secondary" type="button" onClick={onStart}><Icon name="chat" size={16} />{failed ? t("Return to assistant") : t("Describe infrastructure")}</button>

  </div>;
}
