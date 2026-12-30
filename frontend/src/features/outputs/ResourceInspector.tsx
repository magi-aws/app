import { Suggestions } from '../assistant/Suggestions';
import { Controls, EditBar, type Editor } from './Configuration';
import { Source } from './Source';
import { navigateViewKeys } from '../../app/navigation';
import { useI18n } from '../../lib/i18n';
import { useEffect, useRef, useState } from 'react';
import { getResource, type ContextRef, type GraphNode, type IndexedSource, type SourceBlock, type ResourceDetails } from '../../lib/api';
import { Icon } from '../../components/Icon';
import { resourceName, templateBlocks, type TemplateBlock } from '../../lib/cloudformation';
import { placeName, resourceLabels } from '../../lib/words';
import { LoadingState, ServiceState } from '../../components/ServiceState';

const hints: Record<string, string> = {
  ec2: 'Amazon EC2 is a rented computer. You pay while it runs.',
  s3: 'Amazon S3 is online file storage. Only authorized people or software can open private files.',
  cloudfront: 'Amazon CloudFront keeps copies of your pages near visitors so they load faster.',
  vpc: 'A VPC is your private AWS network, like an office network.',
  subnet: 'A subnet divides a network into smaller address ranges.',
  security_group: 'A security group lists who can connect to the server.',
  'Address range (IPv4 CIDR)': 'The number after / sets the size of the address range.',
  'Starting image (AMI)': 'An AMI supplies the operating system for a new server.',
  'Access tokens for server information (IMDS)': 'IMDS lets software on the server read its own AWS details.',
};

