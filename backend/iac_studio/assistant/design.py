"""Keep checked inputs with the conversation until the user confirms them."""
import re

from .brief import REGIONS, regions_in
from .choices import default_command
from .survey import notice
from .steps import engine_reply
from .text import normal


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
        settings = [spec['instance_type'], ('HTTP công khai · cổng 80' if vi else 'Public HTTP · port 80')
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
    region = spec['region']
    return dict(revision=version, services=services or spec.get('resources'), settings=settings,
                region=f'{REGIONS.get(region, region)} ({region})', reason=draft['reason'],
                defaults=[a['value'] for a in draft.get('answers', []) if a.get('default')],
                cloudformation=draft['cloudformation'], notice=draft.get('notice'))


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


def prepare(engine, draft, brief, messages, topic=None):
    intake = brief['intake']
    record = intake['steps']
    vi = brief['language'] == 'vi'
    result = engine.prepare_design(dict(**draft, reply_language=brief['language'], default_topic=topic))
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
        reason = ('Khách chỉ xem nên không cần máy chủ chạy suốt ngày.' if vi else
                  'A read-only site needs no always-on server.')
        warning = ('Mẫu này mới có bản Terraform, chưa có CloudFormation.' if vi else
                   'Terraform only. CloudFormation is unavailable for this template.')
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
        if re.search(r'\b(prepare server|install later|cai sau|chuan bi server)\b', normal(text)):
            values['website_delivery'] = 'Prepare server'
        selected = [field for field in fields if field['id'] in values]
        if len(selected) < 2:
            return
        fields = selected
        parts = [values[field['id']] for field in fields]
    for field, part in zip(fields, parts):
        value = re.sub(r' \(MAGI (chọn|default)\)$', '', part).strip()
        option = next((item for item in field['options'] if value in (item['value'], item['label'])), None)
        if not value or (not option and part != value):
            return
        answer = dict(question_id=field['id'], value=option['value'] if option else value)
        if part != value and option.get('recommended'):
            answer['default'] = True
        answers = [a for a in answers if a['question_id'] != field['id']]
        answers.append(answer)
    return dict(text=draft['text'], answers=answers)
