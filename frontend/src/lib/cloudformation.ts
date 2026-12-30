import type { SourceBlock } from './api';

export type TemplateBlock = { name: string; start: number; end: number; text: string };

// Fixed logical IDs written by the engine in iac_agent/cloudformation.py.
const names: Record<string, string[]> = {
  'aws_s3_bucket.app': ['Bucket'],
  'aws_vpc.app': ['Vpc'],
  'aws_security_group.app': ['SecurityGroup'],
  'aws_instance.app': ['Server', 'Role', 'Profile'],
};

function logicalNames(address: string, blocks: SourceBlock[] = []) {
  if (address.startsWith('aws_route_table.')) return ['Routes', 'Internet'];
  if (address.startsWith('aws_internet_gateway.')) return ['Gateway', 'Attachment'];
  if (address.startsWith('aws_subnet.')) {
    // Subnets are numbered in the order of the Terraform file.
    const index = blocks.filter(block => block.address.startsWith('aws_subnet.'))
      .sort((a, b) => a.start_byte - b.start_byte).findIndex(block => block.address === address) + 1;
    return index ? ['Subnet' + index, 'Association' + index] : [];
  }
  return names[address] ?? [];
}

export function templateBlocks(yaml: string, address: string, blocks?: SourceBlock[]): TemplateBlock[] {
  const lines = yaml.split('\n');
  const first = lines.indexOf('Resources:') + 1;
  if (!first) return [];
  if (address === 'region') {
    const index = lines.findIndex(line => line.startsWith('Description:'));
    return index < 0 ? [] : [{ name: 'Region', start: index + 1, end: index + 1, text: lines[index] }];
  }
  return logicalNames(address, blocks).flatMap(name => {
    const start = lines.indexOf(`  ${name}:`, first);
    if (start < 0) return [];
    let end = start + 1;
    while (end < lines.length && lines[end].startsWith('   ')) end++;
    return [{ name, start: start + 1, end, text: lines.slice(start, end).join('\n') }];
  });
}

export function resourceName(address: string, yaml?: string, blocks?: SourceBlock[]) {
  return (yaml && templateBlocks(yaml, address, blocks)[0]?.name) || address;
}
