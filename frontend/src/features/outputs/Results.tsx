import { Download } from '../../components/Download';
import { useI18n } from '../../lib/i18n';
import { useEffect, useState } from 'react';
import { getGraph, getTerraform, type Check, type ContextRef, type DiagramGraph, type Snapshot } from '../../lib/api';
import { ArchitectureCanvas, ArchitecturePlaceholder } from './Architecture';
import { checklistLabels } from '../../lib/copy';
import { errorMessage } from '../../app/run-state';
import { MonthlyCost } from './MonthlyCost';
import { Icon, type IconName } from '../../components/Icon';
import { navigateViewKeys, outputViews, type OutputView } from '../../app/navigation';
import { LoadingState, ServiceState } from '../../components/ServiceState';
import { CodeHistory } from './CodeHistory';
import { DeploymentPanel } from './DeploymentPanel';

type Load<T> = { value: T } | { error: unknown } | null;
type CheckRow = Omit<Check, 'status'> & { status: Check['status'] | 'PENDING' };

const statusLabels: Record<CheckRow['status'], string> = {
  PASS: 'Passed', FAIL: 'Failed', SKIPPED: 'Skipped', UNKNOWN: 'Unknown', PENDING: 'Pending',
};
const statusMarks: Record<CheckRow['status'], string> = {
  PASS: '✓', FAIL: '×', SKIPPED: '–', UNKNOWN: '?', PENDING: '',
};

function Checklist({ run, onAttach }: { run: Snapshot | null; onAttach: (ref: ContextRef) => void }) {
  const { t, locale } = useI18n();
  const rows: CheckRow[] = run?.report?.checks ?? (run?.requirements?.dod ?? []).map((rule) => ({ ...rule, status: 'PENDING' }));
  const mandatory = rows.filter((row) => row.required);
  const passed = mandatory.filter((row) => row.status === 'PASS').length;
  return (
    <section className="card" aria-label={t("Checklist")}>
      <header className="card-head"><h3>{t("Verification checklist")}</h3>{mandatory.length > 0 && (
        <span className="muted small">{passed} / {mandatory.length}{t(" required checks passed")}</span>
      )}</header>
      {rows.length ? (
        <ul className="check-list">
          {rows.map((row) => (
            <li key={row.id}>
              <span aria-hidden="true" className={`check-mark check-${row.status.toLowerCase()}`}>{statusMarks[row.status]}</span>
              <div className="check-item">
                <strong>{t(checklistLabels[row.id] ?? row.id)}</strong>
                {row.evidence?.terraform_address && <code>{row.evidence.terraform_address}</code>}
              </div>
              <span className={`badge check-${row.status.toLowerCase()}`}>{t(statusLabels[row.status])}</span>
              {run?.report && <button type="button" className="button secondary check-attach" aria-label={t('Add {{name}} to chat', { name: t(checklistLabels[row.id] ?? row.id) })}
                onClick={() => onAttach({ kind: 'check', id: row.id })}>{t("Add")}</button>}
            </li>
          ))}
        </ul>
      ) : <p className="card-note muted">{t("Verification items will appear once the requirements are confirmed.")}</p>}
    </section>
  );
}

