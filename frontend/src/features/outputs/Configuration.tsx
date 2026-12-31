import { OutputFormat, Validation } from './Format';
import { useContext, useEffect, useRef, useState } from 'react';
import { Picker } from '../../components/Picker';
import { ApiError, editRun, getEditSchema } from '../../lib/api';
import { useI18n } from '../../lib/i18n';
import { friendlyName, placeName } from '../../lib/words';
import { checklistLabels } from '../../lib/copy';

type Value = string | boolean | number;
type Field = { node: string; value: Value; label: string; default: Value | null; options?: string[]; limit?: number; component?: boolean; min?: number; max?: number };
type Schema = { fields: Record<string, Field>; version: number; undo: boolean };
type Preview = {
  cloud_diff?: string; cloud_status?: string;
  changed_files?: string[]; restored?: string; conversationVersion?: number; changes: Record<string, Value>; valid: boolean; replacement: boolean; affected: string[]; error?: string;
  public?: boolean; outside: string[]; effects: string[]; quotes: string[]; token: string; diffs?: Record<string, string>; checks?: { id: string; status: string }[];
};

export function useConfiguration(runId: string, version: number, onEdited: () => void, onInterrupted: () => void, conversation?: string) {
  const { language, t } = useI18n();
  const [schema, setSchema] = useState<Schema>();
  const [changes, setChanges] = useState<Record<string, Value>>({});
  const [preview, setPreview] = useState<Preview>();
  const [scope, setScope] = useState('');
  const [exposed, expose] = useState(false);
  const [confirmed, confirm] = useState(false);
  const [undo, setUndo] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const review = useRef<HTMLDivElement>(null);
  const revision = useRef(0);
  const count = Object.keys(changes).length;
  const pending = useRef(false);
  useEffect(() => { pending.current = count > 0; }, [count]);
  useEffect(() => () => { if (pending.current) onInterrupted(); }, []);
  useEffect(() => {
    if (count) return;
    let active = true;
    void getEditSchema<Schema>(runId).then(result => {
      if (!active) return;
      if (result.version === version) { setError(''); setSchema(result); }
      else if (result.version) setError('A newer version exists. Reload before editing again.');
    }).catch(() => { if (active) setSchema(undefined); });
    return () => { active = false; };
  }, [runId, version, !!count]);


  const [reasons, setReasons] = useState<Record<string, string>>({});
  function propose(node: string, values: Record<string, Value>, explanation: Record<string, string> = {}) {
    setReasons(explanation);
    setBusy(true);
    setScope(node);
    setChanges(values);
  }
  useEffect(() => {
    if (!count) return;
    const timer = window.setTimeout(() => void submit('preview'), 350);
    return () => window.clearTimeout(timer);
  }, [changes]);

  function resetPreview() {
    revision.current++;
    expose(false);
    confirm(false);
    setUndo(false);
    setPreview(undefined);
    setError('');
  }

  function change(key: string, value: Value, node: string) {
    if (saving || undo || count && scope !== node) return;
    resetPreview();
    setScope(node);
    const next = { ...changes, [key]: value };
    if (key === 'delivery' && value === 'prepare') {
      delete next.image;
      delete next.port;
    }
    if (value === schema?.fields[key].value) delete next[key];
    setBusy(!!Object.keys(next).length);
    setChanges(next);
  }
  async function submit(action: 'preview' | 'apply', restore = false) {
    if (saving) return;
    const current = ++revision.current;
    setSaving(action === 'apply');
    setError('');
    setBusy(true);
    if (action === 'preview') setUndo(restore);
    // Region is an architecture-wide field. The API requires a real component as scope.
    const owner = scope === 'region' ? Object.values(schema!.fields).find(f => f.node !== '*' && !f.component)?.node : scope;
    try {
      const result = await editRun<Preview>(runId, { action, version: schema?.version, conversation, language, changes, scope: owner,
        undo: action === 'preview' ? restore : undo, confirmed, public: exposed, token: preview?.token, conversationVersion: preview?.conversationVersion });
      if (current !== revision.current) return;
      if (action === 'preview') setPreview(result);
      else {
        pending.current = false;
        resetPreview();
        setReasons({});
        setPreview(undefined);
        setChanges({});
        setSchema(undefined);
        onEdited();
      }
    } catch (problem) {
      if (current !== revision.current) return;
      setError(problem instanceof ApiError && problem.status === 409
        ? 'A newer version exists. Reload before editing again.' : 'Check the configuration values.');
    } finally {
      if (current === revision.current || action === 'apply') {
        setBusy(false);
        setSaving(false);
        if (review.current) review.current.scrollTop = 0;
      }
    }
  }
  function display(value: Value, key?: string) {
    if (key === 'delivery') return t(value === 'prepare' ? 'Prepare only' : 'Run a public Docker image');
    if ((key === 'image' || key === 'port') && !value) return '—';
    if (key === 'region') return placeName(String(value), language);
    if (typeof value === 'boolean') return t(value ? 'Enabled' : 'Disabled');
    return value === '$prefix' ? t('Automatic name') : value;
  }
  return { reasons, exposed, expose, propose, scope, confirmed, confirm, schema: count || schema?.version === version ? schema : undefined, changes, change, count, submit, preview, display, error, busy, saving, review, undo,
    cancel: () => {
      if (saving) return;
      resetPreview();
      setChanges({});
      setReasons({});
      setBusy(false);
    } };
}

