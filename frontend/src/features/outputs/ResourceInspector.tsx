import { Controls, EditBar, type Editor } from './Configuration';
import { Source } from './Source';
import { navigateViewKeys } from '../../app/navigation';
import { useI18n } from '../../lib/i18n';
import { useEffect, useRef, useState } from 'react';
import { getResource, type ContextRef, type GraphNode, type IndexedSource, type SourceBlock, type ResourceDetails } from '../../lib/api';
import { Icon } from '../../components/Icon';
import { LoadingState, ServiceState } from '../../components/ServiceState';

const resourceLabels: Record<string, string> = {
  vpc: 'Private network (VPC)', subnet: 'Network segment (subnet)', ec2: 'Virtual server (EC2)', s3: 'File storage (S3 bucket)',
  dynamodb_table: 'DynamoDB table', eip: 'Elastic IP', nat_gateway: 'NAT gateway', route: 'Route',
  route_table_association: 'Route table association', security_group_rule: 'Security group rule',
  iam_role: 'IAM role', iam_policy: 'IAM policy', iam_role_policy: 'Inline role policy',
  iam_role_policy_attachment: 'Role policy attachment', iam_instance_profile: 'Instance profile',
  route_table: 'Network paths (route table)', security_group: 'Traffic filter (security group)', internet_gateway: 'Internet connection (Internet Gateway)',
};

const hints: Record<string, string> = {
  vpc: 'A VPC separates your network from other AWS networks.',
  subnet: 'A subnet divides a network into smaller address ranges.',
  security_group: 'A security group controls which connections a server allows.',
  'Address range (IPv4 CIDR)': 'The number after / sets the size of the address range.',
  'Starting image (AMI)': 'An AMI supplies the operating system for a new server.',
  'Access tokens for server information (IMDS)': 'IMDS lets software on the server read its own AWS details.',
};

function object(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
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
  file?: IndexedSource; sourceError?: boolean; onOpen: (block: SourceBlock) => void;
};

const roles: Record<string, string> = {
  profile: "Server identity (IAM instance profile)", role: "Server permissions (IAM role)", policy: "Attached permissions (IAM policy)",
  primary: 'Resource declaration', public_access: 'Block public access', encryption: 'Encrypt new files by default',
  versioning: 'Keep earlier copies (versioning)', association: 'Route table association', route: 'Route',
  ingress: 'Inbound rules', egress: 'Outbound rules', security_group_rule: 'Security group rule',
};

function ResourceCode({ detail, file, sourceError, onOpen }: SourceProps & { detail: ResourceDetails }) {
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

export function ResourceInspector({ editor, runId, node, onSelect, onAttach, onAsk, onClose, onPreview, ...source }: SourceProps & {
  editor: Editor; onPreview: (id: string, value: string) => void;
  runId: string; node: GraphNode; onSelect: (address: string) => void;
  onAttach: (ref: ContextRef) => void; onAsk: (ref: ContextRef, question: string) => void; onClose: () => void;
}) {
  const { t } = useI18n();
  const [tab, setTab] = useState('Configuration');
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
        <div><h3>{t(resourceLabels[node.type] ?? node.type)}</h3><code>{node.id}</code></div>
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
      {error ? <ServiceState problem={error} onRetry={() => setRefresh((value) => value + 1)} /> : !detail ? <LoadingState label={t("Loading resource details…")} /> : tab === 'Code' ? <><strong>Terraform</strong><ResourceCode {...source} detail={detail} /></> : <>
        {node.blueprint && <p className="muted small">{t('Blueprint components cannot be edited yet.')}</p>}
        {!node.blueprint && <Controls editor={editor} node={node.id} />}
        {hints[detail.type] && <p className="muted small">{t(hints[detail.type])}</p>}
        <dl className="resource-fields">
          <div><dt>{t(detail.parent === 'region' ? 'Location (AWS Region)' : 'Part of')}</dt><dd>{detail.parent === 'region' ? detail.region : <button type="button" className="resource-link" onClick={() => onSelect(detail.parent)}>{detail.parent}</button>}</dd></div>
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
          <ul>{addresses.map((address) => <li key={address}><button className="resource-link" type="button" onClick={() => onSelect(address)}>{address}</button></li>)}</ul>
        </section>)}
        <div className="resource-questions" aria-label={t("Questions about this resource")}>
          <span>{t("Explore this resource")}</span>
          <button type="button" onClick={() => ask(`How is ${node.id} connected to other resources in this Terraform configuration?`)}>{t("Connections ")}<Icon name="arrow" size={12} /></button>
          <button type="button" onClick={() => ask(`Review the security settings declared for ${node.id}. Explain what is verified and what still needs checking.`)}>{t("Security settings ")}<Icon name="arrow" size={12} /></button>
        </div>
      </>}
      <EditBar editor={editor} />
    </aside>
  );
}
