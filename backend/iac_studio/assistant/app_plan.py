"""Conversation adapter for the application planner. Only confirmed choices reach generation."""
from concurrent.futures import ThreadPoolExecutor
import copy
import re

from . import design, kinds, request_plan
from .brief import NEW_SCOPE, REGIONS, capabilities
from .choices import default_command
from .planning import RATES, DOMAINS, DEFAULT, SG, US, extract, options, estimate
from .text import answer_key, normal
from ..contracts import RequestError

QUESTIONS = {
    'kind': ('Mọi người sẽ làm gì khi vào đây?', 'What will people do when they visit?',
             'Kể mình nghe một câu hoặc chọn một ví dụ.', 'Tell me in a sentence or pick an example.',
             {'shop': ('Bán hàng', 'Sell products'), 'booking': ('Đặt lịch', 'Book appointments'),
              'page': ('Trang giới thiệu', 'Show my business'), 'staff': ('Công cụ nội bộ', 'Work with my team')}),
    'login': ('Mọi người có cần đăng nhập không?', 'Will people need to sign in?',
              'Để mình tính cả chỗ cho tài khoản.', 'This helps me plan for accounts.',
              {'yes': ('Có, mỗi người có tài khoản riêng', 'Yes, each person signs in'),
               'no': ('Không, vào là dùng được', 'No, anyone can use it right away')}),
    'needs': ('Mọi người có thể làm gì?', 'What can people do?',
              'Chọn những việc phù hợp.', 'Choose all that apply.',
              {'pages': ('Chỉ xem trang', 'Only view pages'), 'accounts': ('Đăng nhập', 'Sign in'),
               'data': ('Ghi lại thông tin', 'Save information'), 'uploads': ('Gửi ảnh hoặc tệp', 'Upload photos or files'),
               'jobs': ('Gửi email hoặc chạy tác vụ nền', 'Send mail or run jobs in the background')}),
    'visitors': ('Mỗi ngày có khoảng bao nhiêu người dùng?', 'How many people use it each day?',
                 'Mình ước tính mức khởi đầu, sau này tăng được.', 'This is a starting estimate. You can scale up later.',
                 {'few': ('Dùng thử hoặc vài người', 'Trying it out or a few people'), 'small': ('Dưới khoảng 100', 'Under about 100'),
                  'medium': ('Vài trăm đến vài nghìn', 'Hundreds to a few thousand'), 'large': ('Nhiều hơn hoặc tăng đột biến', 'More or sudden peaks')}),
    'uptime': ('Khi server bị lỗi, bạn chọn cách nào?', 'If a server fails, which do you prefer?',
               'Chạy thêm một bản dự phòng sẽ tốn tiền cả ngày.', 'A second copy costs extra around the clock.',
               {'ok': ('Không sao, sửa sau được', 'Fine, fix it later'), 'must': ('Phải chạy liên tục vì khách đang chờ', 'Keep running, customers are waiting')}),
    'region': ('Người dùng chủ yếu ở đâu?', 'Where are most users?',
               'Đặt gần người dùng để họ đỡ phải chờ.', 'Hosting nearby can reduce delays.',
               dict(zip(DOMAINS['region'], [('Việt Nam, Đông Nam Á','Vietnam or Southeast Asia'), ('Nhật Bản','Japan'),
                                            ('Châu Âu','Europe'), ('Mỹ','United States')]))),
    'code': ('Code hiện ở đâu?', 'Where is your code today?',
             'Mình sẽ chọn cách chạy phù hợp với những gì bạn có.', 'This helps me choose how to run what you have.',
             {'none': ('Chưa viết', 'Not written yet'), 'source': ('Code trên máy của bạn', 'Source code on your computer'),
              'image': ('Đã đóng gói để chạy', 'Already packaged to run')}),
}


def describes(text):
    """A first message about someone's own work, in any words. Questions, small talk and technical requests are not."""
    t = normal(text)
    return len(t.split()) >= 4 and '?' not in text and not re.match(
        r'(?:what|which|how|why|when|who|is|are|can|does|do|tell|explain|thanks?|hi|hello|hey|chao|cam on|tai sao|vi sao|'
        r'lam sao|giai thich|review|check|xem giup|kiem tra|so sanh|compare)\b', t) and not re.search(
        r'\b(?:joke|poem|weather|bai tho|chuyen cuoi|thoi tiet|la gi|lam duoc gi|bao nhieu tien|the nao|khong vay|'
        r'cat (?:file|tep)|kho (?:file|tep|luu)|files? (?:storage|store)|store (?:my )?files|bucket|terraform|cloudformation|api|node ?\.?js|database)\b', t)


