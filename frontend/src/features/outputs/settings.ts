import type { ResourceDetails } from '../../lib/api';
import type { Language, Translate } from '../../lib/i18n';
import { placeName } from '../../lib/words';
import type { Editor } from './Configuration';

const copy: Record<string, [string, string]> = {
  region: ['AWS Region', 'The Region determines where AWS stores and runs regional resources.'],
  bucket: ['Bucket name', 'This name identifies the bucket across AWS.'],
  bucket_prefix: ['Bucket name prefix', 'Terraform adds a unique suffix to this prefix.'],
  versioning: ['Keep earlier copies', 'Keep copies when files change.'],
  access: ['Who can read', 'Public access blocks limit how files can be shared.'],
  sse_algorithm: ['Encryption', 'This protects new files stored in the bucket.'],
  block_public_acls: ['Block public ACLs', 'S3 rejects new public access lists.'],
  block_public_policy: ['Block public policies', 'S3 rejects new policies that grant public access.'],
  ignore_public_acls: ['Ignore public ACLs', 'S3 ignores existing public grants in access lists.'],
  restrict_public_buckets: ['Restrict public buckets', 'This limits access even when a bucket has a public policy.'],
  object_ownership: ['File ownership', 'This determines who owns uploaded files.'],
  key: ['File name', 'This is the path to the file inside S3.'],
  content_type: ['File format', 'The browser uses this to display the file.'],
  content: ['Initial content', 'This is the initial page uploaded to S3.'],
  ignore_changes: ['Ignore changes to', 'Terraform leaves these later changes alone.'],
  name: ['Name', 'AWS uses this name to identify the resource.'],
  name_prefix: ['Name prefix', 'AWS adds a suffix to complete this name.'],
  description: ['Description', 'This records what the component or rule is for.'],
  count: ['Instance count', 'This is how many identical servers to create.'],
  instance_type: ['Server size', 'Larger servers can cost more.'],
  ami: ['Operating system', 'An AMI supplies the operating system for a new server.'],
  volume_size: ['Disk size', 'This is the capacity of the system disk in GiB.'],
  volume_type: ['Disk type', 'This determines the performance and price of the disk.'],
  encrypted: ['Disk encryption', 'Encryption protects data stored on the disk.'],
  internet: ['Internet access', 'A public address alone does not guarantee an Internet connection.'],
  associate_public_ip_address: ['Public address (IPv4)', 'This requests a public IPv4 address for the server.'],
  iam_instance_profile: ['Instance profile', 'The profile connects EC2 to its IAM role.'],
  role: ['Permissions (IAM role)', 'The role controls which AWS services the server can use.'],
  policy: ['IAM policy', 'This document specifies allowed or denied actions.'],
  policy_arn: ['Attached policy', 'This policy grants permissions to the role.'],
  assume_role_policy: ['Trusted services', 'Only trusted identities can assume this role.'],
  key_name: ['SSH key', 'The corresponding private key is used to sign in.'],
  http_tokens: ['IMDS tokens', 'IMDS lets software on the server read its own AWS details.'],
  http_put_response_hop_limit: ['IMDS hop limit', 'This limits how far an IMDS response can travel.'],
  user_data: ['Startup script', 'These commands run when the server starts for the first time.'],
  user_data_replace_on_change: ['Replace on script change', 'Changing the startup script can replace this server.'],
  depends_on: ['Requires', 'These components must be ready first.'],
  availability_zone: ['Availability Zone', 'This is a separate location within a Region.'],
  cidr_block: ['Address range', 'The number after / sets the size of the address range.'],
  enable_dns_support: ['DNS resolution', 'DNS finds the IP address for a name.'],
  enable_dns_hostnames: ['DNS hostnames', 'This allows AWS to assign DNS names to servers.'],
  map_public_ip_on_launch: ['Public IP on launch', 'New servers in this subnet can receive a public IPv4 address automatically.'],
  assign_ipv6_address_on_creation: ['Automatic IPv6', 'This assigns IPv6 addresses when creating network interfaces.'],
  vpc_id: ['VPC', 'This is the network containing the resource.'],
  subnet_id: ['Subnet', 'The subnet supplies addresses for this resource.'],
  vpc_security_group_ids: ['Security groups', 'Security groups control connections to and from the server.'],
  security_group_id: ['Security group', 'This rule belongs to the linked security group.'],
  route_table_id: ['Route table', 'The table decides where network traffic goes.'],
  route: ['Routes', 'Each destination range points to the next gateway.'],
  destination_cidr_block: ['Destination', 'This range selects the traffic that follows the route.'],
  gateway_id: ['Internet gateway', 'This connects a VPC to the Internet.'],
  nat_gateway_id: ['NAT gateway', 'Private servers can initiate connections through this gateway.'],
  connectivity_type: ['Connection type', 'A public NAT gateway uses an Elastic IP.'],
  allocation_id: ['Elastic IP', 'This is the fixed public address assigned to the gateway.'],
  instance: ['Amazon EC2', 'This server uses the fixed address.'],
  ingress: ['Inbound', 'These rules specify which connections can reach the server.'],
  egress: ['Outbound', 'These rules specify where the server can connect.'],
  type: ['Direction', 'The rule applies to incoming or outgoing traffic.'],
  protocol: ['Protocol', 'This is the network protocol allowed by the rule.'],
  from_port: ['First port', 'The range of allowed ports starts here.'],
  to_port: ['Last port', 'The range of allowed ports ends here.'],
  cidr_blocks: ['IPv4 ranges', 'These are the IPv4 addresses allowed by this rule.'],
  ipv6_cidr_blocks: ['IPv6 ranges', 'These are the IPv6 addresses allowed by this rule.'],
  prefix_list_ids: ['Address lists', 'These lists group network ranges together.'],
  security_groups: ['Peer groups', 'These groups can communicate under this rule.'],
  self: ['Same group', 'The rule applies to other members of this security group.'],
  default_root_object: ['Default page', 'Visitors see this page when they open the site.'],
  enabled: ['Site is on', 'This makes the site available through CloudFront.'],
  domain_name: ['Origin', 'CloudFront retrieves files from this location.'],
  origin_id: ['Origin ID', 'This identifies the source of files within CloudFront.'],
  origin_access_control_id: ['Origin access control', 'This lets CloudFront sign requests to a private bucket.'],
  target_origin_id: ['Selected origin', 'Requests are sent to this origin.'],
  allowed_methods: ['Allowed methods', 'Visitors may use these HTTP methods.'],
  cached_methods: ['Cached methods', 'CloudFront caches responses to these methods.'],
  viewer_protocol_policy: ['Send HTTP visitors to HTTPS', 'This redirects visitors to an encrypted connection.'],
  compress: ['Compress files', 'Smaller files take less time to download.'],
  cache_policy_id: ['Cache policy', 'This controls how CloudFront reuses responses.'],
  response_headers_policy_id: ['Response headers', 'CloudFront adds these headers to responses.'],
  error_code: ['Original error', 'This error triggers a custom response.'],
  response_code: ['Returned status', 'Visitors receive this HTTP status instead.'],
  response_page_path: ['Error page', 'This page appears when the error occurs.'],
  restriction_type: ['Geographic restriction', 'This controls which countries can reach the site.'],
  cloudfront_default_certificate: ['Default certificate', 'CloudFront provides this certificate for HTTPS.'],
  origin_access_control_origin_type: ['Origin type', 'This identifies the service that stores the files.'],
  signing_behavior: ['Sign requests', 'This determines when CloudFront signs a request.'],
  signing_protocol: ['Signature protocol', 'This specifies how CloudFront signs requests.'],
  billing_mode: ['Billing mode', 'Usage or reserved capacity determines the bill.'],
  hash_key: ['Partition key', 'This separates items into partitions.'],
  range_key: ['Sort key', 'This orders items within a partition.'],
  read_capacity: ['Read capacity', 'This sets the provisioned read capacity.'],
  write_capacity: ['Write capacity', 'This sets the provisioned write capacity.'],
  attribute_name: ['Expiry field', 'This field stores the expiry time of an item.'],
  attribute_type: ['Data type', 'This is the type of the key value.'],
  ttl: ['Automatic expiry', 'DynamoDB can remove expired items automatically.'],
  point_in_time_recovery: ['Point-in-time recovery', 'This allows restoring an earlier state of the table.'],
  server_side_encryption: ['Server-side encryption', 'This protects stored table data.'],
  tags: ['Name tag', 'Tags help identify and group resources.'],
  related: ['Linked resources', 'These resources reference this component in the design.'],
  http_source: ['Who can visit', '0.0.0.0/0 allows everyone.'],
  application: ['Application label', 'Shown in the handoff files only.'],
  delivery: ['Installation', 'Prepare installs an Nginx test page.'],
  image: ['Public Docker image', 'Use a public image such as nginx:stable without credentials.'],
  port: ['HTTP port inside Docker', 'The server still listens on HTTP 80.'],
  tcp_port: ['TCP port', 'This is the port open to incoming connections.'],
  tcp_source: ['Source (IPv4 CIDR)', 'Only this address range can connect.'],
};