export type Editor = ReturnType<typeof useConfiguration>;

export function Control({ editor, name, node }: { editor: Editor; name: string; node: string }) {
  const { t } = useI18n();
  const { changes, change, display } = editor;
  const field = editor.schema!.fields[name];
  const value = changes[name] ?? field.value;
  const label = t(field.label);
  if (field.options) return <Picker label={label} value={String(value)}
    options={field.options.map(v => [v, String(display(v, name))])} onChange={v => change(name, v, node)} />;
  if (typeof value === 'boolean') return <label><input type="checkbox" role="switch" aria-label={label}
    checked={value} onChange={e => change(name, e.target.checked, node)} /> {display(value)}</label>;
  if (typeof value === 'number') return <input type="number" aria-label={label} min={field.min} max={field.max}
    value={value || ''} onChange={e => change(name, Number(e.target.value), node)} />;
  const bucket = name === 'bucket_name';
  return <input aria-label={label} value={bucket && value === '$prefix' ? '' : value}
    placeholder={bucket ? t('Automatic name') : undefined} maxLength={field.limit}
    onChange={e => change(name, bucket && !e.target.value ? '$prefix' : e.target.value, node)} />;
}

export function AddComponent({ editor, select }: { editor: Editor; select: (node: string) => void }) {
  const { t } = useI18n();
  const options = Object.entries(editor.schema?.fields ?? {}).filter(([, field]) => field.component && !field.value);
  if (!options.length || editor.count || editor.preview || editor.busy) return null;
  return <Picker label={t('Add')} value="" options={options.map(([k, f]) => [k, t(f.label) + ' · ' + editor.display(f.default ?? '')])}
    onChange={key => {
      const field = editor.schema!.fields[key];
      if (key === 'rule') { select(field.node); editor.change(key, true, field.node); }
      else editor.propose(field.node, { [key]: true });
    }} />;
}

