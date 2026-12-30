"""Keep checked inputs with the conversation until the user confirms them."""
import re

from .brief import REGIONS, regions_in
from .choices import default_command
from .planning import RATES, estimate
from .survey import notice
from .steps import engine_reply
from .text import answer_key, normal


def confirms(text):
    return normal(text).strip(' .!') in ('tao code', 'create the code')


def ready(draft, brief):
    record = brief.get('intake', {}).get('steps', {})
    return (draft and draft.get('design') and not record.get('missing')
            and not record.get('ambiguous') and not record.get('blocked'))


def card(draft, version, vi):
    spec = draft['spec']
    services, settings = [], []
    web = 'delivery' in spec
    if spec.get('vpc') or web:
        services.append('Amazon VPC')
        if spec.get('vpc_cidr'):
            settings.extend([spec['vpc_cidr'], ', '.join(spec['subnet_cidrs'])])
    if spec.get('ec2') or web:
        services.append('Amazon EC2')
        settings = [spec['instance_type'], ('HTTP công khai · port 80' if vi else 'Public HTTP · port 80')
                    if web else ('Máy cô lập' if vi else 'Isolated server')]
        if web:
            settings.append(spec.get('image') or ('Tự cài phần mềm' if vi else 'Install software yourself'))
        elif spec.get('vpc_cidr'):
            settings.append(spec['vpc_cidr'])
    if spec.get('s3'):
        services.append('Amazon S3')
        settings = settings[:2] + ['Chặn truy cập công khai' if vi else 'Public access blocked',
                                  ('Giữ bản cũ' if vi else 'Keep previous versions') if spec['versioning']
                                  else ('Không giữ bản cũ' if vi else 'No previous versions')]
    if spec.get('default_page'):
        services.insert(0, 'Amazon CloudFront')
        settings.extend(['HTTPS', spec['default_page']])
    if draft.get('network'):
        settings.append(draft['reason'])
        if draft.get('listener'):
            settings.append(draft['listener'])
    region = spec['region']
    return dict(revision=version, llmops=bool(spec.get('llmops')), services=services or spec.get('resources'), settings=settings,
                region=f'{REGIONS.get(region, region)} ({region})', reason=draft['reason'],
                defaults=[a['value'] for a in draft.get('answers', []) if a.get('default')],
                cloudformation=draft['cloudformation'], notice=draft.get('notice'), grounds=draft.get('grounds'), editor=draft.get('editor'))


def revise(draft, text):
    """Replace, rather than concatenate, superseded explicit settings."""
    task = draft['text']
    answers = draft.get('answers', [])
    clean = normal(text)
    locations = regions_in(text)
    fields = set()
    if locations and (len(locations) == 1 or '?' not in text):
        for region, name in REGIONS.items():
            task = re.sub(r'\b(?:' + region + '|' + re.escape(name) + r')\b', '', task, flags=re.I)
        if len(locations) == 1:
            task += ' ' + locations[0]
        fields.update(('region', 'website_region'))
    if 'versioning' in clean:
        task = re.sub(r'(?i)(?:(?:disable|enable|bật|tắt|không bật) )?versioning', '', task)
        task += ' disable versioning' if re.search(r'\b(disable|tat|off|without|no|khong)\b', clean) else ' enable versioning'
        fields.add('versioning')
    if size := re.search(r'\bt3\.\w+', clean):
        task = re.sub(r'\bt3\.\w+', '', task) + ' ' + size[0]
        fields.add('website_size')
    if fields:
        return dict(text=task.strip(), answers=[a for a in answers if a['question_id'] not in fields])


def prepare(engine, draft, brief, messages, topic=None, result=None):
    intake = brief['intake']
    record = intake['steps']
    vi = brief['language'] == 'vi'
    result = result or engine.prepare_design(dict(**draft, reply_language=brief['language'], default_topic=topic))
    readiness = intake['readiness']
    readiness.pop('question', None)
    record.update(gap=None, missing=[])
    if 'error' in result:
        record['missing'] = ['design']
        readiness.update(status='CAPABILITY_GAP')
        return None, [dict(role='assistant', kind='error', error=result['error'])]
    if 'question' in result:
        reply = engine_reply(record, dict(role='assistant', kind='question', question=result['question']), messages, vi)
        question = reply['question']
        record['missing'] = pending_fields(question)
        readiness.update(status='NEEDS_INPUT', question=question, blocking_questions=[q['prompt'] for q in question.get('fields', [question])])
        return dict(text=draft['text'], answers=result['answers'], question=question), [reply]
    readiness.update(status='READY', blocking_questions=[])
    reason = record['choice']['reason']
    if not record['choice']['id']:
        reason = 'Theo cấu hình bạn đã chọn.' if vi else 'Based on the settings you chose.'
    warning = notice(record.get('survey', {}), vi)
    if result['spec'].get('default_page'):
        reason = ('Khách chỉ xem nên không cần server chạy suốt ngày.' if vi else
                  'A read-only site needs no always-on server.')
        warning = ('Mẫu này mới có bản Terraform, chưa có CloudFormation.' if vi else
                   'Terraform only. CloudFormation is unavailable for this template.')
        if result['spec']['region'] in RATES:
            cost = estimate(dict(region=result['spec']['region'], components=['static_site']), vi)
            warning = '\n'.join([reason, cost, warning])
    if 'delivery' in result['spec']:
        warning += (' Cỡ máy này là mức khởi đầu, chạy thật rồi mới biết có đủ không.' if vi else ' Test actual traffic before relying on this size.')
    return dict(text=draft['text'], answers=result['design']['answers'], reason=reason, notice=warning, **result), []