type Config = Record<string, unknown>;
export type Setting = { key: string; group: string; label: string; help: string; value: unknown; field?: string };

// Cards carry only what identifies or changes a design. Everything else is in the configuration view.
const summaries: Record<string, string[]> = {
  region: ['region'], vpc: ['cidr_block'], subnet: ['cidr_block', 'availability_zone', 'map_public_ip_on_launch'],
  internet_gateway: ['vpc_id'], route_table: ['route'], route: ['destination_cidr_block', 'gateway_id', 'nat_gateway_id'],
  route_table_association: ['subnet_id', 'route_table_id'], nat_gateway: ['subnet_id', 'connectivity_type'],
  security_group: ['ingress', 'egress', 'http_source'],
  security_group_rule: ['type', 'from_port', 'cidr_blocks'],
  eip: ['instance', 'region'], ec2: ['instance_type', 'volume_size', 'internet'],
  s3: ['bucket', 'access', 'versioning'],
  cloudfront: ['default_root_object', 'viewer_protocol_policy', 'compress'],
  dynamodb_table: ['name', 'billing_mode', 'hash_key'],
  iam_role: ['name', 'assume_role_policy'], iam_instance_profile: ['name', 'role'],
  iam_policy: ['name', 'policy'], iam_role_policy: ['name', 'role', 'policy'],
  iam_role_policy_attachment: ['role', 'policy_arn'],
};