BUILD = (r'^(?:(?:minh|toi|em|tui|i|we) )?(?:(?:dang )?(?:muon|can|dinh|want to|need to|would like to) )?(?:(?:lam|xay(?: dung)?|tao|dung|build|make|create|host|deploy|trien khai|'
         r'(?:ha tang|infrastructure)(?: de)?(?: trien khai| cho| for| chay)+) )+(?:(?:mot|1|cai|a|an|the|my) )*')


def wants_to_build(text):
    """Someone names a thing to build that no known kind covers, such as "muốn làm karaoke"."""
    t = normal(text)
    thing = re.sub(BUILD, '', t)
    return thing != t and '?' not in text and not re.fullmatch(
        r'(?:ha tang|infrastructure|aws|cloud|code|it|that|this|something|gi do|cai (?:do|nay|gi do)|(?:the|sao|gi|cho|no|lai|nhanh|manh|khoe|lon|nho|re|gon|them|it|bot)(?: .*)?)?', thing) and not re.search(
        r'\b(?:joke|poem|tho|bai tho|chuyen cuoi|bucket|terraform|cloudformation|api|database|mang rieng|network|vpc|iam|role|dns|domain|web(?:site)?|site|page|trang|blog)\b', thing)


def kept_in_vietnam(text):
    """Their data must stay in Vietnam, where AWS has no Region."""
    t = normal(text)
    data, place = r'\b(?:du lieu|data)\b', r'\bviet ?nam\b'
    must = r'\b(?:phai|bat buoc|chi (?:duoc )?(?:luu|dat|nam)|khong (?:duoc )?(?:ra|dua ra|luu ngoai)|must|has to|have to|only|cannot leave|stays?)\b'
    return any(re.search(data, s) and re.search(place, s) and re.search(must, s) for s in re.split(r'[.;\n]', t))


def technical(text):
    """Technical requests and explicit capability gaps have their own handlers."""
    t = normal(text)
    if 'staff' in kinds.matches(text):
        t = re.sub(r'\bnoi bo\b', '', t)
    return bool(set(capabilities(text)) - {'HTTPS'} or '·' in t or re.search(
        r'\b(?:npm run|ec2|vpc|s3|postgresql|node\.js|private|staff.only|noi bo|chi (?:cho )?nhan vien|'
        r'luu tep|server|may chu|wordpress|cloudfront|terraform|t3\.|api gateway)\b', t))


def starts(text, form, previous=None, first=False, opening=True, unknown=False):
    if form:
        return (form.get('start', ([],))[0] == ['app'] or
                bool(set(form.get('visitors', ([],))[0]) - {'read_only'}))
    t = normal(text)
    if re.search(r'\b(?:compare|so sanh|file storage|store (?:my )?files|kho file|opening hours only)\b', t):
        return False
    if re.match(r'(?:what|how much|explain|giai thich)\b', t) or re.search(r'\bla gi\b', t):
        return False
    if t in ('app hoac cua hang online', 'an app or online store'):
        return True
    if technical(text):
        return False
    if re.search(r'\bauto[ -]?scaling\b(?! \d)', t) and not re.search(r'\b(?:without|no|khong(?: can| dung)?) auto', t):
        return True
    if (opening and kinds.matches(text)) or (first and describes(text)) or (unknown and wants_to_build(text)):
        return True
    known = extract(text)
    if 'visitors' in known and 'needs' in known:
        return True
    if (previous or {}).get('id') == 'website_need' and set(known.get('needs', [])) - {'pages'}:
        return True
    if known.get('needs') == ['pages'] and not known.get('region') and not re.search(r'\b(?:app|ung dung|chi doc)\b',t):
        return False
    return bool(re.search(r'\b(?:app|ung dung|web(?:site)?|trang|shop|cua hang|tiem|site)\b', t)
                and (known.keys() & {'needs','visitors','uptime','code'} or
                     re.search(r'\b(?:app|ung dung)\b', t) and '?' not in t
                     and 'hoac cua hang' not in t and 'or online store' not in t))


