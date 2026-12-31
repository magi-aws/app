import type { Language } from './i18n';

/** Names for AWS ids. The id always stays visible next to the name. */
const places: Record<string, [string, string]> = {
  'ap-southeast-1': ['Singapore', 'Singapore'],
  'ap-northeast-1': ['Tokyo', 'Tokyo'],
  'eu-central-1': ['Frankfurt', 'Frankfurt'],
  'us-east-1': ['N. Virginia', 'Bắc Virginia'],
  'us-east-2': ['Ohio', 'Ohio'],
  'us-west-1': ['N. California', 'Bắc California'],
  'us-west-2': ['Oregon', 'Oregon'],
  'eu-west-1': ['Ireland', 'Ireland'],
  'eu-west-2': ['London', 'London'],
  'eu-west-3': ['Paris', 'Paris'],
  'ap-southeast-2': ['Sydney', 'Sydney'],
  'ap-northeast-2': ['Seoul', 'Seoul'],
  'ap-south-1': ['Mumbai', 'Mumbai'],
};

export function placeName(region: string, language: Language) {
  const names = places[region];
  return names ? `${names[language === 'vi' ? 1 : 0]} (${region})` : region;
}

export const resourceLabels: Record<string, string> = {
  vpc: 'Amazon VPC', subnet: 'Subnet', ec2: 'Amazon EC2', s3: 'Amazon S3', cloudfront: 'Amazon CloudFront',
  dynamodb_table: 'Amazon DynamoDB', eip: 'Elastic IP', nat_gateway: 'NAT gateway', route: 'Route',
  route_table_association: 'Route table association', security_group_rule: 'Security group rule',
  iam_role: 'IAM role', iam_policy: 'IAM policy', iam_role_policy: 'Inline role policy',
  iam_role_policy_attachment: 'Role policy attachment', iam_instance_profile: 'Instance profile',
  route_table: 'Route table', security_group: 'Security group', internet_gateway: 'Internet gateway',
};

const awsTypes: Record<string, string> = { instance: 'ec2', s3_bucket: 's3', cloudfront_distribution: 'cloudfront' };

/** Service name of a resource. The Terraform name is shown only when it separates two similar parts. */
export function friendlyName(address: string) {
  const match = /^aws_(\w+)\.(.+)$/.exec(address);
  if (!match) return address;
  const type = awsTypes[match[1]] ?? match[1];
  const label = resourceLabels[type] ?? type;
  return match[2] === 'app' || type === 'route_table' || type === 'iam_role' ? label : `${label} · ${match[2]}`;
}

export function diagramWords(xml: string, language: Language) {
  return language === 'vi' ? xml.replaceAll('value="chosen by AWS"', 'value="AWS tự chọn"') : xml;
}