function object(value: unknown): Config {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Config : {};
}
function list(value: unknown) {
  return (Array.isArray(value) ? value : value ? [value] : []).map(object);
}

function rules(value: Config[], t: Translate, direction: string) {
  if (!value.length) return t(direction === 'ingress' ? 'No inbound rules configured.' : 'No outbound rules configured.');
  return value.map(rule => {
    const ports = rule.from_port === rule.to_port ? rule.from_port : rule.from_port + '–' + rule.to_port;
    const peers = [rule.cidr_blocks, rule.ipv6_cidr_blocks, rule.prefix_list_ids, rule.security_groups].flat().filter(Boolean);
    if (rule.self) peers.push(t('This security group'));
    return (rule.protocol === '-1' ? t('All') : String(rule.protocol).toUpperCase() + ' ' + ports) +
      ' · ' + peers.map(p => p === '0.0.0.0/0' ? t('Everyone') : p).join(', ');
  });
}

const values: Record<string, string> = {
  public: 'Public', private: 'Private', ingress: 'Inbound', egress: 'Outbound', none: 'None', always: 'Always',
  BucketOwnerEnforced: 'Bucket owner', PAY_PER_REQUEST: 'Per request', PROVISIONED: 'Provisioned', content: 'Content',
  'redirect-to-https': 'Enabled', S: 'Text',
};

