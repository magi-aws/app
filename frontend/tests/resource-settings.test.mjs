import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createServer } from 'vite';

test('catalog and blueprint summaries cover every node type and preserve nested values in both languages', async () => {
  const vite = await createServer({ configFile: false, optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, watch: null, hmr: false } });
  try {
    const { settings } = await vite.ssrLoadModule('/src/features/outputs/settings.ts');
    const { vi } = await vite.ssrLoadModule('/src/locales/vi.ts');
    for (const label of ['Network segment (subnet)', 'Virtual server (EC2)', 'File storage (S3 bucket)', 'Service']) {
      assert.ok(vi[label] && vi[label] !== label, label);
    }
    const files = settings({ id: 's3', type: 's3', configuration: {}, related: [],
      children: { 'aws_s3_object.page': { key: 'index.html', content: 'Hello', content_type: 'text/html',
        lifecycle: { ignore_changes: ['content'] } } } }, { changes: {} }, s => s, 'en', true);
    assert.ok(files.some(row => row.key === 'key'));
    assert.ok(!files.some(row => ['content', 'content_type', 'ignore_changes'].includes(row.key)));
    const examples = {
      region: {}, vpc: { cidr_block: '10.0.0.0/16', enable_dns_support: true },
      subnet: { vpc_id: 'vpc', map_public_ip_on_launch: false, assign_ipv6_address_on_creation: false },
      internet_gateway: { vpc_id: 'vpc' }, eip: { instance: 'server' },
      nat_gateway: { subnet_id: 'a', allocation_id: 'ip', connectivity_type: 'public' },
      route_table: { vpc_id: 'vpc' }, route_table_association: { subnet_id: 'a', route_table_id: 'rt' },
      route: { destination_cidr_block: '0.0.0.0/0', gateway_id: 'gw', route_table_id: 'rt' },
      security_group: { ingress: [], egress: [] },
      security_group_rule: { type: 'ingress', protocol: 'tcp', from_port: 80, to_port: 80, cidr_blocks: ['0.0.0.0/0'] },
      ec2: { instance_type: 't3.micro', key_name: 'demo-key', ami: 'ami-123', count: 3,
        root_block_device: { volume_size: 20, encrypted: true }, metadata_options: { http_tokens: 'required' } },
      iam_role: { name: 'role', assume_role_policy: '{"Statement":[{"Principal":{"Service":"ec2.amazonaws.com"}}]}' },
      iam_policy: { name: 'policy', policy: 'read' }, iam_role_policy: { name: 'inline', role: 'role', policy: 'read' },
      iam_role_policy_attachment: { role: 'role', policy_arn: 'read' }, iam_instance_profile: { role: 'role' },
      s3: { bucket: 'sample-bucket' }, cloudfront: { default_root_object: 'index.html', enabled: true,
        default_cache_behavior: [{ allowed_methods: ['GET', 'HEAD'], compress: true }] },
      dynamodb_table: { name: 'orders', hash_key: 'id', billing_mode: 'PROVISIONED', read_capacity: 1, write_capacity: 1,
        ttl: [{ enabled: true, attribute_name: 'expires' }], point_in_time_recovery: [{ enabled: true }], tags: { Owner: 'test' } },
    };
    for (const [type, configuration] of Object.entries(examples)) {
      const detail = { id: type, type, blueprint: true, region: 'eu-central-1', configuration, related: [] };
      for (const language of ['vi', 'en']) {
        const t = text => language === 'vi' ? vi[text] ?? text : text;
        const summary = settings(detail, { changes: {} }, t, language, false);
        const full = settings(detail, { changes: {} }, t, language, true);
        assert.ok(summary.length && summary.length <= 3, type);
        assert.ok(summary.some(row => row.key !== 'region' || type === 'region'), type);
        for (const row of [...summary, ...full]) {
          assert.ok(row.help && row.label && !row.field, type);
          assert.doesNotMatch(row.label, /_/);
          if (language === 'vi') assert.ok(Object.values(vi).includes(row.help), row.help);
        }
        const keys = full.map(row => row.key);
        for (const key of Object.keys(configuration)) {
          if (!['tags', 'root_block_device', 'metadata_options', 'default_cache_behavior'].includes(key)) {
            assert.ok(keys.includes(key), type + '.' + key);
          }
        }
        if (type === 'ec2') for (const key of ['volume_size', 'encrypted', 'http_tokens']) assert.ok(keys.includes(key));
        if (type === 'dynamodb_table') assert.ok(full.some(row => row.label === 'Owner' && row.value === 'test'));
        if (type === 'cloudfront') assert.ok(full.some(row => row.value === 'GET, HEAD'));
      }
    }
  } finally { await vite.close(); }
});