def pending_fields(question):
    return [field['id'] for field in question.get('fields', [question])]


def form_inputs(draft, text, form=None):
    fields = draft.get('question', {}).get('fields', [])
    parts = text.split(' · ')
    if not fields:
        return
    answers = list(draft['answers'])
    if form:
        for field, (ids, custom, default) in form.items():
            answer = dict(question_id=field, value=custom or ids[0])
            if default:
                answer['default'] = True
            answers = [a for a in answers if a['question_id'] != field] + [answer]
        return dict(text=draft['text'], answers=answers)
    positive = re.sub(r'\b(?:no|not|without|don.t|do not|khong)\b[^,;.]*', '', normal(text))
    if positive != normal(text) or len(parts) != len(fields):
        text = positive
        if '?' in text:
            return
        locations = regions_in(text)
        sizes = re.findall(r'\bt3\.(?:micro|small|medium)\b', normal(text))
        values = {}
        if len(locations) == 1:
            values.update(region=locations[0], website_region=locations[0])
        if len(sizes) == 1:
            values['website_size'] = sizes[0]
        if 'wordpress' in normal(text):
            values['website_application'] = 'WordPress'
        if re.search(r'\b(prepare server|install later|cai sau|chuan bi (?:may chu|server))\b', normal(text)):
            values['website_delivery'] = 'Prepare server'
        selected = [field for field in fields if field['id'] in values]
        if len(selected) < 2:
            return
        fields = selected
        parts = [values[field['id']] for field in fields]
    for field, part in zip(fields, parts):
        value = re.sub(r' \((MAGI chọn|MAGI default|chọn giúp tôi|default)\)$', '', part).strip()
        option = next((item for item in field['options'] if answer_key(value) in (answer_key(item['value']), answer_key(item['label']))), None)
        if not value or (not option and part != value):
            return
        answer = dict(question_id=field['id'], value=option['value'] if option else value)
        if part != value and (option.get('recommended') or option.get('fallback')):
            answer['default'] = True
        answers = [a for a in answers if a['question_id'] != field['id']]
        answers.append(answer)
    return dict(text=draft['text'], answers=answers)


