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
  const dialog = useRef<HTMLDialogElement>(null);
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

  const proposing = useRef(false);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  function propose(node: string, values: Record<string, Value>, explanation: Record<string, string> = {}) {
    setReasons(explanation);
    proposing.current = true;
    setScope(node);
    setChanges(values);
  }
  useEffect(() => {
    if (proposing.current && count) {
      proposing.current = false;
      void submit('preview');
    }
  }, [changes]);

  function change(key: string, value: Value, node: string) {
    if (preview || busy) return;
    if (!count) {
      const focused = document.activeElement;
      if (focused?.closest('.edit-fields')) requestAnimationFrame(() => focused.scrollIntoView({ block: 'nearest' }));
    }
    setScope(node);
    const next = { ...changes, [key]: value };
    if (key === 'delivery' && value === 'prepare') {
      delete next.image;
      delete next.port;
    }
    if (value === schema?.fields[key].value) delete next[key];
    setChanges(next);
  }
  async function submit(action: 'preview' | 'apply', restore = false) {
    if (busy) return;
    setError('');
    setBusy(true);
    if (action === 'preview') setUndo(restore);
    dialog.current?.show();
    dialog.current?.focus();
    try {
      const result = await editRun<Preview>(runId, { action, version: schema?.version, conversation, language, changes, scope,
        undo: action === 'preview' ? restore : undo, confirmed, public: exposed, token: preview?.token, conversationVersion: preview?.conversationVersion });
      if (action === 'preview') setPreview(result);
      else {
        pending.current = false;
        dialog.current?.close();
        setPreview(undefined);
        setChanges({});
        setSchema(undefined);
        onEdited();
      }
    } catch (problem) {
      setError(problem instanceof ApiError && problem.status === 409
        ? 'A newer version exists. Reload before editing again.' : 'Check the configuration values.');
    } finally {
      setBusy(false);
      if (dialog.current) dialog.current.scrollTop = 0;
    }
  }
  function display(value: Value, key?: string) {
    if (key === 'delivery') return t(value === 'prepare' ? 'Prepare only' : 'Run a public Docker image');
    if ((key === 'image' || key === 'port') && !value) return '—';
    if (key === 'region') return placeName(String(value), language);
    if (typeof value === 'boolean') return t(value ? 'Enabled' : 'Disabled');
    return value === '$prefix' ? t('Automatic name') : value;
  }
  return { reasons, exposed, expose, propose, scope, confirmed, confirm, schema: count || schema?.version === version ? schema : undefined, changes, change, count, submit, preview, display, error, busy, dialog,
    cancel: () => { if (!busy) { setChanges({}); setReasons({}); } }, close: () => { expose(false); confirm(false); setPreview(undefined); setError(''); } };
}

export type Editor = ReturnType<typeof useConfiguration>;

// These fit every part of the design or only label it, so they stay behind "More settings".
const secondary = (key: string) => key === 'region' || key === 'application' || key.startsWith('tag_');

// Shown on hover, so the form keeps its place while someone edits it.
const help: Record<string, string> = {
  disk_size: 'Encrypted storage for the server. ', application: 'Shown in the handoff files only. ',
  delivery: 'Prepare installs an Nginx test page. ', port: 'The server still listens on HTTP 80.',
  http_source: '0.0.0.0/0 allows everyone. ', region: 'Applies to all components. ',
  versioning: 'Keep copies when files change. ', instance_type: 'Larger servers can cost more. ',
  vpc_cidr: 'The number after / sets the size of the address range. ',
};

export function hasMainFields(editor: Editor, node: string) {
  return Object.entries(editor.schema?.fields ?? {}).some(([key, field]) => field?.node === node && !secondary(key));
}

