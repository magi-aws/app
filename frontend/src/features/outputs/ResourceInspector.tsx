import { useI18n } from '../../lib/i18n';
import { useEffect, useRef, useState } from 'react';
import { getResource, type ContextRef, type GraphNode, type ResourceDetails } from '../../lib/api';
import { Icon } from '../../components/Icon';
import { LoadingState, ServiceState } from '../../components/ServiceState';

const resourceLabels: Record<string, string> = {
  vpc: 'VPC', subnet: 'Subnet', ec2: 'EC2 instance', s3: 'S3 bucket',
  route_table: 'Route table', security_group: 'Security group', internet_gateway: 'Internet Gateway',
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
    case 'vpc': return [['IPv4 CIDR', config.cidr_block], ['DNS support', config.enable_dns_support]];
    case 'subnet': return [['IPv4 CIDR', config.cidr_block], ['Map public IPv4 on launch', config.map_public_ip_on_launch]];
    case 'ec2': return [
      ['Instance type', config.instance_type], ['AMI', config.ami], ['Public IPv4', config.associate_public_ip_address],
      ['Encrypted root volume', object(config.root_block_device).encrypted], ['IMDS tokens', object(config.metadata_options).http_tokens],
    ];
    case 'security_group': return [['Description', config.description]];
    case 'route_table': return [['Custom routes', Array.isArray(config.route) ? config.route.length : 'None declared']];
    case 'internet_gateway': return [['Attached VPC', config.vpc_id]];
    case 's3': return [
      config.bucket === undefined ? ['Bucket name prefix', config.bucket_prefix] : ['Bucket name', config.bucket],
      ['Block public access', detail.bucket_settings?.public_access_blocked],
      ['Default encryption', detail.bucket_settings?.encryption], ['Versioning', detail.bucket_settings?.versioning],
    ];
    default: return [];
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

export function ResourceInspector({ runId, node, onSelect, onAttach, onAsk, onClose, onPreview }: {
  onPreview: (id: string, value: string) => void;
  runId: string; node: GraphNode; onSelect: (address: string) => void;
  onAttach: (ref: ContextRef) => void; onAsk: (ref: ContextRef, question: string) => void; onClose: () => void;
}) {
  const { t } = useI18n();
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
    if (panel.current) panel.current.scrollTop = 0;
    void getResource(runId, node.id, controller.signal).then(setDetail).catch((problem) => {
      if (!controller.signal.aborted) setError(problem);
    });
    return () => controller.abort();
  }, [runId, node.id, refresh]);

  return (
    <aside ref={panel} className="resource-inspector" aria-label={t("Resource details")}>
      <header className="resource-inspector-head">
        <div><h3>{t(resourceLabels[node.type] ?? node.type)}</h3><code>{node.id}</code></div>
        <div className="actions">
          <button type="button" className="button primary" onClick={() => ask(`Explain what ${node.id} does in this architecture and how it relates to the other resources.`)}><Icon name="chat" size={14} />{t("Ask MAGI")}</button>
          <button type="button" className="button secondary" onClick={() => onAttach({ kind: 'resource', id: node.id })}>{t("Add to chat")}</button>
          <button type="button" className="button secondary" aria-label={t("Close resource details")} onClick={onClose}>×</button>
        </div>
      </header>
      {/* Configuration and source controls belong between identity and actions. */}
      <div className="resource-questions" aria-label={t("Questions about this resource")}>
        <span>{t("Explore this resource")}</span>
        <button type="button" onClick={() => ask(`How is ${node.id} connected to other resources in this Terraform configuration?`)}>{t("Connections ")}<Icon name="arrow" size={12} /></button>
        <button type="button" onClick={() => ask(`Review the security settings declared for ${node.id}. Explain what is verified and what still needs checking.`)}>{t("Security settings ")}<Icon name="arrow" size={12} /></button>
      </div>
      {error ? <ServiceState problem={error} onRetry={() => setRefresh((value) => value + 1)} /> : !detail ? <LoadingState label={t("Loading resource details…")} /> : <>
        <dl className="resource-fields">
          <div><dt>{t("Scope")}</dt><dd>{detail.parent === 'region' ? detail.region : <button type="button" className="resource-link" onClick={() => onSelect(detail.parent)}>{detail.parent}</button>}</dd></div>
          {properties(detail).map(([label, value]) => <div key={label}><dt>{t(label)}</dt><dd>{t(format(value))}</dd></div>)}
        </dl>
        {detail.type === 'security_group' && <div className="security-rules">
          <RuleList direction="Inbound" rules={detail.configuration.ingress} />
          <RuleList direction="Outbound" rules={detail.configuration.egress} />
        </div>}
        {detail.related.map(({ label, addresses }) => <section className="resource-links" key={label}>
          <h4>{t(label)}</h4>
          <ul>{addresses.map((address) => <li key={address}><button className="resource-link" type="button" onClick={() => onSelect(address)}>{address}</button></li>)}</ul>
        </section>)}
        <details className="resource-configuration"><summary>{t("Terraform attributes")}</summary>
          <pre className="code" tabIndex={0}><code>{JSON.stringify(detail.configuration, null, 2)}</code></pre>
        </details>
      </>}
    </aside>
  );
}
