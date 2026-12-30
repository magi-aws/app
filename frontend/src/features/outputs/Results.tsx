import { FormatPicker, OutputFormat, Validation } from './Format';
import { Source } from "./Source";
import { Download } from '../../components/Download';
import { useI18n } from '../../lib/i18n';
import { useContext, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, getGraph, getTerraform, getIndexedSource, type SourceBlock, type Check, type ContextRef, type Snapshot } from '../../lib/api';
import { ArchitectureCanvas } from './Architecture';
import { checklistLabels } from '../../lib/copy';
import { MonthlyCost } from './MonthlyCost';
import { resourceName, templateBlocks, type TemplateBlock } from '../../lib/cloudformation';
import { Icon } from '../../components/Icon';
import { navigateViewKeys, outputViews, type OutputView } from '../../app/navigation';
import { LoadingState, ServiceState } from '../../components/ServiceState';
import { CodeHistory } from './CodeHistory';
import { DeploymentPanel } from './DeploymentPanel';

function useArtifact<T>(path: string | undefined, load: (path: string, signal: AbortSignal) => Promise<T>, reload: number, revision?: string) {
  const [result, setResult] = useState<{ path: string; revision?: string } & ({ value: T } | { error: unknown })>();
  const current = result?.path === path && result?.revision === revision ? result : undefined;
  const loaded = !!current && 'value' in current;
  useEffect(() => {
    if (!path || loaded) return;
    const controller = new AbortController();
    setResult(undefined);
    void load(path, controller.signal).then(
      (value) => { if (!controller.signal.aborted) setResult({ path, revision, value }); },
      (error) => { if (!controller.signal.aborted) setResult({ path, revision, error }); },
    );
    return () => controller.abort();
  }, [path, load, reload, loaded, revision]);
  return current;
}

async function getValidation(path: string, signal: AbortSignal) {
  return JSON.parse(await getTerraform(path, signal)).status as string;
}

type CheckRow = Omit<Check, 'status'> & { status: Check['status'] | 'PENDING' };

const statusLabels: Record<CheckRow['status'], string> = {
  WARNING: 'Warning', PASS: 'Passed', FAIL: 'Failed', SKIPPED: 'Skipped', UNKNOWN: 'Unknown', PENDING: 'Pending',
};
const statusMarks: Record<CheckRow['status'], string> = {
  WARNING: '!', PASS: '✓', FAIL: '×', SKIPPED: '–', UNKNOWN: '?', PENDING: '',
};

function Checklist({ run, onAttach }: { run: Snapshot | null; onAttach: (ref: ContextRef) => void }) {
  const { t } = useI18n();
  const rows: CheckRow[] = run?.report?.checks ?? (run?.requirements?.dod ?? []).map((rule) => ({ ...rule, status: 'PENDING' }));
  const label = (row: CheckRow) => t(row.status === 'WARNING' ? 'Review public access' : checklistLabels[row.id] ?? row.id);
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
                <strong>{label(row)}</strong>
                {row.status === 'WARNING' && row.evidence?.reason && <code>{t(row.evidence.reason)}</code>}
                {row.evidence?.terraform_address && <code>{row.evidence.terraform_address}</code>}
              </div>
              <span className={`badge check-${row.status.toLowerCase()}`}>{t(statusLabels[row.status])}</span>
              {run?.report && <button type="button" className="button secondary check-attach" aria-label={t('Add {{name}} to chat', { name: label(row) })}
                onClick={() => onAttach({ kind: 'check', id: row.id })}>{t("Ask about this")}</button>}
            </li>
          ))}
        </ul>
      ) : <p className="card-note muted">{t("Verification items will appear once the requirements are confirmed.")}</p>}
    </section>
  );
}

