import { AddComponent, useConfiguration } from './Configuration';
import { Picker } from '../../components/Picker';
import { createPortal } from 'react-dom';
import { useI18n } from '../../lib/i18n';
import { useCallback, useEffect, useRef, useState } from 'react';
import type { ContextRef, DiagramGraph } from '../../lib/api';
import { ResourceInspector, type SourceProps } from './ResourceInspector';
import { diagramWords, resourceLabels } from '../../lib/words';
import { Icon } from '../../components/Icon';
import { useDiagramExport } from './diagram-export';

export function ArchitectureCanvas({ conversation, proposal, version, onEdited, onInterrupted, runId, xml, menu, graph, onAttach, onAsk, selection, setSelection, ...source }: SourceProps & {
  version: number; onInterrupted: () => void; conversation?: string; proposal?: import('../../lib/api').ConversationSnapshot['proposal']; onEdited: () => void; selection: string; setSelection: (node: string) => void;
  runId: string; xml: string; menu: HTMLDivElement | null; graph?: DiagramGraph; onAttach: (ref: ContextRef) => void;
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
  const [details, setDetails] = useState(false);
  const exports = useDiagramExport(frame);
  const [error, setError] = useState(false);
  const [icons, setIcons] = useState<Record<string, string[]>>({});
  const [expanded, expand] = useState('');
  const nodes = graph ? [{ id: 'region', type: 'region', parent: 'cloud' },
    ...graph.nodes.filter(n => !['internet', 'visitor'].includes(n.type))] : [];
  const selected = nodes.find(node => node.id === selection);
  const inspecting = expanded === selection && !!selected;
  function select(id: string, full = false) {
    setSelection(id);
    expand(full ? id : '');
  }
  function closeInspector() {
    select('');
    frame.current?.closest('.board')?.querySelector<HTMLButtonElement>('.picker')?.focus();
  }

  useEffect(() => {
    frame.current?.contentWindow?.postMessage({ type: 'magi.drawio.select', id: selection }, '*');
    if (!selection) return;
    function close(event: KeyboardEvent) {
      if (event.key !== 'Escape' || frame.current?.offsetWidth === 0) return;
      if (inspecting) expand('');
      else closeInspector();
    }
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [selection, ready, inspecting]);

  useEffect(() => {
    function receive(event: MessageEvent) {
      if (event.origin !== 'null' || event.source !== frame.current?.contentWindow || !event.data) return;
      if (event.data.type === 'magi.drawio.rendered' && event.data.width > 0 && event.data.height > 0) {
        setIcons(event.data.icons);
        setReady(true);
      }
      if (event.data.type === 'magi.drawio.crop') setCropped(event.data.cropped === true);
      if (event.data.type === 'magi.drawio.details') setDetails(event.data.visible === true);
      if (event.data.type === 'magi.drawio.error') setError(true);
      if (event.data.type === 'magi.drawio.cell' && typeof event.data.id === 'string') {
        const id = event.data.id === 'vpc-icon' ? 'aws_vpc.app' : event.data.id.replace(/^info:/, '').split(':')[0];
        select(id === 'region' || id.startsWith('aws_') ? id : '', event.data.double);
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
    // Lines say which role allows them, read from the policies in the code.
    send({ type: 'magi.drawio.access', lines: Object.fromEntries((graph?.edges ?? []).filter(edge => edge.cell).map(({ cell, access }) =>
      [cell, access ? { title: 'IAM role: ' + access.role.split('.')[1], actions: access.actions } : { title: t('No IAM role') }])) });
  }, [ready, graph, t]);

  useEffect(() => {
    if (editor.preview && selection) {
      const blocks = editor.review.current?.querySelectorAll<HTMLElement>('[data-diff]');
      blocks?.forEach(block => { if (block.dataset.diff === selection) {
        const code = block.closest('details');
        if (code) code.open = true;
        block.scrollIntoView({ block: 'nearest' });
      } });
    }
  }, [selection]);
  const preview = useCallback((id: string, value: string) => {
    frame.current?.contentWindow?.postMessage({ type: 'magi.drawio.value', id, value }, '*');
  }, []);

  function palette() {
    const style = getComputedStyle(document.documentElement);
    const tokens = ['--ink', '--primary-hover', '--muted', '--page', '--surface', '--caption', '--accent-soft', '--radius', '--xs', '--sm'];
    send({ type: 'magi.drawio.palette', theme: document.documentElement.dataset.theme, colors: Object.fromEntries(tokens.map(key => [key, style.getPropertyValue(key)])) });
  }

  useEffect(() => {
    const observer = new MutationObserver(palette);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    return () => observer.disconnect();
  }, []);

  function send(data: object) {
    frame.current?.contentWindow?.postMessage(data, '*');
  }

  return (
    <div className="architecture">
      <div className="board">
      <div className="canvas-tools" aria-label={t("Architecture controls")}>
        {graph?.nodes.length ? <Picker label={t("Select resource")} value={selected?.id ?? ''} onChange={select}
          options={[[ '', t("Select resource") ], ...nodes.map((node): [string, string] => [node.id, node.id === 'region' ? 'Region' : `${t(resourceLabels[node.type] ?? node.type)} · ${node.id.split('.').slice(1).join('.') || node.id}`])]} /> : null}
        <AddComponent editor={editor} select={id => select(id, true)} />
        {!selected && editor.schema?.undo && !editor.preview && !editor.busy && !editor.count && <button onClick={() => editor.submit('preview', true)}>{t('Undo')}</button>}
        <div className="zoom-controls">
          <button type="button" aria-label={t("Zoom out")} disabled={!ready} onClick={() => send({ type: 'magi.drawio.zoom', action: 'out' })}>−</button>
          <button type="button" aria-label={t("Zoom in")} disabled={!ready} onClick={() => send({ type: 'magi.drawio.zoom', action: 'in' })}>+</button>
          <button type="button" disabled={!ready} onClick={() => send({ type: 'magi.drawio.zoom', action: 'fit' })}>{t("Fit")}</button>
        </div>

        <button type="button" className="button secondary" disabled={!ready || exports.busy} aria-pressed={details} onClick={() => {
          setDetails(!details); send({ type: 'magi.drawio.details', visible: !details, id: selection });
        }} aria-label={t("Details")} title={t("Details")}><Icon name="layers" size={16} />{t("Details")}</button>
        {menu && createPortal(<>
          {xml.includes('id="details"') && <a className="button secondary" download="architecture.drawio"
            href={'data:application/xml;charset=utf-8,' + encodeURIComponent(diagramWords(xml, language).replace('visible="0"', details ? 'visible="1"' : 'visible="0"'))}>{t("Download .drawio")}</a>}
          {(['png', 'svg'] as const).map(format => <button key={format} className="button secondary" disabled={!ready || exports.busy}
            onClick={() => void exports.download(format)}>{t("Download image")} {format.toUpperCase()}</button>)}
          <button className="button secondary" disabled={!ready || exports.busy} onClick={() => void exports.copy()}>{t("Copy image")}</button>
        </>, menu)}
      </div>
      {exports.notice && <p className="card-note muted" role="status">{t(exports.notice)}</p>}
      {error && <p className="card-note muted" role="alert">{t("The preview could not load. You can download the original Draw.io file.")}</p>}
      {selected && cropped && <p className="canvas-crop">{t("More beyond the frame. Use Fit to see all.")}</p>}
      <iframe sandbox="allow-scripts" key={language} ref={frame} className="drawio-frame" title={t("AWS architecture canvas")} src="/assets/drawio/viewer.html"
        onLoad={() => { palette(); send({ type: 'magi.drawio.open', xml: diagramWords(xml, language) }); }} />
      </div>
      {graph && (selected || !!editor.count || editor.undo) && <ResourceInspector editor={editor} {...source} key={version}
        runId={runId} nodes={nodes} icons={icons} region={graph.region} selected={selected} full={inspecting} onPreview={preview}
        onSelect={select} onAttach={onAttach} onAsk={onAsk} onClose={closeInspector} />}

    </div>
  );
}
