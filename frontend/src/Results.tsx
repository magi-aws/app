import { useEffect, useState } from 'react';
import { getGraph, getTerraform, type Check, type ContextRef, type DiagramGraph, type Snapshot } from './api';
import { ArchitectureCanvas, ArchitecturePlaceholder } from './Architecture';
import { checklistLabels } from './copy';
import { errorMessage } from './run-state';
import { MonthlyCost } from './MonthlyCost';
import { Icon, type IconName } from './Icon';

type View = 'architecture' | 'terraform' | 'checklist' | 'cost';
type Load<T> = { value: T } | { error: string } | null;
type CheckRow = Omit<Check, 'status'> & { status: Check['status'] | 'PENDING' };

const views: { id: View; label: string; icon: IconName }[] = [
  { id: 'architecture', label: 'Architecture', icon: 'layers' },
  { id: 'terraform', label: 'Terraform', icon: 'code' },
  { id: 'checklist', label: 'Checklist', icon: 'shield' },
  { id: 'cost', label: 'Monthly cost', icon: 'wallet' },
];

const statusLabels: Record<CheckRow['status'], string> = {
  PASS: 'Passed', FAIL: 'Failed', SKIPPED: 'Skipped', UNKNOWN: 'Unknown', PENDING: 'Pending',
};
const statusMarks: Record<CheckRow['status'], string> = {
  PASS: '✓', FAIL: '×', SKIPPED: '–', UNKNOWN: '?', PENDING: '',
};

function Download({ href, children }: { href?: string; children: string }) {
  return href ? <a className="button secondary" href={href} download>{children}</a> : null;
}

function Checklist({ run, onAttach }: { run: Snapshot | null; onAttach: (ref: ContextRef) => void }) {
  const rows: CheckRow[] = run?.report?.checks ?? (run?.requirements?.dod ?? []).map((rule) => ({ ...rule, status: 'PENDING' }));
  const mandatory = rows.filter((row) => row.required);
  const passed = mandatory.filter((row) => row.status === 'PASS').length;
  return (
    <section className="card" aria-label="Checklist">
      <header className="card-head"><h3>Verification checklist</h3>{mandatory.length > 0 && (
        <span className="muted small">{passed} / {mandatory.length} required checks passed</span>
      )}</header>
      {rows.length ? (
        <ul className="check-list">
          {rows.map((row) => (
            <li key={row.id}>
              <span aria-hidden="true" className={`check-mark check-${row.status.toLowerCase()}`}>{statusMarks[row.status]}</span>
              <div className="check-item">
                <strong>{checklistLabels[row.id] ?? row.id}</strong>
                {row.evidence?.terraform_address && <code>{row.evidence.terraform_address}</code>}
              </div>
              <span className={`badge check-${row.status.toLowerCase()}`}>{statusLabels[row.status]}</span>
              {run?.report && <button type="button" className="button secondary check-attach" aria-label={`Add ${checklistLabels[row.id] ?? row.id} to chat`}
                onClick={() => onAttach({ kind: 'check', id: row.id })}>Add</button>}
            </li>
          ))}
        </ul>
      ) : <p className="card-note muted">Verification items will appear once the requirements are confirmed.</p>}
    </section>
  );
}

export function Results({ run, onAttach, onAsk }: { run: Snapshot | null; onAttach: (ref: ContextRef) => void;
  onAsk: (ref: ContextRef, question: string) => void }) {
  const [view, setView] = useState<View>('architecture');
  const [graph, setGraph] = useState<DiagramGraph>();
  const [xml, setXml] = useState<Load<string>>(null);
  const [source, setSource] = useState<Load<string>>(null);
  const [copyStatus, setCopyStatus] = useState('');
  const graphPath = run?.artifacts?.['graph.json'];
  const xmlPath = run?.artifacts?.['architecture.drawio'];
  const sourcePath = run?.artifacts?.['main.tf'] ?? run?.artifacts?.['main.tf.json'];

  useEffect(() => {
    const controller = new AbortController();
    if (graphPath) {
      void getGraph(graphPath, controller.signal).then(setGraph).catch(() => {
        // The architecture still renders from the XML if inspector metadata is unavailable.
      });
    }
    function loadText(path: string | undefined, set: (result: Load<string>) => void) {
      if (!path) return;
      void getTerraform(path, controller.signal).then(
        (value) => set({ value }),
        (error) => { if (!controller.signal.aborted) set({ error: errorMessage(error) }); },
      );
    }
    loadText(xmlPath, setXml);
    loadText(sourcePath, setSource);
    return () => controller.abort();
  }, [graphPath, xmlPath, sourcePath]);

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
      <nav className="tabs" aria-label="Workspace views">
        {views.map((item) => <button type="button" key={item.id} aria-current={view === item.id} onClick={() => setView(item.id)}><Icon name={item.icon} size={16} />{item.label}</button>)}
      </nav>
      <div className="workspace-view">
      {view === 'architecture' && <section className="card" aria-label="AWS architecture">
        {run && xmlPath && xml && 'value' in xml ? <ArchitectureCanvas runId={run.run_id} xml={xml.value} download={xmlPath} graph={graph} onAttach={onAttach} onAsk={onAsk} /> : <>
          <header className="card-head"><h3><Icon name="layers" size={16} />AWS Architecture</h3><span className="canvas-label">{xmlPath ? 'DRAW.IO' : 'THE BIG PICTURE'}</span><Download href={xmlPath}>Download .drawio</Download></header>
          {xmlPath ? <p className="card-note muted">{xml && 'error' in xml ? xml.error : 'Loading architecture…'}</p> : <ArchitecturePlaceholder failed={run?.status === 'FAILED'} />}
        </>}
      </section>}
      {view === 'terraform' && <section className="card" aria-label="Terraform source">
        <header className="card-head">
          <h3><Icon name="code" size={16} />{run?.artifacts?.['main.tf'] ? 'main.tf' : 'Terraform'}</h3>
          <div className="actions">
            {source && 'value' in source && <button type="button" className="button secondary" onClick={copyTerraform}>Copy</button>}
            {source && 'value' in source && <button type="button" className="button secondary" onClick={() => onAttach({
              kind: 'terraform', id: run?.artifacts?.['main.tf'] ? 'main.tf' : 'main.tf.json',
            })}>Add to chat</button>}
            <Download href={sourcePath}>Download source</Download>
          </div>
        </header>
        {copyStatus && <p className="card-note muted" role="status">{copyStatus}</p>}
        {source && 'value' in source ? <pre className="code" tabIndex={0}><code>{source.value}</code></pre> : (
          <p className="card-note muted">{!sourcePath ? 'Terraform source appears here after verification.' : source?.error ?? 'Loading Terraform…'}</p>
        )}
      </section>}
      {view === 'checklist' && <Checklist run={run} onAttach={onAttach} />}
      {view === 'cost' && <MonthlyCost run={run} />}
      {!run && <div className="workspace-hints"><div><Icon name="code" size={19} /><strong>Readable Terraform</strong><p>Understand what you’re building.</p></div>
        <div><Icon name="shield" size={19} /><strong>Visible verification</strong><p>See the checks, not just the code.</p></div></div>}
      </div>
    </>
  );
}
