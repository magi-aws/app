import type { ChatMessage, ContextRef, RunError } from './api';
import type { Translate } from './i18n';
import { placeName, resourceLabels, friendlyName } from './words';

const questions: Record<string, [string, string]> = {
  workload: ['What would you like to build or run on AWS?', 'For example, a server for your website, private storage, or a network. Describe your goal; I will ask for the details we need.'],
  region: ['Which AWS region should I use?', 'You can enter a region code or a location, such as Singapore.'],
  ec2_access: ['Does the EC2 instance need any inbound or outbound access?', 'The isolated template works for an instance that does not need internet access or incoming connections.'],
  public_ip_conflict: ['Should the EC2 instance be directly accessible or stay isolated?', 'Direct access using its public IPv4 address conflicts with the request to keep it isolated.'],
  vpc_cidr: ['What IPv4 CIDR should the VPC use?', 'Enter a valid IPv4 range that contains your requested subnets.'],
  subnet_cidr_outside_vpc: ['What IPv4 CIDRs should the subnets use?', 'Each subnet must be inside the VPC and its range must not overlap another subnet.'],
  ec2_subnet: ['Which subnet should contain the EC2 instance?', 'Enter the IPv4 CIDR of that subnet.'],
};

const errors: Record<string, string> = {
  INPUT_BLOCKED: 'Please remove any passwords or API keys from the request and try again.',
  UNAUTHORIZED: 'The web app could not authenticate with the API.',
  ORIGIN_NOT_ALLOWED: 'This site is not allowed to reach the API.',
  STALE_QUESTIONS: 'The questions changed. Loading the latest version.',
  STALE_CONVERSATION: 'This chat changed. Loading the latest version.',
  RUN_IN_PROGRESS: 'Wait for the current run to finish before asking about its output.',
  CONTEXT_NOT_FOUND: 'That attachment is not available in this run.',
  RUN_NOT_FOUND: 'This request was not found in the local database.',
  CONVERSATION_NOT_FOUND: 'This conversation was not found. Start a new chat or select another conversation.',
  TURN_IN_PROGRESS: 'The assistant is still processing your previous message. Reload to check its progress.',
  TURN_INTERRUPTED: 'The previous turn was interrupted. Start a new conversation to continue.',
  ORCHESTRATION_ERROR: 'The assistant could not complete this action. Your earlier results are still available.',
  INVALID_INPUT: 'The message is empty or longer than the API allows.',
  INVALID_ANSWER: 'This answer could not be accepted. Refresh the question and try again.',
  ANSWER_LIMIT: 'This request has reached its answer limit. Please start a new chat with the full request.',
  MODEL_UNAVAILABLE: 'The model provider is unavailable. Please try again.',
  ENGINE_NOT_CONFIGURED: 'Connect a generation engine to create or inspect Terraform. You can continue discussing your AWS design here.',
  ENGINE_UNAVAILABLE: 'The generation engine is unavailable. Your conversation is saved; try again when it is connected.',
  ENGINE_RESPONSE_INVALID: 'The generation engine returned an incomplete response. Please try again.',
  COST_UNAVAILABLE: 'Price lookup is temporarily unavailable. Your saved infrastructure is still available; try calculating again.',
  MODEL_OUTPUT_INVALID: 'The model returned incomplete information. Please rephrase the request and try again.',
  RENDERER_ERROR: 'The generated Terraform did not pass the structure check.',
  REPAIR_LIMIT: 'The configuration still missed one or more requirements after two repair attempts.',
  VALIDATOR_UNAVAILABLE: 'Terraform CLI or its local provider files are unavailable.',
  TERRAFORM_CHECK_FAILED: 'The generated configuration did not pass Terraform validation.',
  ARTIFACT_NOT_FOUND: 'This file is not available for the current request.',
  RESOURCE_NOT_FOUND: 'This resource is not available in the published architecture.',
};