export function availableViews(run: Snapshot | null) {
  const artifacts = run?.artifacts;
  return outputViews.filter(({ id }) => {
    if (id === 'architecture') return artifacts?.['architecture.drawio'];
    if (id === 'terraform') return artifacts?.['main.tf'] || artifacts?.['main.tf.json'] || artifacts?.['template.yaml'];
    if (id === 'checklist') return run?.report?.checks.length;
    return artifacts?.['monthly-cost.json'];
  });
}

export function Results({ proposal, onEdited, run, engineUnavailable, onAttach, onAsk, conversationId, view: requested, onView, showHistory, onHistory }: { proposal?: import('../../lib/api').ConversationSnapshot['proposal']; onEdited: () => void; run: Snapshot | null; engineUnavailable: boolean; onAttach: (ref: ContextRef) => void;
  onAsk: (ref: ContextRef, question: string) => void; conversationId?: string; view: OutputView; onView: (view: OutputView) => void; showHistory: boolean; onHistory: (open: boolean) => void }) {
  const { t } = useI18n();
  const [interrupted, setInterrupted] = useState(false);
  const [copyStatus, setCopyStatus] = useState('');
  const [reload, setReload] = useState(0);
  const [menu, setMenu] = useState<HTMLDivElement | null>(null);
  const available = availableViews(run);
  // A conversation's open comparison survives the gap between generated files.
  const comparing = showHistory && conversationId;
  const view = comparing ? 'terraform' : available.find(item => item.id === requested)?.id ?? available[0]?.id;
  const [visited, setVisited] = useState(() => new Set<OutputView>(view ? [view] : []));
  useEffect(() => { setVisited((current) => !view || current.has(view) ? current : new Set([...current, view])); }, [view]);
  const { cloud, choose } = useContext(OutputFormat);
  const zip = run?.artifacts?.[cloud ? 'cloudformation.zip' : 'terraform.zip'];
  const templatePath = cloud ? run?.artifacts?.['template.yaml'] : undefined;
  const revision = String(run?.run_version);
  const template = useArtifact(templatePath, getTerraform, reload, revision);
  const lint = useArtifact(cloud ? run?.artifacts?.['cfn-lint.json'] : undefined, getValidation, reload, revision);
  const graphPath = run?.artifacts?.['graph.json'];
  const xmlPath = run?.artifacts?.['architecture.drawio'];
  const sourcePath = run?.artifacts?.['main.tf'] ?? run?.artifacts?.['main.tf.json'];

  const graph = useArtifact(graphPath, getGraph, reload, run?.report?.candidate_sha256);
  const xml = useArtifact(xmlPath, getTerraform, reload, run?.report?.candidate_sha256);
  const source = useArtifact(sourcePath, getIndexedSource, reload, run?.report?.candidate_sha256);
  const file = source && 'value' in source ? source.value : undefined;
  const yaml = template && 'value' in template ? template.value : undefined;
  const code = cloud ? yaml : file?.text;
  const mismatch = source && 'error' in source && source.error instanceof ApiError && source.error.code === 'SOURCE_MISMATCH';
  const [selected, select] = useState<{ run: string; node: string; block?: SourceBlock; part?: TemplateBlock }>();
  const current = selected?.run === run?.run_id ? selected : undefined;
  const active = current?.block ?? file?.blocks.find(block => block.node === current?.node && block.role === 'primary');
  const part = useMemo(() => {
    const block = yaml && current ? current.part ?? templateBlocks(yaml, current.node, file?.blocks)[0] : undefined;
    return block && { start_line: block.start, end_line: block.end };
  }, [yaml, current, file]);
  const templateState = !cloud ? 'terraform' : yaml !== undefined ? 'ready' : template ? 'error' : templatePath ? 'loading' : 'missing';
  const wasUnavailable = useRef(engineUnavailable);
  useEffect(() => {
    if (wasUnavailable.current && !engineUnavailable) setReload((value) => value + 1);
    wasUnavailable.current = engineUnavailable;
  }, [engineUnavailable]);

  // History belongs to the conversation, but the other panels belong to one run.
  useEffect(() => {
    setCopyStatus('');
    select(undefined);
    setVisited(new Set(view ? [view] : []));
  }, [run?.run_id, run?.report?.candidate_sha256]);

  useEffect(() => setCopyStatus(''), [cloud]);

  async function copyCode() {
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code);
      setCopyStatus(cloud ? 'CloudFormation copied.' : 'Terraform copied.');
    } catch {
      setCopyStatus(cloud ? 'Could not copy.' : 'Could not copy. You can download the Terraform file instead.');
    }
  }

  const access = graph && 'value' in graph ? graph.value.access : undefined;
  if (!view) return null;
  return (
    <>
      {available.length > 0 && run?.artifacts && <button className="icon-button result-download" popoverTarget="downloads" aria-label={t("Export")} title={t("Export")}><Icon name="download" /></button>}
      <div popover="auto" id="downloads" className="action-menu" ref={setMenu}>
        <Download href={zip}>{t(cloud ? 'Download CloudFormation ZIP' : 'Download Terraform ZIP')}</Download>
        {!showHistory && (cloud || !mismatch) && <Download href={cloud ? templatePath : sourcePath}>{t("Download source")}</Download>}
        {(view !== 'architecture' || !xml || !('value' in xml) || !xml.value.includes('id="details"')) && <Download href={xmlPath}>{t("Download .drawio")}</Download>}
        {xml && 'value' in xml && <details className="xml-source"><summary>{t("Draw.io XML")}</summary><pre className="code" tabIndex={0}><code>{xml.value}</code></pre></details>}
      </div>
      <nav className="tabs" hidden={!available.length} aria-label={t("Workspace views")} onKeyDown={navigateViewKeys}>
        {available.map((item) => <button type="button" key={item.id} tabIndex={view === item.id ? 0 : -1}
          aria-current={view === item.id} onClick={() => onView(item.id)}><Icon name={item.icon} size={16} />{t(item.label)}</button>)}
      </nav>
      {!!access?.danger.length && <strong className="notice" role="alert">{t("Sensitive ports open to everyone")} — {access.danger.join(', ')}</strong>}
      {interrupted && <p role="alert" className="notice">{t('The design reloaded. Your pending edits were not applied.')}
        <button className="button secondary" onClick={() => setInterrupted(false)}>{t('Close')}</button></p>}
      <div className="workspace-view" hidden={!available.length}>
      {(visited.has('architecture') || view === 'architecture') && <div className="output-panel" hidden={view !== 'architecture'}><section className="card" aria-label={t("AWS architecture")}>
        {run && xmlPath && xml && 'value' in xml ? <ArchitectureCanvas onInterrupted={() => setInterrupted(true)} conversation={conversationId} proposal={proposal} onEdited={onEdited} version={run.run_version} key={run.run_id} runId={run.run_id}
          selection={current?.node ?? ''} setSelection={node => select({ run: run.run_id, node })}
          template={cloud ? yaml : undefined} templateState={templateState} onOpenTemplate={part => {
            if (current) select({ ...current, part });
            onView('terraform');
          }}
          file={file} sourceError={source && 'error' in source}
          onOpen={block => {
            select({ run: run.run_id, node: block.node, block });
            choose(false);
            onView('terraform');
          }} xml={xml.value} menu={view === 'architecture' ? menu : null} graph={graph && 'value' in graph ? graph.value : undefined} onAttach={onAttach} onAsk={onAsk} />
          : xml && 'error' in xml ? <ServiceState problem={xml.error} onRetry={() => setReload((value) => value + 1)} />
            : <LoadingState label={t("Loading architecture…")} />}
      </section></div>}
      {(visited.has('terraform') || view === 'terraform') && <div className="output-panel" hidden={view !== 'terraform'}><section className="card" aria-label={t(cloud ? 'CloudFormation source' : 'Terraform source')}>
        <header className="card-head">
          <h3><Icon name="code" size={16} />{showHistory ? t("Generated code versions") : cloud ? 'template.yaml' : run?.artifacts?.['main.tf'] ? 'main.tf' : 'Terraform'}</h3>
          <div className="actions">
            {conversationId && <button type="button" className="button secondary" aria-pressed={showHistory} onClick={() => onHistory(!showHistory)}><Icon name="git" size={15} />{showHistory ? t("Current source") : t("Version history")}</button>}
            {!showHistory && code && <button type="button" className="button secondary" onClick={copyCode}>{t("Copy")}</button>}
            {!showHistory && !cloud && file && <button type="button" className="button secondary" onClick={() => onAttach({
              kind: 'terraform', id: run?.artifacts?.['main.tf'] ? 'main.tf' : 'main.tf.json',
            })}>{t("Add to chat")}</button>}
            <FormatPicker />
          </div>
        </header>
        {showHistory && conversationId ? <CodeHistory key={String(cloud)} conversationId={conversationId} run={run} /> : <>
        {copyStatus && <p className="card-note muted" role="status">{t(copyStatus)}</p>}
        {cloud ? yaml ? <>
          <p className="card-note muted"><Validation status={lint && 'value' in lint ? lint.value : undefined} /></p>
          <Source text={yaml} yaml active={view === 'terraform' ? part : undefined} />
        </> : !templatePath ? <p className="card-note muted">{t(run?.status === 'SUCCEEDED' ? 'This run has no saved CloudFormation template. Only Terraform is available.' : 'CloudFormation appears here after verification.')}</p>
          : template && 'error' in template ? <ServiceState problem={template.error} onRetry={() => setReload(value => value + 1)} />
          : <LoadingState label={t('Loading CloudFormation…')} />
        : source && 'value' in source ? <Source text={source.value.text} blocks={source.value.blocks}
          active={view === 'terraform' ? active : undefined} onSelect={block => {
            if (run) select({ run: run.run_id, node: block.node, block });
            onView('architecture');
          }} /> : (
          !sourcePath ? <p className="card-note muted">{t("Terraform source appears here after verification.")}</p>
            : mismatch ? <p role="alert" className="card-note">{t('Unable to verify this source.')}</p>
            : source && 'error' in source ? <ServiceState problem={source.error} onRetry={() => setReload((value) => value + 1)} /> : <LoadingState label={t("Loading Terraform…")} />
        )}</>}
      </section>{!showHistory && <><p className="card-note muted">{t('Deployment uses Terraform only.')}</p><DeploymentPanel key={run?.run_id} run={run} /></>}</div>}
      {(visited.has('checklist') || view === 'checklist') && <div className="output-panel" hidden={view !== 'checklist'}>
        {cloud && <p className="notice">CloudFormation · template.yaml · <Validation status={lint && 'value' in lint ? lint.value : undefined} /><br />
          {t('Design checks cover the resources and access rules. Terraform validation and scans apply to the Terraform copy.')}</p>}
        {access && <p className="notice">{access.paths.length
        ? [access.paths.join(', '), access.sources.includes('0.0.0.0/0') ? t('Anyone on the Internet') : access.sources.join(', '), t('HTTPS and domain are not configured.')].join(' · ')
        : t(run?.report?.checks.some(check => check.id === 'site.source_arn') ? 'Visitors open the site through Amazon CloudFront over HTTPS.' : 'No verified inbound Internet path.')}</p>}<Checklist run={run} onAttach={onAttach} /></div>}
      {(visited.has('cost') || view === 'cost') && <div className="output-panel" hidden={view !== 'cost'}><MonthlyCost nameOf={address => resourceName(address, cloud ? yaml : undefined, file?.blocks)} menu={view === 'cost' ? menu : null} key={run?.run_id + ':' + run?.report?.candidate_sha256} run={run} /></div>}
      </div>
    </>
  );
}