function object(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function first(value: unknown) {
  return object(Array.isArray(value) ? value[0] : value);
}

function format(value: unknown): string {
  if (typeof value === 'string') return value.replace(/^\$\{(.*)\}$/, '$1');
  if (typeof value === 'boolean') return value ? 'Enabled' : 'Disabled';
  if (typeof value === 'number') return String(value);
  if (Array.isArray(value)) return value.map(format).join(', ');
  return 'Not declared';
}

function properties(detail: ResourceDetails): [string, unknown][] {
  const config = detail.configuration;
  switch (detail.type) {
    case 'vpc': return [['Address range (IPv4 CIDR)', config.cidr_block], ['Resolve names to addresses (DNS)', config.enable_dns_support]];
    case 'subnet': return [['Address range (IPv4 CIDR)', config.cidr_block], ['Give new servers a public address (IPv4)', config.map_public_ip_on_launch]];
    case 'ec2': return [
      ...(detail.blueprint && config.count !== undefined ? [['Instance count', config.count] as [string, unknown]] : []),
      ['Server size (instance type)', config.instance_type], ['Starting image (AMI)', config.ami], ['Public address (IPv4)', config.associate_public_ip_address],
      ['Encrypt the system disk (root volume)', object(config.root_block_device).encrypted], ['Access tokens for server information (IMDS)', object(config.metadata_options).http_tokens],
    ];
    case 'security_group': return [['Description', config.description]];
    case 'route_table': return detail.blueprint ? [['Connected network (VPC)', config.vpc_id]] : [['Added network paths (routes)', Array.isArray(config.route) ? config.route.length : 'None declared']];
    case 'internet_gateway': return [['Connected network (VPC)', config.vpc_id]];
    case 'cloudfront': return [['Default page', config.default_root_object], ['Site is on', config.enabled],
      ['Send HTTP visitors to HTTPS', first(config.default_cache_behavior).viewer_protocol_policy === 'redirect-to-https'],
      ['Compress files', first(config.default_cache_behavior).compress]];
    case 's3': return [
      config.bucket === undefined ? ['Storage name prefix (bucket prefix)', config.bucket_prefix] : ['Storage name (bucket name)', config.bucket],
      ['Block public access', detail.bucket_settings?.public_access_blocked],
      ['Encrypt new files by default', detail.bucket_settings?.encryption], ['Keep earlier copies (versioning)', detail.bucket_settings?.versioning],
    ];
    default: return detail.blueprint ? Object.entries(config).map(([key, value]) => [key, typeof value === 'object' ? JSON.stringify(value) : value]) : [];
  }
}

function RuleList({ direction, rules }: { direction: 'Inbound' | 'Outbound'; rules: unknown }) {
  const { t } = useI18n();
  const entries = Array.isArray(rules) ? rules.map(object) : [];
  const source = direction === 'Inbound' ? t("Source") : t("Destination");
  return (
    <section className="rule-list" aria-label={t(`${direction} rules`)}>
      <h4>{t(`${direction} rules`)}</h4>
      {entries.length ? <div className="rule-table"><table><thead><tr><th>{t("Protocol")}</th><th>{t("Ports")}</th><th>{t(source)}</th></tr></thead>
        <tbody>{entries.map((rule, index) => {
          const ports = rule.from_port === rule.to_port ? format(rule.from_port) : `${format(rule.from_port)}–${format(rule.to_port)}`;
          const peers = [rule.cidr_blocks, rule.ipv6_cidr_blocks, rule.security_groups, rule.prefix_list_ids]
            .flatMap((value) => Array.isArray(value) ? value : []);
          if (rule.self === true) peers.push('This security group');
          return <tr key={index}><td>{rule.protocol === '-1' ? t("All") : format(rule.protocol)}</td>
            <td>{rule.protocol === '-1' ? t("All") : ports}</td><td>{peers.length ? format(peers) : t("Not declared")}</td></tr>;
        })}</tbody></table></div> : <p className="muted">{Array.isArray(rules)
        ? t(`No ${direction.toLowerCase()} rules configured.`) : t(`No inline ${direction.toLowerCase()} rules declared.`)}</p>}
    </section>
  );
}

export type SourceProps = {
  template?: string; templateState: 'terraform' | 'loading' | 'missing' | 'ready' | 'error'; onOpenTemplate: (block: TemplateBlock) => void;
  file?: IndexedSource; sourceError?: boolean; onOpen: (block: SourceBlock) => void;
};

const roles: Record<string, string> = {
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
      <h4>{t(block.role === 'primary' && detail.type === 'security_group' ? 'Security group and its rules' : roles[block.role])}</h4>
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

export function ResourceInspector({ editor, runId, node, onSelect, onAttach, onAsk, onClose, onPreview, template, templateState, onOpenTemplate, ...source }: SourceProps & {
  editor: Editor; onPreview: (id: string, value: string) => void;
  runId: string; node: GraphNode; onSelect: (address: string) => void;
  onAttach: (ref: ContextRef) => void; onAsk: (ref: ContextRef, question: string) => void; onClose: () => void;
}) {
  const { t, language } = useI18n();
  const [tab, setTab] = useState('Configuration');
  const nameOf = (address: string) => resourceName(address, template, source.file?.blocks);
  const panel = useRef<HTMLElement>(null);
  const [detail, setDetail] = useState<ResourceDetails>();
  const [error, setError] = useState<unknown>(null);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    if (!detail) return;
    const value = properties(detail)[0]?.[1];
    if (value != null) onPreview(node.id, t(format(value)));
  }, [detail, node.id, onPreview, t]);
  const ask = (question: string) => onAsk({ kind: 'resource', id: node.id }, question);
  useEffect(() => {
    const controller = new AbortController();
    setError(null);
    if (panel.current) {
      panel.current.scrollTop = 0;
      panel.current.focus({ preventScroll: true });
    }
    void getResource(runId, node.id, controller.signal).then(value => { if (!controller.signal.aborted) setDetail(value); }).catch((problem) => {
      if (!controller.signal.aborted) setError(problem);
    });
    return () => controller.abort();
  }, [runId, node.id, refresh]);

  return (
    <aside ref={panel} tabIndex={-1} className="resource-inspector" aria-label={t("Resource details")}>
      <header className="resource-inspector-head">
        <div><h3>{t(resourceLabels[node.type] ?? node.type)}</h3><code>{nameOf(node.id)}</code></div>
        <div className="actions">
          <button type="button" className="button primary" onClick={() => ask(`Explain what ${node.id} does in this architecture and how it relates to the other resources.`)}><Icon name="chat" size={14} />{t("Ask MAGI")}</button>
          <button type="button" className="button secondary" onClick={() => onAttach({ kind: 'resource', id: node.id })}>{t("Add to chat")}</button>
          <button type="button" className="button secondary" aria-label={t("Close resource details")} onClick={onClose}><Icon name="close" size={18} /></button>
        </div>
      </header>
      <nav className="tabs" aria-label={t("Resource details")} onKeyDown={navigateViewKeys}>
        {['Configuration', 'Code'].map(label => <button type="button" key={label}
          tabIndex={tab === label ? 0 : -1} aria-current={tab === label} onClick={() => setTab(label)}>{t(label)}</button>)}
      </nav>
      {error ? <ServiceState problem={error} onRetry={() => setRefresh((value) => value + 1)} /> : !detail ? <LoadingState label={t("Loading resource details…")} /> : tab === 'Code' ? <>
        <strong>{templateState === 'terraform' || templateState === 'missing' ? 'Terraform' : 'CloudFormation'}</strong>
        {templateState === 'missing' && <p className="muted small">{t('This run has no saved CloudFormation template. Only Terraform is available.')}</p>}
        {templateState === 'loading' ? <LoadingState label={t('Loading CloudFormation…')} />
          : templateState === 'error' ? <p role="alert">{t('Unable to verify this source.')}</p>
          : template !== undefined ? <TemplateCode blocks={templateBlocks(template, node.id, source.file?.blocks)} onOpen={onOpenTemplate} />
          : <ResourceCode {...source} detail={detail} />}
      </> : <>
        {node.blueprint && <p className="muted small">{t('Blueprint components cannot be edited yet.')}</p>}
        {!node.blueprint && <Controls editor={editor} node={node.id} />}
        {hints[detail.type] && <p className="muted small">{t(hints[detail.type])}</p>}
        <dl className="resource-fields">
          <div><dt>{t(['region', 'cloud'].includes(detail.parent) ? 'Location (AWS Region)' : 'Part of')}</dt><dd>{detail.parent === 'cloud' ? t('Worldwide, not in one Region') : detail.parent === 'region' ? placeName(detail.region, language) : <button type="button" className="resource-link" onClick={() => onSelect(detail.parent)}>{nameOf(detail.parent)}</button>}</dd></div>
          {!!object(detail.configuration.tags).Name && <div><dt>{t("Name tag")}</dt><dd>{String(object(detail.configuration.tags).Name)}</dd></div>}
          {properties(detail).filter(([label]) => !Object.values(editor.schema?.fields ?? {}).some(field =>
            field.node === node.id && field.label === label)).map(([label, value]) => <div key={label}><dt>{t(label)}</dt><dd>{t(format(value))}</dd>
            {hints[label] && <dd className="muted small">{t(hints[label])}</dd>}</div>)}
        </dl>
        {detail.type === 'security_group' && <div className="security-rules">
          <RuleList direction="Inbound" rules={detail.configuration.ingress} />
          <RuleList direction="Outbound" rules={detail.configuration.egress} />
        </div>}
        {detail.related.map(({ label, addresses }) => <section className="resource-links" key={label}>
          <h4>{t(label)}</h4>
          <ul>{addresses.map((address) => <li key={address}><button className="resource-link" type="button" onClick={() => onSelect(address)}>{nameOf(address)}</button></li>)}</ul>
        </section>)}
        <Suggestions group={detail.type} send={ask} />
      </>}
      <EditBar editor={editor} />
    </aside>
  );
}