export function EditBar({ editor }: { editor: Editor }) {
  const { t } = useI18n();
  const { cloud } = useContext(OutputFormat);
  const { preview, display, busy, error } = editor;
  const diffs = cloud ? (preview?.cloud_diff ? { 'template.yaml': preview.cloud_diff } : {}) : preview?.diffs ?? {};
  const fields = editor.schema?.fields ?? {};
  const shared = Object.keys(preview?.changes ?? {}).find(key => fields[key]?.node === '*' || key === 'vpc_cidr');
  const entries = Object.entries(preview?.changes ?? editor.changes);
  if (!editor.count && !busy && !preview && !error) return null;
  function summary([key, value]: [string, Value]) {
    const field = fields[key];
    if (!field) return null;
    if (field.component) return <p key={key}><strong>{t(value ? 'Add' : 'Remove')} · {t(field.label)}</strong> {value && (key === 'append' ? preview?.restored ?? field.default : display(field.default ?? ''))}</p>;
    return <p key={key}><strong>{t(field.label)}</strong> · {display(field.value, key)} → {display(value, key)}</p>;
  }
  return <footer className="edit-bar" aria-label={t('Pending changes')}>
    <div className="review-body" ref={editor.review}>
      {entries.filter(([key]) => !preview?.outside.includes(key)).map(summary)}
      {error && <p role="alert">{t(error)}</p>}
      {preview && <>
      {(preview.quotes.length > 0 || preview.outside.length > 0) && <label className="edit-warning"><input type="checkbox" checked={editor.confirmed}
        onChange={event => editor.confirm(event.target.checked)} /> {t(preview.quotes.length ? 'Override my original request' : 'Include the changes outside my selection')} {preview.quotes.map(q => `“${q}”`).join(', ')}</label>}
      {preview.public && <label className="edit-warning"><input type="checkbox" checked={editor.exposed}
        onChange={event => editor.expose(event.target.checked)} /> {t(fields.http_source ? 'Allow more addresses to connect to HTTP 80, including potentially unknown visitors.' : 'Allow anyone who can reach this server to connect on this port, including strangers.')}</label>}
      {preview.error && <p role="alert">{t(preview.error === 'ami' ? 'This server image is tied to its current region.' : preview.error === 'dependency' ? 'Another component needs this subnet.' : preview.error === 'bucket' ? 'Check the bucket name.' : 'Use non-overlapping subnets inside the VPC (/16 to /28).')}</p>}
      {preview.replacement && <p className="edit-warning">{t('Replacing or deleting storage or a server can lose data. This only changes the generated files.')}</p>}
      {preview.effects.length ? <section>
        <strong>{t('Affected components')}</strong>
        {preview.effects.map(node => <div key={node} data-diff={diffs[node] ? undefined : node}>
          <strong>{friendlyName(node)}</strong>
          {preview.outside.some(key => fields[key].node === node) ? <>
            <p>{t('Outside the selected component')}</p>
            {preview.outside.filter(key => fields[key].node === node && editor.reasons[key])
              .map(key => <p key={key}>{t(editor.reasons[key])}</p>)}
            {entries.filter(([key]) => fields[key].node === node).map(summary)}
          </> : shared ? <p>{t('Uses')} {t(fields[shared].label)} · {display(fields[shared].value)} → {display(preview.changes[shared])}</p>
            : preview.changes.http_source ? <p>{t('Allowed source for HTTP 80 (IPv4 CIDR)')} · {fields.http_source.value} → {preview.changes.http_source}</p>
            : <p>{t('Linked through the network configuration.')}</p>}
        </div>)}
      </section> : <p>{t('No other components affected.')}</p>}
      {cloud && preview.valid && <Validation status={preview.cloud_status} />}
      {cloud && preview.valid && !preview.cloud_diff && <p>{t(preview.cloud_diff === undefined ? 'This run has no saved CloudFormation template. Only Terraform is available.' : 'These versions contain identical code.')}</p>}
      {!!Object.keys(diffs).length && <details className="review-code"><summary>{t('Code')}</summary>
      {Object.entries(diffs).map(([node, diff]) => <section key={node} data-diff={node}>
        <strong>{friendlyName(node)}</strong><pre className="code edit-diff" tabIndex={0}><code>{diff.split('\n').slice(2).filter(line => !line.startsWith('@@')).map((line, index) =>
          <span key={index} className={line[0] === '+' ? 'added' : line[0] === '-' ? 'removed' : undefined}>{line + '\n'}</span>)}</code></pre></section>)}</details>}
      {preview.changed_files && <details><summary>{t('Changed files')} · {preview.changed_files.length}</summary>
        {preview.changed_files.map(name => <div key={name}>{name}</div>)}</details>}
      {preview.checks && <details><summary>{t('Checks')} · {preview.checks.filter(c => c.status === 'PASS').length} {t('Passed')}</summary>
        {preview.checks.map(c => <div key={c.id}>{t(checklistLabels[c.id] ?? c.id)} · {t(c.status === 'PASS' ? 'Passed' : c.status === 'SKIPPED' ? 'Skipped' : 'Failed')}</div>)}</details>}

    </>}
    </div>
    <div className="actions">
      <strong aria-live="polite">{busy ? t(editor.saving ? 'Saving…' : 'Checking…') :
        editor.undo ? t('Undo') : t(entries.length === 1 ? '1 change' : '{{count}} changes', { count: entries.length })}</strong>
      <button className="button secondary" disabled={editor.saving} onClick={editor.cancel}>{t('Cancel')}</button>
      <button className="button primary" disabled={!preview?.valid || !!error || busy || !!preview.public && !editor.exposed ||
        !!(preview.quotes.length || preview.outside.length) && !editor.confirmed} onClick={() => editor.submit('apply')}>
        {preview?.effects.length ? t('Save · {{count}} components', { count: preview.affected.length }) : t('Save')}
      </button>
    </div>
  </footer>;
}
