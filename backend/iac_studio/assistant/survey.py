"""Everyday answers enrich the same sourced record as free-form messages."""
import re

from . import packs
from .workloads import static_hosting
from .brief import regions_in
from .planning import extract
from .text import answer_key, normal

START = {
    'site': ('Trang giới thiệu (quán, công ty, cá nhân)', 'An information site for a cafe, business or myself'),
    'app': ('App hoặc cửa hàng online', 'An app or online store'),
    'files': ('Chỗ cất file', 'A place to store files'),
    'server': ('Server để tự cài phần mềm', 'A server for installing my own software'),
    'idea': ('Mới có ý tưởng thôi', 'Just an idea so far'),
}
REGIONS = {
    'ap-southeast-1': 'da nang|ha noi|sai gon|saigon|ho chi minh|viet nam|vietnam|dong nam a|southeast asia',
    'ap-northeast-1': 'nhat(?: ban)?|japan',
    'us-east-1': 'my|hoa ky|usa|united states|america',
    'eu-central-1': 'chau au|europe',
}
RECOVERY = {
    'optional': 'khong sao|lam lai duoc|no problem|recreate|can replace|disable versioning|tat versioning|no versioning|without versioning|versioning off|khong bat versioning',
    'prefer': 'hoi phien|inconvenient|a hassle|recovery|recover|restore|khoi phuc|lay lai|versioning',
    'required': 'khong (?:duoc phep|duoc|the) mat|can.t lose|cannot lose|must not lose|mustn.t lose',
}
TRAFFIC = {
    't3.micro': 'vai nguoi|a few people|a handful',
    't3.small': 'vai chuc|a few dozen|dozens',
    't3.medium': 'vai tram|hundreds|a few hundred',
    'unknown': 'chua doan duoc|not sure yet|hard to say',
}


def find(options, text):
    return next((key for key, pattern in options.items() if re.search(r'\b(?:' + pattern + r')\b', text)), None)


def start(text):
    answer = answer_key(text.split(" · ")[0])
    return next((k for k, labels in START.items() if answer in map(answer_key, labels)), None)


def details(text):
    clean = normal(text)
    data = {}
    place = clean if 'Mỹ' in text or clean == 'my' or ' o my' in clean else re.sub(r'\bmy\b', '', clean)
    if region := extract(text).get('region') or find(REGIONS, place) or next(iter(regions_in(text)), None):
        data['region'] = region
    if clean in ('noi khac', 'somewhere else'):
        data['region'] = 'other'
    if recovery := find(RECOVERY, clean):
        data['recovery'] = recovery
    if traffic := find(TRAFFIC, clean):
        data['traffic'] = traffic
    if size := re.search(r'\bt3\.\w+', clean):
        data['traffic'] = size[0]
    if re.search(r'\b(chi minh|chi toi|mot minh|just me|only me|myself|private|rieng tu)\b', clean):
        data['access'] = 'private'
    elif re.search(r'\b(link|dong nghiep|colleagues|coworkers|team|shared|public|cong khai)\b', clean):
        data['access'] = 'shared'
    return data