export function errorCopy({ code, message, status }: RunError & { status?: number }) {
  if (code === 'UNSUPPORTED_REQUIREMENT') {
    const detail = message?.match(/^Ngoài catalog:\s*(.+)$/iu)?.[1];
    const translated = detail?.split('; ').map((item) => ({
      'Dùng VPC có sẵn': 'using an existing VPC',
      'Kết nối mạng ngoài mẫu cô lập': 'network access outside the isolated template',
      'S3 công khai': 'public S3 access',
    })[item] ?? item).filter((item) => /^[\x20-\x7e]+$/.test(item));
    return translated?.length
      ? `The current AWS catalog does not support this part of your request: ${translated.join('; ')}.`
      : 'The current AWS catalog does not cover this request. I can build isolated VPC and EC2 layouts or a private S3 bucket.';
  }
  return errors[code] ?? (status ? `The API returned HTTP ${status}.` : 'I could not complete this request.');
}

export function messageCopy(message: ChatMessage, t: Translate = (value) => value, locale = 'en-US') {
  if (message.role === 'user' || message.kind === 'text') return message.text;
  if (message.kind === 'question') {
    if (message.question.fields?.length) return message.question.fields.filter(q => !q.confirmed).map(q => q.prompt).join('\n');
    const wording = !message.language && questions[message.question.id];
    return wording ? wording.map((value) => t(value)).join('\n\n') : [message.question.prompt, message.question.reason].filter(Boolean).map((value) => t(value!)).join('\n\n');
  }
  if (message.kind === 'error') {
    // The engine already names the unsupported parts in the reply language.
    if (message.error.code === 'UNSUPPORTED_REQUIREMENT' && /^(?:Danh mục AWS hiện tại chưa hỗ trợ: |The current AWS catalog does not support: )/.test(message.error.message ?? '')) {
      return message.error.message!;
    }
    if (message.error.code === 'UNSUPPORTED_REQUIREMENT' && locale.startsWith('vi')) {
      return t('The current AWS catalog does not cover this request. I can build isolated VPC and EC2 layouts or a private S3 bucket.');
    }
    return t(errorCopy(message.error));
  }
  const resources = message.workloads.map((type) => t(resourceLabels[type] ?? type));
  const description = resources.length ? new Intl.ListFormat(locale).format(resources) : t('your infrastructure');
  const location = message.region ? t(' in {{region}}', { region: locale.startsWith('vi') ? placeName(message.region, 'vi') : message.region }) : '';
  return t('I wrote the code for {{description}}{{location}}.', { description, location }) + ' '
    + t('No AWS resources were created.') + (message.choices ? '\n\n' + message.choices : '');
}

export const checklistLabels: Record<string, string> = {
  'blueprint.coverage': 'Blueprint resources, counts, properties and links',
  'terraform.hcl': 'Valid Terraform HCL',
  'catalog.preflight': 'Supported resources and provider',
  'terraform.init': 'Terraform provider initialized',
  'terraform.validate': 'Terraform CLI validation',
  'aws.region': 'Requested AWS region',
  'catalog.workloads': 'Requested resource types and quantities',
  'vpc.cidr': 'VPC IPv4 CIDR',
  'subnet.isolated': 'Isolated subnets and routes',
  'ec2.subnet_cidr': 'Correct subnet for EC2',
  'ec2.instance_type': 'Requested EC2 instance type',
  'ec2.ami': 'AMI or AMI input variable',
  'ec2.isolated': 'EC2 isolation and security settings',
  's3.private': 'S3 public access blocked and encryption enabled',
  's3.name': 'Requested bucket name',
  's3.versioning': 'Requested bucket versioning',
  'web.region': 'Right region',
  'web.network': 'Network and Internet path ready',
  'web.http_only': 'Only web traffic can come in, SSH stays closed',
  'web.instance': 'Right server size and encrypted disk',
  'web.ssm_access': 'Server is managed through Session Manager',
  'web.structure': 'All web server parts present',
  'web.ami_source': 'Official Amazon Linux image',
  'site.bucket': 'Bucket settings match your request',
  'site.private': 'Bucket closed to the public',
  'site.encryption': 'Files encrypted at rest',
  'site.pages': 'Home page and 404 page ready',
  'site.signed_origin': 'CloudFront signs every request to the bucket',
  'site.distribution': 'HTTPS, compression and security headers on',
  'site.source_arn': 'Only this CloudFront can read the bucket',
  'site.contract': 'No unexpected resources or settings',
  tflint: 'TFLint scan',
  checkov: 'Checkov scan',
};

export function attachmentLabel(reference: ContextRef) {
  return reference.kind === 'check' ? checklistLabels[reference.id] ?? reference.id : friendlyName(reference.id);
}