def continues(draft, text, form):
    """Let the regular conversation handle changes of scope and advice."""
    if form:
        return 'app' in draft or 'planner' in draft
    return 'app' in draft and not re.search(
        r'^(?:remove|drop|forget|bo|how much|how expensive|chi phi|gia bao nhieu)\b|\b(?:server|may chu)\b',
        normal(text))


def field(key, values, vi, confirmed=False, allow_unknown=True):
    i = int(not vi)
    row = QUESTIONS[key]
    items = [dict(value=v, label=pair[i]) for v,pair in row[4].items()]
    if allow_unknown:
        items.append(dict(value='unknown', label='Chưa biết, chọn giúp mình' if vi else 'Not sure, choose for me'))
    return dict(id=key, prompt=row[i], reason=row[i+2], options=items, selected=values, confirmed=confirmed)


def describe(d):
    c = d['components']
    if not d['count']:
        return 'S3 + CloudFront · HTTPS'
    compute = 'Fargate' if 'container' in c else 'EC2'
    names = ['VPC', f"{d['count']} × {compute} {d['size']}"]
    for k, label in [('load_balancer','Application Load Balancer'), ('database','RDS PostgreSQL Multi-AZ + Secrets Manager' if 'database_multi_az' in c else 'RDS PostgreSQL + Secrets Manager'),
                     ('bucket_uploads','S3'), ('queue','SQS'), ('autoscaling','Auto Scaling')]:
        if k in c:
            names.append(label)
    return ' + '.join(names)


# Why a design suits the person, each line backed by one AWS page. A line only shows once the page was read and still says so.
GROUNDS = {
    'two zones': ('Hai server nằm ở hai Availability Zone. Một nơi gặp sự cố thì nơi kia vẫn phục vụ khách.',
                  'Your two servers sit in separate Availability Zones, so one keeps serving visitors if the other location fails.'),
    'rds standby': ('Database chính hỏng thì Amazon RDS tự chuyển sang bản dự phòng, thường mất 1–2 phút.',
                    'If the main database fails, Amazon RDS switches to the standby by itself, usually within 1–2 minutes.'),
    'load balancer': ('Load balancer chỉ đưa khách tới server đang chạy tốt.', 'The load balancer sends visitors only to servers that are working.'),
    'rds': ('Amazon RDS lo phần cài đặt và vận hành database cho bạn.', 'Amazon RDS handles database setup and operations for you.'),
}


def grounds(engine, d, vi):
    look_up = getattr(engine, 'aws_page', None)
    parts = d['components']
    keys = ['two zones', 'load balancer'] if d['count'] > 1 else []
    if 'database' in parts:
        keys.append('rds standby' if 'database_multi_az' in parts else 'rds')
    if look_up is None or not keys:
        return []

    def read(key):
        try:
            return look_up(key)
        except RequestError:
            return None  # An explanation must never hold up the design.
    with ThreadPoolExecutor(max_workers=len(keys)) as pool:
        pages = list(pool.map(read, keys))
    return [dict(text=GROUNDS[k][int(not vi)], title=page['title'], url=page['url']) for k, page in zip(keys, pages) if page]


def supported(d):
    if not d['count']:
        return d
    parts = set(d['components']) - {'container', 'https'}
    size = {'small': 't3.micro', 'medium': 't3.small'}.get(d['size'], d['size'])
    return {**d, 'size': size, 'components': sorted(parts | {'server', 'load_balancer'})}


NO_HTTPS = ('Chưa có HTTPS, chỉ dùng để thử.', 'No HTTPS yet, for testing only.')