def collect(state, record, previous):
    text = state['text']
    clean = normal(text)
    first = opening(state)
    form = state['context'].get('form', {})
    old = previous.get('survey')
    if state['context'].get('run') or state['context'].get('attachments'):
        return
    if not first and not old:
        return
    if clean in ('bo qua, de minh go', "skip, i'll type"):
        return
    answers = {} if record['turn']['kind'] == 'asks_question' else details(text.partition(' · ')[2] if first and ' · ' in text else text)
    if form:
        answers = {}
        for field, (ids, custom, default) in form.items():
            if custom:
                answers.update(details(custom))
            elif field not in ('start', 'visitors'):
                answers[field] = 'shared' if ids[0] == 'link' else ids[0]
    data = dict(old or {})
    history = list(data.get('history', []))
    if first:
        pack, _, noun = packs.identify(text)
        data = dict(goal=first, pack=pack, noun=noun if not form else '', legacy=bool(start(text) and not form))
        history = []
    elif record['turn']['kind'] in ('asks_question', 'confirms', 'small_talk'):
        record.update(survey=data, missing=data.get('missing', []))
        return
    elif not data.get('next') and not answers and record['choice']['id'] == previous['choice']['id']:
        return
    question = 'start' if first else data.pop('next', None)
    if question and question not in history and (question in answers or question in ('start', 'idea', 'visitors')):
        history.append(question)
    defaults = dict(data.get('chosen', {}))
    for field in answers:
        defaults.pop(field, None)
    for field, (ids, _, default) in form.items():
        if default:
            defaults[field] = ids[0]
    for part in ([] if form else text.split(' · ')):
        if re.search(r'\((?:MAGI chọn|MAGI default|chọn giúp tôi|default)\)$', part):
            for field in details(part):
                defaults[field] = part.rsplit(' (', 1)[0]
    data.update(answers, history=history, chosen=defaults, defaults=list(defaults.values()))
    if 'access' in answers:
        data['link'] = 'link' in form['access'][0] if form.get('access') else 'link' in clean
    record['survey'] = data
    record['understood'] = True
    if first == 'idea' and ' · ' not in text:
        record['missing'] = ['idea']
        data.update(next='idea', missing=['idea'])
        return
    choice = record['choice']['id']
    if choice == 'private_s3':
        fields = ['access', 'recovery', 'region']
    elif choice == 'web_server':
        fields = ['recovery', 'region', 'traffic']
    elif choice == 'dynamic':
        fields = ['recovery', 'region']
    elif choice == 'static':
        fields = ['region']
    elif record['site'] and not choice:
        fields = ['visitors', 'region']
    else:
        record.pop('survey')
        return
    # Only the file template can act on a recovery choice. Keep old forms resumable.
    if not data.get('legacy', True) and choice in ('dynamic', 'web_server'):
        fields.remove('recovery')
    if not form:
        locations = set(regions_in(text)) | {key for key, pattern in REGIONS.items() if find({key: pattern}, clean) and (key != 'us-east-1' or answers.get('region') == key and 'my' in clean)}
        for field, options in [('traffic', TRAFFIC), ('recovery', RECOVERY)]:
            values = {find(options, normal(part)) for part in text.split(' · ')} - {None}
            if len(values) > 1:
                data.pop(field, None)
        if len(locations) > 1:
            data.pop('region', None)
        if re.search(r'\b(private|rieng tu|only me|just me|chi minh toi)\b', clean) and re.search(r'\b(public|shared|cong khai|link|dong nghiep|colleagues)\b', clean):
            data.pop('access', None)
    missing = [field for field in fields if field not in data]
    ranked = packs.questions(missing, state['messages'], data.get('pack', 'neutral'),
                             vi=state['brief']['language'] == 'vi', noun=data.get('noun'), files=data['goal'] == 'files')
    data['questions'] = ranked
    data['scores'] = {row['field']: row['parts'] for row in ranked}
    missing = [row['field'] for row in ranked]
    data.update(missing=missing, next=next(iter(missing), None), fields=fields)
    record['missing'] = missing
    if missing:
        record['gap'] = missing[0]
        for field in missing:
            record['need']['constraints'].pop(field, None)
    record['need']['constraints'].update({k: data[k] for k in fields if k in data})


def notice(data, vi):
    if data.get('access') == 'shared':
        return ('Mình chưa làm được phần chia sẻ công khai, nên mình cứ để file ở chế độ riêng tư nhé.' if vi else
                'Sharing and public links aren’t supported yet. Your files will stay private.')
    if data.get('recovery') in ('prefer', 'required') and data['goal'] != 'files':
        return ('Mình nhớ là bạn cần khôi phục được dữ liệu. Server chưa được tự động backup, nên phần này bạn cần làm thêm.' if vi else
                'I’ve noted the need for recovery. Server data is not backed up automatically.')
    return ''


def request(record):
    data = record['survey']
    region = data.get('region', '')
    if region == 'other':
        region = ''
    if record['choice']['id'] == 'static':
        version = 'enable' if data.get('recovery') in ('prefer', 'required') else 'disable'
        return f'Create a static website. {version} versioning. {region}'
    if record['choice']['id'] == 'private_s3':
        version = 'enable' if data.get('recovery') in ('prefer', 'required') else 'disable'
        return f'Create a private S3 bucket. {version} versioning. {region}'
    size = data.get('traffic', 'unknown')
    if size == 'unknown':
        size = 't3.micro'
    if data.get('goal') == 'server' and data.get('reach') != 'public':
        return f'Create a private VPC 10.42.0.0/16 with an isolated EC2 {size} in {region}'
    return f'Create a website server. Application: self-installed software. {region} {size}'


def opening(state):
    text = state['text']
    form = state['context'].get('form', {})
    if form:
        return form['start'][0][0] if 'start' in form else None
    if start(text):
        return start(text)
    clean = normal(text)
    if static_hosting(text) or re.search(r'\b(?:s3|ec2|vpc|wordpress|docker|tren (?:may chu|server)|giup minh mot (?:may chu|server) rieng|server for|kho tep)\b', clean):
        return None
    if not state['previous_brief'].get('intake') and not state['context'].get('run') and '?' not in text:
        return packs.identify(text)[1]