export function settings(detail: ResourceDetails, editor: Editor, t: Translate, language: Language, full: boolean) {
  const { configuration: config, children = {}, type, id } = detail;
  const fields = editor.schema?.fields ?? {};
  const rows: Setting[] = [];
  const aliases: Record<string, string> = {
    bucket: 'bucket_name', volume_size: 'disk_size', default_root_object: 'default_page',
    cidr_block: type === 'vpc' ? 'vpc_cidr' : Object.keys(fields).find(k => k.startsWith('subnet') && fields[k].node === id) ?? '',
    tags: 'tag_' + id,
  };
  function add(key: string, value: unknown, group = 'General', label?: string) {
    const name = aliases[key] ?? key;
    const schema = fields[name];
    const field = schema && !detail.blueprint && (schema.node === id || schema.node === '*' && !id.startsWith('aws_iam_') && type !== 'cloudfront')
      ? name : undefined;
    if (field) {
      const current = editor.changes[field] ?? schema.value;
      value = editor.display(current, field);
      if (name === 'http_source' && current === '0.0.0.0/0') value = t('Everyone');

    }
    if (value == null) return;
    if (typeof value === 'boolean') value = t(value ? 'Enabled' : 'Disabled');
    if (key === 'region' && id !== 'region' && !full) value = String(value).split(' (')[0];
    if (key === 'volume_size' && typeof value === 'number') value = String(value) + ' GiB';
    const [title, help] = copy[key] ?? copy.related;
    rows.push({ key, group: t(group), label: label ?? t(title), help: t(help), value, field });
  }
  const owned = (kind: string) => Object.entries(children).filter(([address]) => address.startsWith('aws_' + kind + '.')).map(([, body]) => body);
  const global = type === 'cloudfront' || type.startsWith('iam_');
  if (!global) add('region', detail.region ? placeName(detail.region, language) : t('Choose at launch'));
  const access = detail.bucket_settings;
  if (type === 's3') {
    add('bucket', config.bucket ?? (config.bucket_prefix ? t('Automatic name') + ' · ' + config.bucket_prefix + '…' : t('Automatic name')));
    add('access', access?.public_access_blocked ? t('Private') : t('Check permissions'), 'Access');
    add('versioning', access?.versioning && access.versioning !== 'Not declared' ? t(access.versioning) : false, 'Storage');
  }
  if (type === 'ec2') {
    if (!object(config.root_block_device).volume_size) add('volume_size', t('From the AMI'), 'Storage');
    add('internet', config.associate_public_ip_address ? t('Public IPv4') : t('Private'), 'Network');
    if (!owned('iam_role').length && (!full || !config.iam_instance_profile)) add('role', config.iam_instance_profile ?? t('No role'), 'Access');
    for (const key of ['application', 'delivery', 'image', 'port']) {
      if (['image', 'port'].includes(key) && (editor.changes.delivery ?? fields.delivery?.value) !== 'container') continue;
      add(key, undefined);
    }
  }
  if (type === 'route_table') {
    const routes = [...list(config.route), ...owned('route')];
    if (!full || !routes.length) add('route', routes.length ? routes.map(r => [r.destination_cidr_block ?? r.cidr_block, ' → ', r.gateway_id ?? r.nat_gateway_id]) : t('No additional routes'), 'Network');
  }
  if (type === 'security_group') {
    add('http_source', undefined, 'Access');
    if (editor.changes.rule ?? fields.rule?.value) {
      add('tcp_port', undefined, 'Access');
      add('tcp_source', undefined, 'Access');
    }
    for (const direction of ['ingress', 'egress']) {
      const entries = [...list(config[direction]), ...owned('security_group_rule').filter(r => r.type === direction)];
      if (!full || !entries.length) add(direction, rules(entries, t, direction), 'Access');
    }
  }

  const sections: Record<string, string> = {
    metadata_options: 'Security', root_block_device: 'Storage', route: 'Network', tags: 'Tags',
    default_cache_behavior: 'Storage', origin: 'Network', restrictions: 'Access', viewer_certificate: 'Security',
    custom_error_response: 'Error pages', attribute: 'Storage', ttl: 'Storage', point_in_time_recovery: 'Storage',
    server_side_encryption: 'Security', versioning_configuration: 'Storage',
  };
  function walk(body: Config, section = 'General', parent = '') {
    for (const [key, raw] of Object.entries(body)) {
      if (key === '__is_block__' || key === 'bucket' || key === 'status' && parent === 'versioning_configuration') continue;
      if (key === 'tags') {
        for (const [tag, value] of Object.entries(object(raw))) {
          if (tag !== 'Name') add('related', value, 'Tags', tag);
        }
        continue;
      }
      if (key === 'route' && type === 'route_table' && !full) continue;
      if (key === 'ingress' || key === 'egress') {
        list(raw).forEach((rule, i) => walk(rule, t(key === 'ingress' ? 'Inbound' : 'Outbound') + ' ' + (i + 1), key));
        continue;
      }
      if (raw && typeof raw === 'object' && (!Array.isArray(raw) || typeof raw[0] === 'object')) {
        const items = list(raw);
        items.forEach((item, i) => walk(item, t(sections[key] ?? section) + (items.length > 1 ? ' ' + (i + 1) : ''), key));
        continue;
      }
      let value = raw;
      if (key === 'enabled' && parent) { add(parent, value, section); continue; }
      if (typeof raw === 'string') {
        const data = raw.match(/^\$\{(data\.[^.]+\.[^.]+)\./);
        if (key === 'ami' && raw.includes('aws_ssm_parameter.al2023')) value = 'Amazon Linux 2023';
        else if (data) value = detail.lookups?.[data[1]] ?? raw;
        else if (key === 'policy' && raw.includes('cloudfront.amazonaws.com')) value = t('Read files') + ' · Amazon CloudFront';
        else if (key === 'assume_role_policy') {
          try { value = JSON.parse(raw.replaceAll('\\"', '"')).Statement[0].Principal.Service; } catch { /* Keep the original policy. */ }
        } else if (key === 'description' || ['http_tokens', 'status', 'type', 'connectivity_type', 'billing_mode',
          'signing_behavior', 'object_ownership', 'viewer_protocol_policy', 'restriction_type'].includes(key)) value = t(values[raw] ?? raw);
      }
      if (key === 'ignore_changes') value = t('Content');
      if (key === 'allowed_methods' || key === 'cached_methods') value = Array.isArray(raw) ? raw.join(', ') : raw;
      if (key === 'origin_access_control_id') value = 'CloudFront OAC';
      if (key === 'role' && type === 'ec2') {
        if (parent === 'aws_iam_role_policy_attachment') continue;
        value = owned('iam_role')[0]?.name_prefix ? owned('iam_role')[0].name_prefix + '…' : raw;
      }
      const group = ['user_data', 'user_data_replace_on_change', 'depends_on'].includes(key) ? 'Startup'
        : ['vpc_id', 'subnet_id', 'associate_public_ip_address', 'availability_zone', 'map_public_ip_on_launch', 'assign_ipv6_address_on_creation'].includes(key) ? 'Network'
        : ['vpc_security_group_ids', 'iam_instance_profile', 'key_name'].includes(key) ? 'Access' : section;
      add(key === 'type' && parent === 'attribute' ? 'attribute_type' : key, value, group);
    }
  }
  walk(config);
  const groups: Record<string, string> = {
    aws_s3_object: 'Files', aws_s3_bucket_server_side_encryption_configuration: 'Storage',
    aws_s3_bucket_public_access_block: 'Security', aws_route: 'Network', aws_route_table_association: 'Network',
    aws_iam_instance_profile: 'Instance profile', aws_iam_role: 'IAM role', aws_cloudfront_origin_access_control: 'Origin access control',
  };
  for (const [address, body] of Object.entries(children)) {
    const kind = address.split('.')[0];

    if (kind === 'aws_route_table_association' && type === 'route_table') continue;
    if (full || kind.includes('encryption') || kind === 'aws_iam_instance_profile') {
      const { route_table_id, ...rest } = body;
      walk(route_table_id ? rest : body, kind === 'aws_s3_object' ? t('File') + ' · ' + body.key : groups[kind] ?? 'Access', kind);
    }
  }
  for (const link of detail.related) {
    if (link.label !== 'Security groups') add(link.label, link.addresses, 'Network', t(link.label));
  }
  add('tags', object(config.tags).Name, 'Tags');
  if (full) {
    const order = ['General', 'Storage', 'Network', 'Access', 'Security', 'Tags'].map(label => t(label));
    const rank = (row: Setting) => order.includes(row.group) ? order.indexOf(row.group) : order.length;
    return rows.sort((a, b) => rank(a) - rank(b) || Number(!!b.field) - Number(!!a.field));
  }
  return (summaries[type] ?? []).map(key => rows.find(row => row.key === key)).filter((row): row is Setting => !!row).slice(0, 3);
}
