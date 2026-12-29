import { OutputFormat } from './Format';
import { Source } from './Source';
import { useContext, useEffect, useState } from 'react';
import { getCodeDiff, getCodeHistory, getCodeVersion, saveCodeVersion, type CodeHistory as History, type Snapshot } from '../../lib/api';
import { Icon } from '../../components/Icon';
import { LoadingState, ServiceState } from '../../components/ServiceState';
import { useI18n } from '../../lib/i18n';

function diffRows(diff: string) {
  let before = 0, after = 0;
  return diff.split('\n').map((text) => {
    const hunk = text.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (hunk) { before = Number(hunk[1]); after = Number(hunk[2]); return { text, kind: 'heading', before: '', after: '' }; }
    if (/^(diff |index |--- |\+\+\+ |new file|deleted file)/.test(text) || !text || text.startsWith('\\')) return { text, kind: 'heading', before: '', after: '' };
    if (text.startsWith('+')) return { text, kind: 'added', before: '', after: String(after++) };
    if (text.startsWith('-')) return { text, kind: 'removed', before: String(before++), after: '' };
    return { text, kind: 'context', before: String(before++), after: String(after++) };
  });
}

export function CodeHistory({ conversationId, run }: { conversationId: string; run: Snapshot | null }) {
  const { t, locale } = useI18n();
  const { cloud } = useContext(OutputFormat);
  const [history, setHistory] = useState<History>();
  const [problem, setProblem] = useState<unknown>(null);
  const [detailProblem, setDetailProblem] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [detailRefresh, setDetailRefresh] = useState(0);
  const [comparison, setComparison] = useState<{ selected: string; base: string }>();
  const selected = comparison?.selected ?? history?.versions[0]?.commit ?? '';
  const base = comparison?.base ?? history?.versions[1]?.commit ?? '';
  const canCompare = (history?.versions.length ?? 0) > 1;
  const [view, setView] = useState<'diff' | 'source'>('diff');
  const [diff, setDiff] = useState<string>();
  const [files, setFiles] = useState<Record<string, string>>();
  const [file, setFile] = useState('main.tf');
  const [notice, setNotice] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    setProblem(null);
    void getCodeHistory(conversationId, controller.signal).then((value) => {
      if (controller.signal.aborted) return;
      setHistory(value);
      const commits = new Set(value.versions.map((version) => version.commit));
      setComparison((current) => current && commits.has(current.selected) && (!current.base || commits.has(current.base)) ? current : undefined);
    }).catch((error) => { if (!controller.signal.aborted) setProblem(error); });
    return () => controller.abort();
  }, [conversationId, run?.run_id, run?.status, refresh]);
  useEffect(() => {
    if (!selected || (view === 'diff' && !canCompare)) return;
    const controller = new AbortController();
    setDetailProblem(null); setDiff(undefined); setFiles(undefined);
    const request = view === 'diff' ? getCodeDiff(conversationId, base, selected, controller.signal, cloud).then((value) => {
      if (!controller.signal.aborted) setDiff(value.diff);
    }) : getCodeVersion(conversationId, selected, controller.signal).then((value) => {
      if (!controller.signal.aborted) {
        const sources = Object.fromEntries(Object.entries(value.files).filter(([path]) => (path === 'template.yaml') === cloud));
        setFiles(sources);
        setFile('main.tf' in sources ? 'main.tf' : Object.keys(sources)[0]);
      }
    });
    void request.catch((error) => { if (!controller.signal.aborted) setDetailProblem(error); });
    return () => controller.abort();
  }, [conversationId, selected, base, canCompare, view, detailRefresh, cloud]);
  async function save() {
    if (!run || run.status !== 'SUCCEEDED' || busy) return;
    setBusy(true); setProblem(null); setNotice('');
    try {
      const value = await saveCodeVersion(conversationId, run.run_id);
      setNotice(value.created ? t("Code version saved.") : t("No code changes since the latest version."));
      setRefresh((value) => value + 1);
    } catch (error) { setProblem(error); }
    finally { setBusy(false); }
  }
  const rows = diffRows(diff ?? '');
  const added = rows.filter((row) => row.kind === 'added').length;
  const removed = rows.filter((row) => row.kind === 'removed').length;
  return <section className="code-history" aria-label={t('Generated code versions')}>
    <header className="code-history-head"><div><h3><Icon name="git" size={18} />{t('Version history')}</h3>
      <p>{t('Successful generations are versioned automatically. Compare code changes before deployment.')}</p></div>
      <button type="button" className="button primary" disabled={busy || run?.status !== 'SUCCEEDED'} onClick={() => { void save(); }}><Icon name="plus" size={15} />{t(busy ? 'Saving…' : 'Save current version')}</button>
    </header>
    <div className="code-history-meta"><span><Icon name="git" size={14} />{t("main")}</span><span>{t('Local Git storage')}</span><span>{t('Generated code stays in English.')}</span></div>
    {notice && <p className="code-version-notice" role="status">{t(notice)}</p>}
    {problem ? <ServiceState problem={problem} onRetry={() => setRefresh((value) => value + 1)} /> : !history ? <LoadingState label={t("Loading code versions…")} /> : null}
    {history?.versions.length === 0 && <div className="code-history-empty"><Icon name="git" size={28} /><h4>{t('No saved code versions')}</h4>
      <p>{t(run?.status === 'SUCCEEDED' ? 'No code version was saved. Save the current version to try again.' : 'Complete a generation run to create the first code version. Versions contain source files, not deployed infrastructure.')}</p></div>}
    {history && history.versions.length > 0 && <>
      <div className="code-version-controls"><label>{t('Version')}<select aria-label={t('Code version')} value={selected} onChange={(event) =>
        setComparison({ selected: event.target.value, base: event.target.value === base ? selected : base })}>
        {history.versions.map((version) => <option key={version.commit} value={version.commit}>{version.commit.slice(0, 7)} · {new Date(version.created_at).toLocaleString(locale)}</option>)}
      </select></label>
      {view === 'diff' && canCompare && <label>{t('Compare with')}<select aria-label={t('Compare code version')} value={base} onChange={(event) => setComparison({ selected, base: event.target.value })}>
        <option value="">{t('Empty version')}</option>{history.versions.map((version) => <option key={version.commit} value={version.commit} disabled={version.commit === selected}>{version.commit.slice(0, 7)} · {new Date(version.created_at).toLocaleString(locale)}</option>)}
      </select></label>}
      <div className="code-view-switch"><button type="button" aria-pressed={view === 'diff'} onClick={() => setView('diff')}>{t('Diff')}</button>
        <button type="button" aria-pressed={view === 'source'} onClick={() => setView('source')}>{t('Source')}</button></div></div>
      {view === 'diff' && !canCompare ? <p className="card-note muted" role="status">{t('Only one version is available. There is nothing to compare yet.')}</p>
        : detailProblem ? <ServiceState problem={detailProblem} onRetry={() => setDetailRefresh((value) => value + 1)} /> : view === 'diff' ? diff === undefined ? <LoadingState label={t("Loading code diff…")} /> : <>
        <div className="diff-summary"><span className="diff-added">+{added} {t('added')}</span><span className="diff-removed">−{removed} {t('removed')}</span></div>
        {diff ? <pre className="code-diff" tabIndex={0} aria-label={t(cloud ? 'Generated CloudFormation diff' : 'Generated Terraform diff')}><code>{rows.map((row, index) => <span key={index} className={`diff-line diff-${row.kind}`}>
          <span className="diff-gutter" aria-hidden="true">{row.before}</span><span className="diff-gutter" aria-hidden="true">{row.after}</span><span>{row.text || ' '}</span></span>)}</code></pre>
          : <p className="card-note muted">{t('These versions contain identical code.')}</p>}
      </> : !files ? <LoadingState label={t("Loading saved code…")} /> : !file ? <p>{t('This run has no saved CloudFormation template. Only Terraform is available.')}</p> : <>
        <label className="code-file-picker"><span>{t('File')}</span><select aria-label={t('Version file')} value={file} onChange={(event) => setFile(event.target.value)}>{Object.keys(files).map((name) => <option key={name}>{name}</option>)}</select></label>
        <Source label={t(cloud ? 'Saved CloudFormation source' : 'Saved Terraform source')} text={files[file]} />
      </>}
    </>}
  </section>;
}