def evidence(facts, app, vi):
    """Each thing the person needs next to the part that answers it. `app` is what will really be built."""
    i = int(not vi)
    said = facts.get('explicit') or {}
    needs, parts = set(facts.get('needs') or ()), app['parts']
    source = lambda key: 'you' if said.get(key) not in (None, 'unknown', ['unknown']) else 'guess'
    asked = lambda key: 'you' if key in (said.get('needs') or ()) else 'guess'
    rows = []

    def add(need, picks, origin):
        rows.append(dict(need=need, picks=picks, source=origin))

    count = str(app['min']) if app['min'] == app['max'] else f"{app['min']}–{app['max']}"
    if needs == {'pages'}:
        add(('Khách chỉ xem trang', 'People only view pages')[i], ['CloudFront', 'S3'], asked('pages'))
    else:
        visitors = {'few': ('Vài người dùng thử', 'A few people trying it'), 'small': ('Khoảng 100 người mỗi ngày', 'About 100 people a day'),
                    'medium': ('Vài trăm đến vài nghìn người mỗi ngày', 'Hundreds to a few thousand people a day'),
                    'large': ('Rất đông hoặc tăng đột biến', 'Large crowds or sudden peaks')}
        add(facts.get('crowd') or visitors.get(facts.get('visitors'), visitors['small'])[i], [f"{count} × EC2 {app['size']}"], source('visitors'))
        if facts.get('uptime') == 'must' and app['min'] > 1:
            add(('Server lỗi thì vẫn phải chạy', 'Keep running if a server fails')[i],
                [('2 Availability Zone', '2 Availability Zones')[i], 'Application Load Balancer', *(['RDS Multi-AZ'] if 'database_multi_az' in parts else [])],
                source('uptime'))
        elif facts.get('uptime') == 'ok' and app['min'] == app['max'] == 1:
            add(('Server lỗi thì chờ được, ưu tiên rẻ', 'Can wait if the server fails, lower cost first')[i],
                [('Auto Scaling tạo lại server', 'Auto Scaling replaces the server')[i], 'Application Load Balancer'], source('uptime'))
        if 'database' in parts:
            add((('Đăng nhập và lưu dữ liệu', 'Sign in and save data') if 'accounts' in needs else ('Lưu dữ liệu', 'Save data'))[i],
                ['RDS PostgreSQL' + (' Multi-AZ' if 'database_multi_az' in parts and not any('RDS Multi-AZ' in row['picks'] for row in rows) else ''),
                 'Secrets Manager'], 'you' if 'you' in (asked('accounts'), asked('data')) else 'guess')
        if 'bucket_uploads' in parts:
            add(('Gửi ảnh hoặc file', 'Upload photos or files')[i], [('S3 riêng tư', 'Private S3')[i]], asked('uploads'))
        if 'queue' in parts:
            add(('Gửi email hoặc chạy việc nền', 'Send email or run background jobs')[i], ['SQS'], asked('jobs'))
    if facts.get('region') == app['region'] and app['region'] in QUESTIONS['region'][4]:
        place = QUESTIONS['region'][4][app['region']][i]
        add(f'Người dùng ở {place}' if vi else f'Users in {place}', [f"Region {REGIONS.get(app['region'], app['region'])}"], source('region'))
    return rows


def short_cost(text, vi):
    return re.split(r', (?:chưa gồm|excluding) ', text)[0]


def adjust(engine, app, before, draft, brief, messages, text):
    """Prepare the same design again with one change."""
    vi = brief['language'] == 'vi'
    kept = lambda text: ((draft or None), [dict(role='assistant', kind='text', text=text)])
    if app['max'] > design.MOST_SERVERS:
        return kept(f'Mình tạo được từ 1 đến {design.MOST_SERVERS} server. Thiết kế cũ vẫn giữ nguyên.' if vi else
                    f'I can build 1 to {design.MOST_SERVERS} servers. The design is unchanged.')
    intake = copy.deepcopy(brief['intake'])
    prepared = design.prepare_network(engine, design.app_task(app), {}, brief, messages)
    if not prepared or not (prepared[0] or {}).get('design'):
        brief['intake'] = intake
        return kept('Mình chưa đổi được như vậy, thiết kế cũ vẫn giữ nguyên.' if vi else
                    'I could not make that change. The design is unchanged.')
    result = prepared[0]
    components = set(app['parts']) | {'load_balancer'} | ({'autoscaling'} if app['max'] > app['min'] else set())
    shown = dict(count=app['min'], max=app['max'], size=app['size'], region=app['region'], components=components)
    cost = estimate(shown, vi) if app['region'] in RATES else ''
    brief['intake']['steps']['estimate'] = cost
    facts = dict(brief['intake']['steps'].get('app') or intake.get('steps', {}).get('app') or {})
    # What the person just typed comes first. Older reasons stay only while they still match the design.
    picks = design.changes(app, before, vi)
    if resized := (app['min'], app['max'], app['size']) != (before['min'], before['max'], before['size']):
        count = str(app['min']) if app['min'] == app['max'] else f"{app['min']}–{app['max']}"
        picks = [f"{count} × EC2 {app['size']}"] + [pick for pick in picks if 'server' not in pick and pick != app['size']]
    rows = [dict(need=text.strip(), picks=picks, source='you')]
    if facts:
        rows += [row for row in evidence(facts, app, vi) if not (resized and 'EC2' in row['picks'][0])]
    result.update(why=rows, cost=short_cost(cost, vi), alerts=[NO_HTTPS[int(not vi)]])
    result['spec']['resources'] = [describe(shown), 'HTTP']
    result['notice'] = '\n'.join(line for line in (cost and cost.rstrip('.') + '.', result.get('notice', '')) if line)
    return result, [dict(role='assistant', kind='text', text=design.adjusted_reply(app, before, vi))]