export function Controls({ editor, node, more = false }: { editor: Editor; node: string; more?: boolean }) {
  const { t } = useI18n();
  const { changes, change, display } = editor;
  if (editor.preview || editor.busy) return null;
  if (more && (editor.error || editor.count && editor.scope !== node)) return null;
  if (editor.error && !editor.dialog.current?.open) return <p role="alert">{t(editor.error)}</p>;
  if (editor.count && editor.scope !== node) return <p>{t('Pending changes')} · {friendlyName(editor.scope)}</p>;
  return <div className="edit-fields">{Object.entries(editor.schema?.fields ?? {}).map(([key, field]) => {
    if (!field) return null;
    if (field.component || secondary(key) !== more) return null;
    if (field.node === '*' && !Object.values(editor.schema?.fields ?? {}).some(f => f.node === node)) return null;
    if (['image', 'port'].includes(key) && (changes.delivery ?? editor.schema?.fields.delivery.value) !== 'container') return null;
    if (key.startsWith('tcp_') && !(changes.rule ?? editor.schema?.fields.rule.value)) return null;
    if (field.node !== node && field.node !== '*') return null;
    const value = changes[key] ?? field.value;
    const label = t(field.label);
    return <div key={key} title={help[key] && t(help[key])}>
      <div>{label}</div>
      {field.options ? <Picker label={label} value={String(value)} options={field.options.map(v => [v, String(display(v, key))])}
        onChange={v => change(key, v, node)} /> : typeof value === 'boolean'
        ? <label><input type="checkbox" role="switch" aria-label={label} checked={value} onChange={e => change(key, e.target.checked, node)} /> {display(value)}</label>
        : typeof value === 'number' ? <input type="number" aria-label={label} min={field.min} max={field.max} value={value || ''}
          onChange={e => change(key, Number(e.target.value), node)} />
        : <input aria-label={label} value={key === 'bucket_name' && value === '$prefix' ? '' : value}
          placeholder={key === 'bucket_name' ? t('Automatic name') : undefined} maxLength={field.limit}
          onChange={e => change(key, key === 'bucket_name' && !e.target.value ? '$prefix' : e.target.value, node)} />}
      {key === 'image' && <small className="muted">{t('Example: nginx:stable. Do not enter credentials.')}</small>}
    </div>;
  })}
    {!more && Object.entries(editor.schema?.fields ?? {}).map(([key, field]) =>
      field.node === node && field.component && (field.value || key === 'rule') && !editor.count ?
        <button key={key} className="button secondary remove-component" onClick={() => change(key, !field.value, node)}>
          {t(field.value ? 'Remove' : 'Add')} · {t(field.label)}
        </button> : null)}
  </div>;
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
  return editor.count && !editor.preview && !editor.busy ? <footer className="edit-bar actions">
    <span>{t(editor.count === 1 ? '1 unapplied change' : '{{count}} unapplied changes', { count: editor.count })}</span>
    <button className="button primary" onClick={() => editor.submit('preview')}>{t('Review and save')}</button>
    <button className="button secondary" onClick={editor.cancel}>{t('Cancel')}</button>
  </footer> : null;
}

export function EditDialog({ editor }: { editor: Editor }) {
  const { t } = useI18n();
  const { cloud } = useContext(OutputFormat);
  const { preview, display, busy, error } = editor;
  const diffs = cloud ? (preview?.cloud_diff ? { 'template.yaml': preview.cloud_diff } : {}) : preview?.diffs ?? {};
  const fields = editor.schema?.fields ?? {};
  const shared = Object.keys(preview?.changes ?? {}).find(key => fields[key]?.node === '*' || key === 'vpc_cidr');
  const entries = Object.entries(preview?.changes ?? {});
  function summary([key, value]: [string, Value]) {
    const field = fields[key];
    if (!field) return null;
    if (field.component) return <p key={key}><strong>{t(value ? 'Add' : 'Remove')} · {t(field.label)}</strong> {value && (key === 'append' ? preview?.restored ?? field.default : display(field.default ?? ''))}</p>;
    return <p key={key}><strong>{t(field.label)}</strong> · {display(field.value, key)} → {display(value, key)}</p>;
  }
  return <dialog tabIndex={-1} className="edit-dialog" onKeyDown={e => { if (e.key === 'Escape' && !busy) { e.stopPropagation(); editor.dialog.current?.close(); } }} ref={editor.dialog} onClose={editor.close} aria-label={t('Preview')}
    onCancel={event => { if (busy) event.preventDefault(); }}>
    <h3>{t('Preview')}</h3>
    {error && <p role="alert">{t(error)}</p>}
    {preview && <>
      {entries.filter(([key]) => !preview.outside.includes(key)).map(summary)}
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
      {Object.entries(diffs).map(([node, diff]) => <section key={node} data-diff={node}>
        <strong>{friendlyName(node)}</strong><pre className="code edit-diff" tabIndex={0}><code>{diff.split('\n').slice(2).filter(line => !line.startsWith('@@')).map((line, index) =>
          <span key={index} className={line[0] === '+' ? 'added' : line[0] === '-' ? 'removed' : undefined}>{line + '\n'}</span>)}</code></pre></section>)}
      {preview.changed_files && <details><summary>{t('Changed files')} · {preview.changed_files.length}</summary>
        {preview.changed_files.map(name => <div key={name}>{name}</div>)}</details>}
      {preview.checks && <details><summary>{t('Checks')} · {preview.checks.filter(c => c.status === 'PASS').length} {t('Passed')}</summary>
        {preview.checks.map(c => <div key={c.id}>{t(checklistLabels[c.id] ?? c.id)} · {t(c.status === 'PASS' ? 'Passed' : c.status === 'SKIPPED' ? 'Skipped' : 'Failed')}</div>)}</details>}

    </>}
    <div className="actions">
      <button className="button secondary" disabled={busy} onClick={() => { if (!error) editor.cancel(); editor.dialog.current?.close(); }}>{t(error ? 'Close' : 'Cancel')}</button>
      {preview?.valid && !error && <button className="button primary" disabled={busy || !!preview.public && !editor.exposed || !!(preview.quotes.length || preview.outside.length) && !editor.confirmed} onClick={() => editor.submit('apply')}>{preview.effects.length ? t('Save · {{count}} components', { count: preview.affected.length }) : t('Save')}</button>}
      {busy && <span role="status">{t('Processing…')}</span>}
    </div>
  </dialog>;
}