export function Results({ run, onAttach, onAsk, onStart, conversationId, view, onView, showHistory, onHistory }: { run: Snapshot | null; onAttach: (ref: ContextRef) => void;
  onAsk: (ref: ContextRef, question: string) => void; onStart: () => void; conversationId?: string; view: OutputView; onView: (view: OutputView) => void; showHistory: boolean; onHistory: (open: boolean) => void }) {
  const { t, locale } = useI18n();
  const [graph, setGraph] = useState<DiagramGraph>();
  const [xml, setXml] = useState<Load<string>>(null);
  const [source, setSource] = useState<Load<string>>(null);
  const [copyStatus, setCopyStatus] = useState('');
  const [reload, setReload] = useState(0);
  const [visited, setVisited] = useState(() => new Set<OutputView>([view]));
  useEffect(() => { setVisited((current) => current.has(view) ? current : new Set([...current, view])); }, [view]);
  const graphPath = run?.artifacts?.['graph.json'];
  const xmlPath = run?.artifacts?.['architecture.drawio'];
  const sourcePath = run?.artifacts?.['main.tf'] ?? run?.artifacts?.['main.tf.json'];

  useEffect(() => {
    const controller = new AbortController();
    setGraph(undefined);
    setXml(null);
    setSource(null);
    if (graphPath) {
      void getGraph(graphPath, controller.signal).then((value) => { if (!controller.signal.aborted) setGraph(value); }).catch(() => {
        // The architecture still renders from the XML if inspector metadata is unavailable.
      });
    }
    function loadText(path: string | undefined, set: (result: Load<string>) => void) {
      if (!path) return;
      void getTerraform(path, controller.signal).then(
        (value) => { if (!controller.signal.aborted) set({ value }); },
        (error) => { if (!controller.signal.aborted) set({ error }); },
      );
    }
    loadText(xmlPath, setXml);
    loadText(sourcePath, setSource);
    return () => controller.abort();
  }, [graphPath, xmlPath, sourcePath, reload]);

  async function copyTerraform() {
    if (!source || !('value' in source)) return;
    try {
      await navigator.clipboard.writeText(source.value);
      setCopyStatus('Terraform copied.');
    } catch {
      setCopyStatus('Could not copy. You can download the Terraform file instead.');
    }
  }

  return (
    <>
      <nav className="tabs" aria-label={t("Workspace views")} onKeyDown={navigateViewKeys}>
        {outputViews.map((item) => <button type="button" key={item.id} tabIndex={view === item.id ? 0 : -1}
          aria-current={view === item.id} onClick={() => onView(item.id)}><Icon name={item.icon} size={16} />{t(item.label)}</button>)}
      </nav>
      <div className="workspace-view">
      {(visited.has('architecture') || view === 'architecture') && <div className="output-panel" hidden={view !== 'architecture'}><section className="card" aria-label={t("AWS architecture")}>
        {run && xmlPath && xml && 'value' in xml ? <ArchitectureCanvas runId={run.run_id} xml={xml.value} download={xmlPath} graph={graph} onAttach={onAttach} onAsk={onAsk} /> : <>
          <header className="card-head"><h3><Icon name="layers" size={16} />{t("AWS Architecture")}</h3><span className="canvas-label">{xmlPath ? 'DRAW.IO' : t("Not generated")}</span><Download href={xmlPath}>{t("Download .drawio")}</Download></header>
          {xmlPath ? xml && 'error' in xml ? <ServiceState problem={xml.error} onRetry={() => setReload((value) => value + 1)} />
            : <LoadingState label={t("Loading architecture…")} /> : <ArchitecturePlaceholder failed={run?.status === 'FAILED'} onStart={onStart} />}
        </>}
      </section></div>}
      {(visited.has('terraform') || view === 'terraform') && <div className="output-panel" hidden={view !== 'terraform'}><section className="card" aria-label={t("Terraform source")}>
        <header className="card-head">
          <h3><Icon name="code" size={16} />{showHistory ? t("Generated code versions") : run?.artifacts?.['main.tf'] ? 'main.tf' : 'Terraform'}</h3>
          <div className="actions">
            {conversationId && <button type="button" className="button secondary" aria-pressed={showHistory} onClick={() => onHistory(!showHistory)}><Icon name="git" size={15} />{showHistory ? t("Current source") : t("Version history")}</button>}
            {!showHistory && source && 'value' in source && <button type="button" className="button secondary" onClick={copyTerraform}>{t("Copy")}</button>}
            {!showHistory && source && 'value' in source && <button type="button" className="button secondary" onClick={() => onAttach({
              kind: 'terraform', id: run?.artifacts?.['main.tf'] ? 'main.tf' : 'main.tf.json',
            })}>{t("Add to chat")}</button>}
            {!showHistory && <Download href={sourcePath}>{t("Download source")}</Download>}
          </div>
        </header>
        {showHistory && conversationId ? <CodeHistory conversationId={conversationId} run={run} /> : <>
        {copyStatus && <p className="card-note muted" role="status">{t(copyStatus)}</p>}
        {source && 'value' in source ? <pre className="code" tabIndex={0}><code>{source.value}</code></pre> : (
          !sourcePath ? <p className="card-note muted">{t("Terraform source appears here after verification.")}</p>
            : source && 'error' in source ? <ServiceState problem={source.error} onRetry={() => setReload((value) => value + 1)} /> : <LoadingState label={t("Loading Terraform…")} />
        )}</>}
      </section>{!showHistory && <DeploymentPanel run={run} />}</div>}
      {(visited.has('checklist') || view === 'checklist') && <div className="output-panel" hidden={view !== 'checklist'}><Checklist run={run} onAttach={onAttach} /></div>}
      {(visited.has('cost') || view === 'cost') && <div className="output-panel" hidden={view !== 'cost'}><MonthlyCost run={run} /></div>}
      </div>
    </>
  );
}
