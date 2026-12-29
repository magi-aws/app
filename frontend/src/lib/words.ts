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
  vpc: 'Private network (VPC)', subnet: 'Network segment (subnet)', ec2: 'Virtual server (EC2)', s3: 'File storage (S3 bucket)',
  dynamodb_table: 'DynamoDB table', eip: 'Elastic IP', nat_gateway: 'NAT gateway', route: 'Route',
  route_table_association: 'Route table association', security_group_rule: 'Security group rule',
  iam_role: 'IAM role', iam_policy: 'IAM policy', iam_role_policy: 'Inline role policy',
  iam_role_policy_attachment: 'Role policy attachment', iam_instance_profile: 'Instance profile',
  route_table: 'Network paths (route table)', security_group: 'Traffic filter (security group)', internet_gateway: 'Internet connection (Internet Gateway)',
};

/** Labels the engine writes into the diagram. Only the preview is translated; the downloaded file is unchanged. */
const diagram: Record<string, string> = {
  'VPC': 'Mạng riêng (VPC)',
  'Public subnet': 'Mạng con công khai',
  'Isolated subnet': 'Mạng con riêng',
  'EC2': 'Máy chủ (EC2)',
  'Private S3': 'Kho tệp (S3)',
  'Internet Gateway': 'Cổng Internet',
  'Route table': 'Đường đi mạng',
  'Security group': 'Bộ lọc kết nối',
  'Internet / clients': 'Người dùng Internet',
  '1 · HTTP 80': '1 · Mở web',
  '2 · SG allows ingress': '2 · Được phép',
  'No verified inbound Internet path': 'Không có đường vào từ Internet',
  'Blue arrows: request / response · configured route + SG, not a live probe': 'Mũi tên xanh: đường đi theo cấu hình, chưa kiểm tra kết nối thật',
};

export function diagramWords(xml: string, language: Language) {
  if (language !== 'vi') return xml;
  return xml.replace(/(\bvalue=")([^"]*)(")/g, (all, start, label, end) => diagram[label] ? start + diagram[label] + end : all);
}