def prepare(engine, text, form, draft, brief, messages, plan):
    vi = brief['language']=='vi'
    intake = brief['intake']
    record = intake['steps']
    record.update(ambiguous=[], blocked=[], missing=[], gap=None)
    record.pop('survey', None)
    original = draft.get('text', text)
    facts = dict(draft.get('app', {}))
    keys = draft.get('kinds', kinds.matches(original))
    if form and 'kind' in form:
        keys = form['kind'][0]
    elif draft and not form and (kinds.matches(text) or draft.get('question', {}).get('id') == 'app'):
        original += ' ' + text
        keys = kinds.matches(original) or keys
    login = draft.get('login')
    if not draft and len(messages) > 1 and not NEW_SCOPE.search(normal(text)):
        for message in messages[:-1]:
            if message['role'] == 'user':
                if NEW_SCOPE.search(normal(message['text'])):
                    facts.clear()
                facts.update(extract(message['text']))
    selected = None
    priorities = draft.get('priorities', [])
    if form and ('start' in form or 'visitors' in form and 'app' not in draft):
        needs = {'registration':'accounts','orders':'data','contact_form':'data','uploads':'uploads','read_only':'pages'}
        if 'visitors' in form:
            facts['needs'] = list(dict.fromkeys(needs[v] for v in form['visitors'][0] if v != 'read_only'))
        if 'region' in form and form['region'][0]:
            facts['region'] = form['region'][0][0]
    elif form:
        for key,(ids,_,_) in form.items():
            if key == 'kind':
                continue
            if key == 'login':
                login = ids[0]
            elif key=='priorities':
                priorities = ids
            elif key=='plan':
                selected = ids[0]
            else:
                facts[key] = ids if key=='needs' else ids[0]
    else:
        found = extract(text)
        for q in draft.get('question', {}).get('fields', []):
            for option in q['options']:
                if q['id'] in DOMAINS and answer_key(text) == answer_key(option['label']):
                    found[q['id']] = [option['value']] if q['id']=='needs' else option['value']
        if draft and 'needs' in found and not {'pages', 'unknown'} & set(found['needs']):
            found['needs'] = sorted(set(facts.get('needs', [])) - {'pages','unknown'} | set(found['needs']))
        facts.update(found)
        if default_command(text):
            for q in draft.get('question',{}).get('fields',[]):
                if q['id'] in DOMAINS:
                    facts.setdefault(q['id'], ['unknown'] if q['id']=='needs' else 'unknown')
                    if default_command(text)!='rest':
                        break
        if draft.get('question', {}).get('id') == 'plan':
            for index, item in enumerate(draft['question']['fields'][0]['options']):
                if answer_key(text) in (answer_key(item['label']), str(index + 1), ('first', 'second')[index]):
                    selected = item['value']
    t = normal(original)
    if not form and 'visitors' not in draft.get('app', {}) and re.search(r'\b(?:peaks?|spikes?|sudden|dot bien)\b', t) and not re.search(
            r'\d|\b(?:auto[ -]?scaling|tram|nghin|ngan|hundreds?|thousands?|millions?)\b', t):
        facts.pop('visitors', None)
    defaults = {**DEFAULT, 'region': SG if vi else US, 'code': 'source'}
    implied = {v for key in keys for v in kinds.KINDS[key].needs.split()}
    explicit = set(facts.get('needs', []))
    needs = implied | (explicit - {'unknown'})
    edited = bool(draft.get('edited') or form and 'needs' in form)
    if edited:
        needs = explicit - {'unknown'}
    elif plan['reason'] == 'view':
        needs, login = {'pages'}, 'no'
    elif plan['reason'] == 'write':
        needs.discard('pages')
        needs.add('data')
    elif 'pages' in explicit or re.search(r'\b(?:read.only|chi doc|chi xem|only read)\b', t):
        needs = {'pages'}
    else:
        for need, pattern in [('accounts', 'login|log in|sign.in|accounts?|dang nhap|tai khoan'),
                              ('uploads', 'uploads?|photos?|gui anh|tai anh|anh|tep'),
                              ('data', 'save data|luu du lieu')]:
            if re.search(r'\b(?:no|without|khong(?: can| co)?) (?:an? )?(?:' + pattern + r')\b', t):
                needs.discard(need)
                if need == 'accounts':
                    login = 'no'
    if not edited and any(f['name'] == 'guest' and not f['negated'] for f in plan['facts']):
        needs.discard('accounts')
        login = 'no'
    if login == 'yes' and not edited:
        needs.add('accounts')
    if len(needs)>1:
        needs.discard('pages')
    if not needs and (keys or draft.get('awaiting_kind') or draft.get('generic')):
        needs = {'data'}
    f = {**defaults, **{k:v for k,v in facts.items() if v not in ('unknown',['unknown'])}}
    f['needs'] = tuple(k for k in QUESTIONS['needs'][4] if k in needs)
    noun, action = kinds.profile(original, keys, vi)
    i = int(not vi)
    if not keys or edited or len(keys)>1 or needs != implied:
        labels = [QUESTIONS['needs'][4][k][i].lower() for k in f['needs']]
        action = ('mọi người có thể ' if vi else 'people can ') + ', '.join(labels)
    if plan['reason'] == 'write' and not edited and 'blog' in keys:
        action = 'độc giả có thể gửi bình luận' if vi else 'readers can post comments'
    if keys == ['shop'] and needs == {'data'} and login == 'no':
        action = 'khách chọn sản phẩm rồi đặt hàng mà không cần đăng nhập' if vi else 'customers place orders without signing in'
    if needs == {'pages'} and implied != needs:
        action = 'khách chỉ vào đọc' if vi else 'visitors only read the page'
    if vi:
        where = 'Với' if noun in ('tiệm nail', 'phòng khám', 'khách sạn', 'salon', 'shop', 'cửa hàng') else 'Trên'
        intro = f'Mình đoán · {where} {noun}, {action}.'
    else:
        intro = f'My guess · For your {noun}, {action}.'
    place = QUESTIONS['region'][4][f['region']][i]
    if f['region'] == SG and ('viet nam' in t or 'vietnam' in t or 'region' not in facts):
        place = 'Việt Nam' if vi else 'Vietnam'
    size = QUESTIONS['visitors'][4][f['visitors']][i].lower()
    quoted = None
    if f['visitors'] == 'large':
        size = 'lượng khách tăng đột biến' if vi else 'sudden peaks'
    if 'visitors' not in facts:
        size = 'khoảng 100 người mỗi ngày' if vi else 'about 100 people a day'
    elif count := re.search(r'\b\d[\d,.]*\s*(?:người|nhân viên|khách|users?|visitors?|staff|people)\b', original, re.I):
        size = quoted = count.group()
    intro += (f' Mình tạm tính {size}, chủ yếu ở {place}.' if vi else f' I’ll plan for {size}, mainly in {place}.')
    if 'jobs' in needs:
        intro += ' ' + request_plan.COPY['background'][i]
    if plan['reason'] == 'hold' and needs != {'pages'}:
        intro += ' ' + request_plan.COPY['hold'][i]
    record['app'] = dict(f, needs=list(f['needs']), kind='+'.join(keys) or ('generic' if needs else 'unknown'),
                         priorities=priorities, explicit=facts, crowd=quoted)
    record['parts'] = {}
    planner = dict(app=facts, generic=bool(needs and not keys), kinds=keys, login=login, edited=edited, priorities=priorities, text=original, answers=[])

    def ask(fields, name):
        pending = [x for x in fields if not x.get('confirmed')]
        q = dict(id=name, prompt='\n'.join(x['prompt'] for x in pending), reason='', options=[], fields=fields)
        record.update(missing=[x['id'] for x in pending], gap=name)
        intake['readiness'].update(status='NEEDS_INPUT', question=q, blocking_questions=[q['prompt']])
        return dict(planner, question=q), [dict(role='assistant',kind='question',question=q)]

    def choice(key, confirmed=False):
        value = f.get(key)
        values = list(value) if key=='needs' else [value] if confirmed else []
        q = field(key, values, vi, confirmed, allow_unknown=False)
        q['inferred'] = facts.get(key) in (None, 'unknown') or key=='needs' and needs!=explicit
        if key == 'code' and 'github' in t:
            q['options'][1]['label'] = 'Code trên GitHub' if vi else 'Source code on GitHub'
        if key == 'uptime':
            q['reason'] = 'Giá tạm tính, chưa gồm dung lượng và traffic.' if vi else 'Estimates exclude storage and traffic.'
            for item, labels in zip(q['options'], [('Chờ sửa xong, rẻ hơn', 'Wait for the fix and pay less'),
                                                   ('Server khác chạy thay ngay', 'A second server takes over')]):
                d = supported(options(dict(f, uptime=item['value']))[0])
                item.update(label=labels[i], description=estimate(d,vi).split(',')[0])
        return q

    if not needs:
        planner['awaiting_kind'] = True
        return ask([choice('kind')], 'app')
    pending = []
    if needs != {'pages'} and 'uptime' not in facts:
        if 'visitors' not in facts and re.search(
                r'\b(?:crowds?|busy|peaks?|spikes?|sudden|rat dong|dong khach|dot bien|cao diem|rat nhieu)\b', t):
            pending.append('visitors')
        if not login and not edited and 'accounts' not in needs and set(keys) <= {'api', 'video'}:
            pending.append('login')
        pending.append('uptime')
    if 'visitors' in pending:
        intro = intro.split('. ')[0] + '.'
    if pending:
        fields = [choice(k) for k in pending[:2]]
        fields[0]['intro'] = intro
        fields.extend(choice(k, True) for k in DOMAINS if k not in pending)
        return ask(fields,'app')
    plans = options(f)
    if not plans[0]['count']:
        why = 'Trang chỉ để xem nên không cần máy chạy cả ngày.' if vi else 'Read-only pages need no always-on server.'
    elif f['visitors'] == 'large':
        why = 'AWS tự thêm server khi tải tăng.' if vi else 'AWS adds servers as demand rises.'
    elif f['uptime'] == 'must':
        why = 'Hai máy ở hai nơi giúp khách dùng tiếp khi một máy hỏng.' if vi else 'You need the app to stay online, so I suggest two servers in separate zones.'
    else:
        why = 'Bắt đầu với một máy để giảm chi phí.' if vi else 'Start with one server to keep costs down.'
    warning = ('Bản này chưa có HTTPS, chỉ dùng để thử, đừng nhập dữ liệu thật.' if vi else
               'This design has no HTTPS yet. Use it for testing only and keep real data out.')
    record['parts'].update(components=plans[0]['components'], size=plans[0]['size'])
    if len(plans) > 1 and selected is None:
        cards = []
        for n,d in enumerate(plans):
            actual = supported(d)
            if 'autoscaling' in d['components']:
                title = 'Tự thêm server khi đông khách' if vi else 'Adds servers when it gets busy'
                trade = ('Bình thường 2 server, lúc đông tăng tới 6. Server mới cần vài phút để chạy.' if vi else
                         'Normally 2 servers, up to 6 when busy. New ones need a few minutes to start.')
            elif n and f['visitors'] == 'large':
                title = 'Hai server cố định' if vi else 'Two fixed servers'
                trade = ('Chi phí không tăng, nhưng lúc quá đông web có thể chậm.' if vi else
                         'The bill stays the same, but the site may slow down in a rush.')
            elif d['count'] == 2:
                title = 'Hai server, ít bị ngưng hơn' if vi else 'Two servers for fewer interruptions'
                trade = 'Một máy hỏng thì máy kia vẫn phục vụ khách.' if vi else 'If one fails, the other keeps serving visitors.'
            else:
                title = 'Một server, tiết kiệm nhất' if vi else 'One server, lowest cost'
                trade = ('Server hỏng thì AWS tự tạo server mới, web ngưng vài phút.' if vi else
                         'If it fails, AWS starts a new one. Expect a few minutes offline.')
            cards.append(dict(value=str(n), label=title, recommended=n==0,
                              description='\n'.join([trade, estimate(actual,vi), describe(actual)])))
        return ask([dict(id='plan', intro=intro if not draft else '', prompt='Chọn phương án' if vi else 'Choose a design',
                         options=cards, reason=why + '\n' + warning, grounds=grounds(engine, plans[0], vi))], 'plan')
    d = plans[int(selected or 0)]
    parts = d['components']
    region = f['region']
    if not d['count']:
        task = f'Create a static website. disable versioning. {region}'
        result, replies = design.prepare(engine,dict(text=task),brief,messages)
    else:
        size = supported(d)['size']
        task = f"{d['count']} private EC2 {size} public ALB 2 zones {region}"
        maximum = 6 if 'autoscaling' in parts else d['count']
        task += f" auto scaling {d['count']} to {maximum}"
        if 'database' in parts:
            task += ' RDS PostgreSQL'
        if 'database_multi_az' in parts:
            task += ' multi-az'
        if 'bucket_uploads' in parts:
            task += ' private S3 uploads'
        if 'queue' in parts:
            task += ' SQS queue'
        prepared = design.prepare_network(engine, task, {}, brief, messages)
        if not prepared:
            record['missing'] = ['design']
            intake['readiness'].pop('question', None)
            intake['readiness'].update(status='CAPABILITY_GAP')
            return None, [dict(role='assistant', kind='text', text=(
                'Mình chưa kết nối được công cụ tạo code.' if vi else 'The code generator is unavailable.'))]
        result, replies = prepared
    if result and result.get('design'):
        result['reason'] = why if not d['count'] else result['reason']
        actual = supported(d)
        record['estimate'] = estimate(actual,vi)
        result['notice'] = (why if not selected or selected == '0' else '') + '\n' + record['estimate'].rstrip('.')
        if d['count']:
            result['notice'] += '.\n' + warning
            if 'container' in parts:
                result['notice'] += ('\nBản này dùng EC2, chưa chạy container.' if vi else
                                     '\nThis version uses EC2 and does not run your container.')
            result['notice'] += ('\nCài app sẵn trong AMI hoặc user data để server mới chạy được ngay. Lưu tệp ở S3, dữ liệu ở RDS, đừng lưu trên server.' if vi else
                                 '\nInstall the app through the AMI or user data so new servers can run it. Keep files and data off the server, in S3 and RDS.')
            if len(plans) == 1:
                result['grounds'] = grounds(engine, d, vi)
            result['spec']['resources'] = [describe(actual), 'HTTP']
        if selected == '1' and plans[0]['count'] == 1:
            f['uptime'] = record['app']['uptime'] = facts['uptime'] = 'must'
        alerts = []
        if kept_in_vietnam(original):
            alerts.append('AWS chưa có Region ở Việt Nam. Hãy hỏi lại nơi yêu cầu giữ dữ liệu trong nước.' if vi else
                          'AWS has no Region in Vietnam. Check with whoever requires the data to stay there.')
        if d['count']:
            alerts.append(NO_HTTPS[int(not vi)])
            if 'container' in parts:
                alerts.append('Chạy trên EC2, chưa chạy container của bạn.' if vi else 'Runs on EC2, not your container yet.')
        built = dict(min=d['count'], max=(6 if 'autoscaling' in parts else d['count']), size=actual['size'], region=region, parts=set(parts))
        result.update(why=evidence(record['app'], built, vi), cost=short_cost(record['estimate'], vi), alerts=alerts)
        editor = [choice(k, True) for k in DOMAINS if d['count'] or k in ('needs','region')]
        result.update(editor=editor, planner=planner)
        summary = [intro]
        if kept_in_vietnam(original):
            place = REGIONS.get(d['region'], d['region'])
            summary.append(f'AWS chưa có Region ở Việt Nam nên bản này đặt ở {place}. Hãy hỏi lại nơi yêu cầu giữ dữ liệu trong nước.' if vi else
                           f'AWS has no Region in Vietnam, so this design uses {place}. Check with whoever requires the data to stay there.')
        summary.append((f'Thiết kế này lo chỗ chạy, chưa có phần mềm cho {noun}. Bạn cần có code hoặc dùng phần mềm có sẵn.' if vi else
                        f'This covers hosting for your {noun}. You’ll need your own code or existing software.'))
        if 'school' in keys or 'members' in keys or re.search(r'clinic|phong kham|benh nhan|thanh toan|tra tien|payment|checkout', t):
            summary.append('Chỉ cho người có quyền xem thông tin cá nhân.' if vi else 'Restrict access to personal details to authorized people.')
        result['notice'] = '\n'.join(summary + [result['notice']])
        brief.update(mode='supported_generation',unsupported=[])
    return result, replies
