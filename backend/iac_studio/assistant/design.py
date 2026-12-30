"""Keep checked inputs with the conversation until the user confirms them."""
import re

from .brief import REGIONS, regions_in
from .choices import default_command
from .survey import notice
from .steps import engine_reply
from .text import normal


def confirms(text):
    return normal(text).strip(' .!') in ('tao code', 'create the code')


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
    region = spec['region']
    return dict(revision=version, services=services or spec.get('resources'), settings=settings,
                region=f'{REGIONS.get(region, region)} ({region})', reason=draft['reason'],
                cloudformation=draft['cloudformation'], notice=draft.get('notice'))


def revise(draft, text):
    """Replace, rather than concatenate, superseded explicit settings."""
    task = draft['text']
    answers = draft.get('answers', [])
    clean = normal(text)
    locations = regions_in(text)
    fields = set()
    if len(locations) == 1:
        for region, name in REGIONS.items():
            task = re.sub(r'\b(?:' + region + '|' + re.escape(name) + r')\b', '', task, flags=re.I)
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
    record['gap'] = None
    if 'error' in result:
        readiness.update(status='CAPABILITY_GAP')
        return None, [dict(role='assistant', kind='error', error=result['error'])]
    if 'question' in result:
        reply = engine_reply(record, dict(role='assistant', kind='question', question=result['question']), messages, vi)
        question = reply['question']
        readiness.update(status='NEEDS_INPUT', question=question, blocking_questions=[question['prompt']])
        return dict(text=draft['text'], answers=result['answers'], question=question), [reply]
    readiness.update(status='READY', blocking_questions=[])
    reason = record['choice']['reason']
    if not record['choice']['id']:
        reason = 'Theo cấu hình bạn đã chọn.' if vi else 'Based on the settings you chose.'
    warning = notice(record.get('survey', {}), vi)
    if 'delivery' in result['spec']:
        warning += (' Cần đo tải thực tế để chọn cỡ máy.' if vi else ' Test actual traffic before relying on this size.')
    return dict(text=draft['text'], answers=result['design']['answers'], reason=reason, notice=warning, **result), []