def prepare_network(engine, text, draft, brief, messages):
    """Let the engine decide whether the request belongs to the network composer."""
    if engine.mode == 'disabled':
        return
    topic = None
    inputs = dict(text=text)
    if draft.get('question'):
        question = draft['question']
        inputs = dict(text=draft['text'], answers=list(draft['answers']))
        if default_command(text):
            topic = question['id']
        else:
            value = next((o['value'] for o in question['options'] if answer_key(text) == answer_key(o['label'])), text)
            inputs['answers'] = [a for a in inputs['answers'] if a['question_id'] != question['id']]
            inputs['answers'].append(dict(question_id=question['id'], value=value))
    elif not re.search(r'\b(?:ec2|nat|servers?|may chu|lambda|fargate|peering|sagemaker)\b', normal(text)):
        return
    result = engine.prepare_design(dict(**inputs, reply_language=brief['language'], default_topic=topic,
                                        network_only=True))
    if not result:
        return
    record = brief['intake']['steps']
    record.update(ambiguous=[], blocked=[], insists=False)
    record.pop('survey', None)
    record['choice'].update(label='VPC', reason='VPC', rejected=[])
    if 'unsupported' in result:
        record.update(missing=['design'], gap=None)
        readiness = brief['intake']['readiness']
        readiness.pop('question', None)
        readiness.update(status='CAPABILITY_GAP')
        reply = result['unsupported']
        # Keep the engine's narrower offer, and name unsupported integrations explicitly.
        gaps = [name for name in ('Redis', 'API Gateway', 'Lambda', 'Cognito', 'DynamoDB', 'peering', 'ECS', 'Fargate',
                                  'ECR', 'SageMaker', 'CloudWatch')
                if re.search(r'\b' + name + r'\b', text, re.I)]
        if 'CloudFront' in text and '/api/' in text:
            gaps.append('CloudFront /api/* → EC2')
        if gaps:
            vi = brief['language'] == 'vi'
            available = result['offer']
            if re.search(r'\bcloudfront\b', text, re.I):
                available += (' hoặc trang chỉ để xem với ' if vi else ' or a read-only site with ') + 'S3 + CloudFront'
            elif re.search(r'\bs3\b', text, re.I) and 'S3' not in available:
                available += ' hoặc kho S3 riêng tư' if vi else ' or a private S3 bucket'
            if re.search(r'\bsqs\b', text, re.I):
                available += ' hoặc EC2 cùng hàng đợi SQS' if vi else ' or EC2 with an SQS queue'
            place = ', '.join(REGIONS[code] for code in regions_in(text))
            where = (' ở ' if vi else ' in ') + place if place else ''
            reply = (f"Mình chưa ghép được {', '.join(gaps)} vào thiết kế này{where}. Mình có thể viết code cho {available}." if vi else
                     f"I can’t integrate {', '.join(gaps)} into this design{where}. I can write code for {available}.")
        return dict(offer=result['offer'], text=text), [dict(role='assistant', kind='text', text=reply)]
    result, replies = prepare(engine, inputs, brief, messages, topic, result)
    if result:
        result['network'] = True
    if not result or 'design' not in result:
        return result, replies
    vi = brief['language'] == 'vi'
    brief.update(unsupported=[], mode='supported_generation')
    rows = result['design']['requirements']['blueprint']['resources']
    subnets = [r['properties'] for r in rows if r['type'] == 'ec2.subnet']
    servers = sum(r['type'] == 'ec2.instance' for r in rows)
    zones = len(subnets) // 2
    kinds = {r['type']: r['properties'] for r in rows}
    nat = sum(r['type'] == 'ec2.nat_gateway' for r in rows)
    services = ['VPC ' + rows[0]['properties']['cidr_block']]
    if nat:
        services.append(f'{nat} × NAT gateway')
    if servers:
        vm = kinds['ec2.instance']
        if scaling := vm.get('scaling'):
            servers = scaling['min_size']
            services.append(f"Auto Scaling ({servers}–{scaling['max_size']})")
        size = vm.get('instance_type', 't3.micro')
        if disk := vm.get('root_block_device'):
            size += f", {disk['volume_size']} GiB"
        services.append(f'{servers} × EC2 ({size})')
    lb = kinds.get('elbv2.load_balancer')
    if lb:
        target = kinds['elbv2.target_group']
        access = ('nội bộ' if vi else 'internal') if lb['internal'] else ('công khai' if vi else 'public')
        services.append(f"Application Load Balancer ({access})")
        result['listener'] = f"HTTP 80 → {target['port']} · {target['health_check'][0]['path']}"
    db = 'rds.instance' in kinds
    if db:
        services.append('RDS PostgreSQL · Secrets Manager · ' + ('backup 7 ngày' if vi else '7 days of backups'))
    result['spec']['resources'] = services
    result['reason'] = ' · '.join(s.get('availability_zone', f'Zone {i+1}') + ' — ' + s['cidr_block'] +
                                  ', ' + subnets[i+zones]['cidr_block'] for i, s in enumerate(subnets[:zones]))
    lines = []
    paid = ', '.join(name for name, present in [('NAT', nat), ('ALB', lb), ('EC2', servers), ('RDS', db)] if present)
    if paid:
        lines.append(paid + (' tính phí theo giờ, cả ngày.' if vi else ' incur hourly charges around the clock.'))
    if nat == 1 and zones > 1:
        lines.append('NAT chung hỏng thì mọi máy mất đường ra Internet.' if vi else
                     'If the shared NAT fails, all private subnets lose internet access.')
    if lb and not lb['internal']:
        lines.append('Trang dùng HTTP, chưa có HTTPS.' if vi else 'Public HTTP has no HTTPS yet.')
    if servers == 1:
        lines.append('Chỉ có một máy, chưa có máy dự phòng.' if vi else 'A single server has no failover.')
    if parts := result['spec'].get('leftovers'):
        lines.append(('Mình chưa hiểu phần này: ' if vi else 'I didn’t understand this part: ') +
                     ' · '.join(f'«{p}»' for p in parts))
    if servers:
        route = (('Máy riêng gọi ra qua port 443.' if vi else 'Private servers allow outbound TCP 443.')
                 if nat else ('Máy riêng không có đường ra Internet.' if vi else 'Private servers have no internet route.'))
        result['reason'] += ' · ' + route
    result['notice'] = '\n'.join(lines)
    return result, replies
