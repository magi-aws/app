import { Suggestions } from '../assistant/Suggestions';
import { Control, EditBar, type Editor } from './Configuration';
import { Source } from './Source';
import { navigateViewKeys } from '../../app/navigation';
import { useI18n } from '../../lib/i18n';
import { Fragment, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { getResource, type ContextRef, type GraphNode, type IndexedSource, type SourceBlock, type ResourceDetails } from '../../lib/api';
import { Icon } from '../../components/Icon';
import { resourceName, templateBlocks, type TemplateBlock } from '../../lib/cloudformation';
import { resourceLabels } from '../../lib/words';
import { settings, type Setting } from './settings';
import { LoadingState, ServiceState } from '../../components/ServiceState';

export type SourceProps = {
  template?: string; templateState: 'terraform' | 'loading' | 'missing' | 'ready' | 'error'; onOpenTemplate: (block: TemplateBlock) => void;
  file?: IndexedSource; sourceError?: boolean; onOpen: (block: SourceBlock) => void;
};

const roles: Record<string, string> = {
  origin_access: 'Origin access control', object: 'File', ownership: 'File ownership',
  profile: "Server identity (IAM instance profile)", role: "Server permissions (IAM role)", policy: "Attached permissions (IAM policy)",
  primary: 'Resource declaration', public_access: 'Block public access', encryption: 'Encrypt new files by default',
  versioning: 'Keep earlier copies (versioning)', association: 'Route table association', route: 'Route',
  ingress: 'Inbound rules', egress: 'Outbound rules', security_group_rule: 'Security group rule',
};

function TemplateCode({ blocks, onOpen }: { blocks: TemplateBlock[]; onOpen: (block: TemplateBlock) => void }) {
  const { t } = useI18n();
  const [notice, setNotice] = useState('');
  if (!blocks.length) return <p>{t('No matching declaration.')}</p>;
  return <>{blocks.map(block => <section key={block.name} className="resource-block">
    <h4>{block.name}</h4>
    <div className="small muted">template.yaml · {block.start}–{block.end}</div>
    <Source text={block.text} first={block.start} label={block.name} yaml />
    <div className="actions">
      <button type="button" className="button secondary" onClick={async () => {
        try {
          await navigator.clipboard.writeText(block.text);
          setNotice(block.name);
        } catch { setNotice('error'); }
      }}>{t(notice === block.name ? 'Copied' : 'Copy')}</button>
      <button type="button" className="button secondary open-file" onClick={() => onOpen(block)}>{t('Open in full file')}</button>
    </div>
  </section>)}{notice === 'error' && <p role="alert">{t('Could not copy.')}</p>}</>;
}

function ResourceCode({ detail, file, sourceError, onOpen }: Pick<SourceProps, 'file' | 'sourceError' | 'onOpen'> & { detail: ResourceDetails }) {
  const { t } = useI18n();
  const [notice, setNotice] = useState('');
  if (sourceError) return <p role="alert">{t('Unable to verify this source.')}</p>;
  if (!file) return <LoadingState label={t('Loading Terraform…')} />;
  const blocks = detail.source_blocks;
  if (blocks.some(block => block.sha256 !== file.sha256 || block.path !== file.path)) {
    return <p role="alert">{t('Unable to verify this source.')}</p>;
  }
  if (!blocks.length) return <p>{t('No matching declaration.')}</p>;
  const bytes = new TextEncoder().encode(file.text);
  return <>{blocks.map(block => {
    const text = new TextDecoder().decode(bytes.subarray(block.start_byte, block.end_byte));
    return <section key={block.address} className="resource-block">
      <h4>{t(block.role === 'primary' && detail.type === 'security_group' ? 'Security group and its rules' : block.role === 'policy' && detail.type === 's3' ? 'Bucket policy' : roles[block.role])}</h4>
      <div className="small muted">{block.path} · {block.pointer ?? `${block.start_line}–${block.end_line}`}</div>
      {!block.pointer && <Source text={text} first={block.start_line} label={block.address} />}
      <div className="actions">
        {!block.pointer && <button type="button" className="button secondary" onClick={async () => {
          try {
            await navigator.clipboard.writeText(text);
            setNotice(block.address);
          } catch { setNotice('error'); }
        }}>{t(notice === block.address ? 'Copied' : 'Copy')}</button>}
        <button type="button" className="button secondary open-file" onClick={() => onOpen(block)}>{t('Open in full file')}</button>
      </div>
    </section>;
  })}{notice === 'error' && <p role="alert">{t('Could not copy. You can download the Terraform file instead.')}</p>}</>;
}

const network = ['vpc', 'subnet', 'internet_gateway', 'eip', 'nat_gateway', 'route_table', 'route', 'route_table_association', 'security_group', 'security_group_rule'];
const order = ['region', ...network];
const stencils: Record<string, string> = {
  region: 'group_region', vpc: 'group_vpc2', subnet: 'group_security_group', route_table: 'router',
  route: 'router', route_table_association: 'router', security_group_rule: 'security_group', eip: 'elastic_ip_address',
  iam_role: 'role', iam_instance_profile: 'role', iam_policy: 'policy', iam_role_policy: 'policy',
  iam_role_policy_attachment: 'policy', dynamodb_table: 'dynamodb',
};

type InspectorProps = SourceProps & {
  editor: Editor; onPreview: (id: string, value: string) => void;
  runId: string; nodes: GraphNode[]; icons: Record<string, string[]>; region: string;
  selected?: GraphNode; full: boolean; onSelect: (address: string, full?: boolean) => void;
  onAttach: (ref: ContextRef) => void; onAsk: (ref: ContextRef, question: string) => void; onClose: () => void;
};

function SettingRow({ row, editor, id, full, children }: {
  row: Setting; editor: Editor; id: string; full: boolean; children: ReactNode;
}) {
  const { t } = useI18n();
  const [help, show] = useState(false);
  const [inline, edit] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const pending = editor.undo || !!editor.count && (editor.scope !== id ||
    Object.keys(editor.changes).some(key => editor.schema?.fields[key]?.component && !(key === 'rule' && editor.changes.rule)));
  const editable = row.field && !pending && !editor.saving;
  const quick = editable && ['versioning', 'instance_type', 'disk_size', 'http_source'].includes(row.field!);
  const locked = t(pending && row.field ? 'Finish the pending edit first' : 'Not editable in MAGI yet');
  return <div ref={ref} data-setting={row.key}>
    <dt>{row.label}{full && <button className="setting-icon" aria-label={t('About {{name}}', { name: row.label })}
      aria-expanded={help} onClick={() => show(!help)}><Icon name="help" size={14} /></button>}</dt>
    <dd>{editable && (full || inline) ? <Control editor={editor} node={id} name={row.field!} /> : <>
      {children}
      {!full && quick && <button className="setting-icon" aria-label={t('Edit {{name}}', { name: row.label })}
        onClick={() => {
          edit(true);
          requestAnimationFrame(() => ref.current?.querySelector<HTMLElement>('input, .picker')?.focus());
        }}><Icon name="pencil" size={14} /></button>}
      {full && !editable && <span className="setting-lock" tabIndex={0} aria-label={locked}><Icon name="lock" size={14} /></span>}
    </>}</dd>
    {full && help && <dd className="setting-help">{row.help}</dd>}
  </div>;
}

export function ResourceInspector({ editor, runId, nodes, icons, region, selected, full, onSelect, onAttach, onAsk, onClose,
  onPreview, template, templateState, onOpenTemplate, ...source }: InspectorProps) {
  const { t, language } = useI18n();
  const [tab, setTab] = useState('Configuration');
  const panel = useRef<HTMLElement>(null);
  const [details, setDetails] = useState<Record<string, ResourceDetails>>({});
  const [errors, setErrors] = useState<Record<string, unknown>>({});
  const [refresh, setRefresh] = useState(0);
  const [menu, setMenu] = useState('');
  // The services come first. Network and permission parts support them, so they stay on one line until selected.
  const support = (node: GraphNode) => order.includes(node.type) || node.type.startsWith('iam_');
  const rank = (node: GraphNode) => !support(node) ? -1 : order.includes(node.type) ? order.indexOf(node.type) : order.length;
  const sorted = [...nodes].sort((a, b) => rank(a) - rank(b));
  const ids = sorted.map(n => n.id).join(',');
  const file = source.file;
  const regionDetail: ResourceDetails = { id: 'region', type: 'region', parent: 'cloud', region, configuration: {},
    source_blocks: file?.provider ? [{ ...file.provider, sha256: file.sha256, path: file.path }] : [], related: [] };
  const detail = selected?.id === 'region' ? regionDetail : selected && details[selected.id];
  const id = selected?.id;
  const fields = editor.schema?.fields ?? {};

  useEffect(() => {
    const controller = new AbortController();
    setErrors({});
    for (const node of nodes) {
      if (node.id === 'region') continue;
      void getResource(runId, node.id, controller.signal).then(value => {
        if (!controller.signal.aborted) setDetails(old => ({ ...old, [node.id]: value }));
      }).catch(problem => {
        if (!controller.signal.aborted) setErrors(old => ({ ...old, [node.id]: problem }));
      });
    }
    return () => controller.abort();
  }, [runId, ids, refresh]);

  const loaded = sorted.slice(0, sorted.findIndex(n => n.id === id) + 1).every(n => n.id === 'region' || details[n.id] || errors[n.id]);
  useLayoutEffect(() => {
    const target = panel.current?.querySelector<HTMLElement>(full ? '.resource-back' : '.resource-card[aria-current=true]');
    if (!panel.current?.contains(document.activeElement) || full || document.activeElement?.matches('.resource-card')) target?.focus({ preventScroll: true });
    target?.scrollIntoView({ block: 'nearest' });
  }, [id, full, loaded]);
  useEffect(() => {
    if (!detail) return;
    const value = settings(detail, editor, t, language, false)[0]?.value;
    if (typeof value === 'string') onPreview(detail.id, value);
  }, [id, details, onPreview, language, editor.schema]);
  useEffect(() => {
    if (!full) setTab('Configuration');
    setMenu('');
  }, [id, full]);
  useLayoutEffect(() => {
    if (menu) panel.current?.querySelector('.resource-menu')?.scrollIntoView({ block: 'nearest' });
  }, [menu]);

  function title(node: GraphNode) {
    const peers = nodes.filter(n => n.type === node.type);
    return (resourceLabels[node.type] ?? 'Region') + (peers.length > 1 ? ' ' + (peers.indexOf(node) + 1) : '');
  }
  function icon(node: GraphNode) {
    const name = stencils[node.type] ?? node.type;
    return <svg className={'aws-icon aws-' + name} viewBox="-6 -6 72 72" aria-hidden="true">
      {icons[name]?.map((d, i) => <path key={i} d={d} fill="white" />)}
    </svg>;
  }
  function link(node: GraphNode, text = title(node)) {
    return <button className="resource-link" title={resourceName(node.id, template, file?.blocks)}
      onClick={() => onSelect(node.id)}>{icon(node)}{text}</button>;
  }
  function render(value: unknown, owner: string, nested = false): ReactNode {
    if (Array.isArray(value)) return value.length ? value.map((part, i) => nested
      ? <span key={i}>{render(part, owner, true)}</span> : <span className="setting-item" key={i}>{render(part, owner, true)}</span>) : t('None');
    const raw = String(value ?? '').replace(/^\$\{(.*)\}$/, '$1');
    const target = nodes.find(n => raw === n.id || raw.startsWith(n.id + '.'));
    if (target && target.id !== owner) return link(target);
    if (target) return title(target);
    if (raw.startsWith('aws_')) {
      const kind = raw.split('.')[0].slice(4);
      const parent = kind === 'route' || kind === 'route_table_association' ? nodes.find(n => n.type === 'route_table') : undefined;
      return parent ? link(parent, resourceLabels[kind]) : resourceLabels[kind] ?? raw;
    }
    return raw || '—';
  }
  function open(node: GraphNode, mode: string) {
    setTab(mode);
    onSelect(node.id, true);
  }
  function actions(node: GraphNode) {
    const reference = { kind: 'resource' as const, id: node.id };
    return <div className="resource-actions" onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget)) setMenu('');
    }} onKeyDown={event => {
      if (event.key === 'Escape' && menu) {
        event.stopPropagation();
        event.currentTarget.querySelector('button')?.focus();
        setMenu('');
      }
    }}>
      <button className="icon-button" aria-label={t('Resource actions')} aria-expanded={menu === node.id}
        onClick={() => setMenu(menu ? '' : node.id)}><Icon name="more" size={16} /></button>
      {menu === node.id && <div className="resource-menu" onClick={() => setMenu('')}>
        <button onClick={() => node.id === 'region' ? onAsk(reference, t('What does the Region {{name}} mean for this design?', { name: region })) : onAttach(reference)}>
          <Icon name="chat" size={16} />{t('Ask MAGI')}</button>
        <button onClick={() => open(node, 'Code')}><Icon name="code" size={16} />{t('View source code')}</button>
        {editor.schema?.undo && !editor.busy && !editor.count && !editor.preview &&
          <button onClick={() => editor.submit('preview', true)}><Icon name="refresh" size={16} />{t('Undo')}</button>}
        {node.id !== 'region' && <Suggestions group={node.type} send={question => onAsk(reference, question)} />}
      </div>}
    </div>;
  }
  function chip(node: GraphNode) {
    const dirty = editor.preview?.affected.includes(node.id) || Object.keys(editor.changes).some(k =>
      fields[k]?.node === node.id || k === 'region' && node.id === 'region');
    return <>{icon(node)}<span>{title(node)}</span>{dirty && <span className="dirty-dot" aria-label={t('Changed, not applied')} />}</>;
  }
  function rows(items: Setting[], node: GraphNode) {
    return <dl className={full ? 'edit-fields' : 'resource-fields'}>{items.map((row, i) =>
      <SettingRow key={row.key + i} row={row} editor={editor} id={node.id} full={full}>
        {row.key === 'region' && node.id !== 'region' ? link(nodes[0], String(row.value)) : render(row.value, node.id)}
      </SettingRow>)}</dl>;
  }
  function content(node: GraphNode) {
    if (errors[node.id]) return <ServiceState problem={errors[node.id]} onRetry={() => setRefresh(value => value + 1)} />;
    const data = node.id === 'region' ? regionDetail : details[node.id];
    if (!data) return <LoadingState label={t('Loading resource details…')} />;
    if (full && tab === 'Code') return <>
      <strong>{templateState === 'terraform' || templateState === 'missing' ? 'Terraform' : 'CloudFormation'}</strong>
      {templateState === 'missing' && <p className="muted small">{t('This run has no saved CloudFormation template. Only Terraform is available.')}</p>}
      {templateState === 'loading' ? <LoadingState label={t('Loading CloudFormation…')} />
        : templateState === 'error' ? <p role="alert">{t('Unable to verify this source.')}</p>
        : template !== undefined ? <TemplateCode blocks={templateBlocks(template, node.id, file?.blocks)} onOpen={onOpenTemplate} />
        : <ResourceCode {...source} detail={data} />}
    </>;
    const items = settings(data, editor, t, language, full);
    if (!full) return rows(items, node);
    const groups = [...new Set(items.map(item => item.group))];
    return <>
      {groups.map(group => <section key={group} className="setting-section">
        <h4>{group}</h4>{rows(items.filter(item => item.group === group), node)}
      </section>)}
      {!editor.count && !editor.undo && Object.entries(fields).map(([key, field]) =>
        field.node === node.id && field.component && (field.value || key === 'rule') ?
          <button key={key} className="button secondary remove-component" onClick={() => editor.change(key, !field.value, node.id)}>
            {t(field.value ? 'Remove' : 'Add')} · {t(field.label)}
          </button> : null)}
    </>;
  }
  return <aside ref={panel} className="resource-inspector" aria-label={t('Resource details')}>
    <header className="resource-inspector-head">
      {full && selected ? <>
        <button className="icon-button resource-back" aria-label={t('Back to list')} onClick={() => onSelect(selected.id)}><Icon name="arrow" size={16} /></button>
        <h3 className="resource-chip" title={resourceName(selected.id, template, file?.blocks)}>{chip(selected)}</h3>
        {actions(selected)}
      </> : <h3>{t('Resources')} · {nodes.length}</h3>}
      <button className="icon-button" aria-label={t('Close resource details')} onClick={onClose}><Icon name="close" size={16} /></button>
    </header>
    {full && <nav className="tabs" aria-label={t('Resource details')} onKeyDown={navigateViewKeys}>
      {['Configuration', 'Code'].map(label => <button type="button" key={label}
        tabIndex={tab === label ? 0 : -1} aria-current={tab === label} onClick={() => setTab(label)}>{t(label)}</button>)}
    </nav>}
    <div className="resource-scroll" key={full ? tab + id : 'list'}>
      {full && selected ? content(selected) : sorted.map((node, i) => <Fragment key={node.id}>
        {(!i || support(node) !== support(sorted[i - 1])) && <h4 className="resource-group">{t(support(node) ? 'Network and access' : 'Services')}</h4>}
        <article className={support(node) ? 'resource-card support' : 'resource-card'} tabIndex={0} data-resource={node.id} aria-current={node.id === id}
          onClick={event => { if (!(event.target as Element).closest('button, input, label')) onSelect(node.id); }}
          onKeyDown={event => {
            if (event.target !== event.currentTarget) return;
            if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onSelect(node.id); }
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
              event.preventDefault();
              const next = sorted[sorted.indexOf(node) + (event.key === 'ArrowUp' ? -1 : 1)];
              if (next) onSelect(next.id);
            }
          }}>
          <header>
            <h3 title={resourceName(node.id, template, file?.blocks)}><button className="resource-chip" onClick={() => open(node, 'Configuration')}>{chip(node)}</button></h3>
            <button className="configure" onClick={() => open(node, 'Configuration')}>{t('Configuration')}</button>
            {actions(node)}
          </header>
          {content(node)}
        </article>
      </Fragment>)}
    </div>
    <EditBar editor={editor} />
  </aside>;
}
