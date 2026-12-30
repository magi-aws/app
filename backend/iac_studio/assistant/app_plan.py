"""Conversation adapter for the application planner. Only confirmed choices reach generation."""
import re

from . import design
from .brief import NEW_SCOPE, capabilities
from .choices import default_command
from .planning import DOMAINS, DEFAULT, SG, US, extract, scores, options, estimate
from .text import normal

QUESTIONS = {
    'priorities': ('Điều nào cần lưu ý thêm?', 'Anything else to consider?',
                   'Không bắt buộc. Mình dùng để nhắc bạn việc cần làm sau khi tạo code.',
                   'Optional. This helps prioritize follow-up steps after code generation.',
                   {'personal': ('Dữ liệu cá nhân', 'Personal data'), 'keep': ('Không được mất dữ liệu', 'Cannot lose data'),
                    'loose': ('Dữ liệu tạm', 'Throwaway data'), 'money': ('Ngân sách hạn chế', 'Tight budget'),
                    'share': ('Chia sẻ tệp', 'Shared files'), 'secret': ('Tài liệu mật', 'Confidential files'),
                    'domain': ('Đã có tên miền', 'Own a domain'), 'update': ('Tải bản cập nhật', 'Download updates'),
                    'short': ('Dùng thử ngắn ngày', 'Short trial')}),

    'needs': ('Ứng dụng cần làm gì?', 'What should the app do?',
              'Chọn các việc cần làm để mình biết cần lưu gì và xử lý ở đâu.',
              'Select all that apply so I can plan storage and processing.',
              {'pages': ('Chỉ xem trang', 'Only show pages'), 'accounts': ('Đăng nhập và tài khoản', 'Sign-in and accounts'),
               'data': ('Lưu đơn hàng, bài viết', 'Save orders or posts'), 'uploads': ('Tải ảnh hoặc tệp lên', 'Upload photos or files'),
               'jobs': ('Chạy việc lâu như gửi email, xử lý video', 'Run background jobs like email or video')}),
    'visitors': ('Mỗi ngày có khoảng bao nhiêu người dùng?', 'How many people use it each day?',
                 'Mình ước tính mức khởi đầu, sau này tăng được.', 'This is a starting estimate. You can scale up later.',
                 {'few': ('Dùng thử hoặc vài người', 'Trying it out or a few people'), 'small': ('Dưới khoảng 100', 'Under about 100'),
                  'medium': ('Vài trăm đến vài nghìn', 'Hundreds to a few thousand'), 'large': ('Nhiều hơn hoặc tăng đột biến', 'More or sudden peaks')}),
    'uptime': ('Nếu ứng dụng ngừng một lúc thì sao?', 'What if the app stops for a while?',
               'Chạy thêm một bản dự phòng sẽ tốn tiền cả ngày.', 'A second copy costs extra around the clock.',
               {'ok': ('Không sao, sửa sau được', 'Fine, fix it later'), 'must': ('Phải chạy liên tục vì khách đang chờ', 'Keep running, customers are waiting')}),
    'region': ('Người dùng chủ yếu ở đâu?', 'Where are most users?',
               'Đặt gần người dùng để họ đỡ phải chờ.', 'Hosting nearby can reduce delays.',
               dict(zip(DOMAINS['region'], [('Việt Nam, Đông Nam Á','Vietnam or Southeast Asia'), ('Nhật Bản','Japan'),
                                            ('Châu Âu','Europe'), ('Mỹ','United States')]))),
    'code': ('Bạn đã viết ứng dụng đến đâu?', 'Where is your code today?',
             'Mình sẽ chọn cách chạy phù hợp với những gì bạn có.', 'This helps me choose how to run what you have.',
             {'none': ('Chưa viết', 'Not written yet'), 'source': ('Trên máy mình hoặc GitHub', 'On my computer or GitHub'),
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


def technical(text):
    """Technical requests and explicit capability gaps have their own handlers."""
    t = normal(text)
    return bool(set(capabilities(text)) - {'HTTPS'} or '·' in t or re.search(
        r'\b(?:npm run|ec2|vpc|s3|postgresql|node\.js|private|staff.only|noi bo|chi (?:cho )?nhan vien|'
        r'luu tep|server|may chu|wordpress|cloudfront|terraform|t3\.|api gateway)\b', t))


def starts(text, form, previous=None, first=False):
    if form:
        return (form.get('start', ([],))[0] == ['app'] or
                bool(set(form.get('visitors', ([],))[0]) - {'read_only'}))
    t = normal(text)
    if re.search(r'\b(?:booking service|online booking|dat lich hen|nhan don hang)\b', t) and '?' not in t and not technical(text):
        return True
    if t in ('app hoac cua hang online', 'an app or online store'):
        return True
    if re.search(r'\b(?:shop|web|website|site|trang|app|ung dung|cua hang|tiem)\b', t) and re.search(
            r'\b(?:bam mua|tra tien|dat banh|dat lich|dat hang|checkout|bookings?|take orders|ngung la)\b', t) and not re.search(
            r'\b(?:ec2|vpc|s3|terraform|lambda|rds|alb)\b', t):
        return True
    if technical(text):
        return False
    if first and describes(text):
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


def field(key, values, vi, confirmed=False):
    i = int(not vi)
    row = QUESTIONS[key]
    items = [dict(value=v, label=pair[i]) for v,pair in row[4].items()]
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


def supported(d):
    if not d['count']:
        return d
    parts = set(d['components']) - {'container', 'autoscaling', 'https'}
    size = {'small': 't3.micro', 'medium': 't3.small'}.get(d['size'], d['size'])
    return {**d, 'size': size, 'components': sorted(parts | {'server', 'load_balancer'})}


def prepare(engine, text, form, draft, brief, messages):
    vi = brief['language']=='vi'
    intake = brief['intake']
    record = intake['steps']
    record.update(ambiguous=[], blocked=[], missing=[], gap=None)
    record.pop('survey', None)
    facts = dict(draft.get('app', {}))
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
            if key=='priorities':
                priorities = ids
            elif key=='plan':
                selected = ids[0]
            else:
                facts[key] = ids if key=='needs' else ids[0]
    else:
        found = extract(text)
        for q in draft.get('question', {}).get('fields', []):
            for option in q['options']:
                if q['id'] in DOMAINS and normal(text)==normal(option['label']):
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
                if normal(text).strip() in (normal(item['label']), str(index + 1), ('first', 'second')[index]):
                    selected = item['value']
    defaults = {**DEFAULT, 'region': SG if vi else US}
    f = {k:defaults[k] if v in ('unknown',['unknown']) else v for k,v in facts.items()}
    if 'needs' in f:
        f['needs'] = tuple(f['needs'])
    partial = bool(f.get('needs') and f['needs']!=('pages',) and not form and not draft.get('complete')
                   and normal(text).strip(' .!') not in ('yes','correct','dung roi','continue','tiep tuc','ok'))
    state = tuple(f.get(k) if k!='needs' or not partial else None for k in DOMAINS)
    impact = scores(state)
    if not f.get('needs'):
        # Until the application needs compute, the code and traffic questions may be irrelevant.
        impact = {k:v for k,v in impact.items() if k in ('needs','region')}
    keys = sorted(impact, key=impact.get, reverse=True)[:4]
    record['app'] = dict(facts, priorities=priorities)
    record['parts'] = {k:list(impact[k]) for k in keys}

    def ask(fields, name):
        q = dict(id=name, prompt='\n'.join(x['prompt'] for x in fields if not x.get('confirmed')),
                 reason='', options=[], fields=fields)
        record.update(missing=[x['id'] for x in fields if not x.get('confirmed')], gap=name)
        intake['readiness'].update(status='NEEDS_INPUT', question=q, blocking_questions=[q['prompt']])
        return dict(app=facts, priorities=priorities, complete=bool(f.get('needs')) and not partial, text=draft.get('text',text), answers=[], question=q), [
            dict(role='assistant',kind='question',question=q)]

    if keys:
        fields = [field(k, facts.get(k,[]) if k=='needs' else [], vi) for k in keys]
        fields.extend(field(k,v if k=='needs' else [v],vi,True) for k,v in facts.items() if k not in keys)
        if 'needs' in keys and 'needs' not in facts and re.search(r'\b(shop|cua hang|online store)\b', normal(draft.get('text',text))):
            next(q for q in fields if q['id']=='needs').update(selected=['data'], inferred=True)
        if len(keys)<4 and 'priorities' not in draft and f.get('needs') != ('pages',):
            fields.append(field('priorities',[],vi))
        return ask(fields,'app')
    f = {**defaults, **f}
    plans = options(f)
    if not plans[0]['count']:
        why = 'Trang chỉ để xem nên không cần máy chạy cả ngày.' if vi else 'Read-only pages need no always-on server.'
    elif f['uptime'] == 'must':
        why = 'Bạn cần ứng dụng chạy liên tục nên mình chọn hai máy ở hai nơi.' if vi else 'You need the app to stay online, so I suggest two servers in separate zones.'
    elif f['visitors'] == 'large':
        why = 'Hai máy chia tải khi khách tăng đột biến.' if vi else 'Two servers share traffic during peaks.'
    else:
        why = 'Bắt đầu với một máy để giảm chi phí.' if vi else 'Start with one server to keep costs down.'
    if 'database' in plans[0]['components']:
        why += ' RDS lưu tài khoản hoặc đơn hàng.' if vi else ' RDS stores accounts or orders.'
    warning = ('Bản này chưa có HTTPS, chỉ dùng để thử, đừng nhập dữ liệu thật.' if vi else
               'This design has no HTTPS yet. Use it for testing only and keep real data out.')
    record['parts'].update(components=plans[0]['components'], size=plans[0]['size'])
    if plans[0]['count'] and selected is None:
        cards = []
        for n,d in enumerate(plans):
            actual = supported(d)
            if d['count'] == 2:
                title = 'Hai máy dự phòng cho nhau, ít bị ngưng hơn' if vi else 'Two servers for fewer interruptions'
                trade = 'Một máy hỏng thì máy kia vẫn phục vụ khách.' if vi else 'If one fails, the other keeps serving visitors.'
            else:
                title = 'Một máy chủ, tiết kiệm nhất' if vi else 'One server, lowest cost'
                trade = 'Máy hỏng thì phải chờ sửa.' if vi else 'If it fails, the app stops until it is repaired.'
            cards.append(dict(value=str(n), label=title, recommended=n==0,
                              description='\n'.join([describe(actual), trade, estimate(actual,vi)])))
        return ask([dict(id='plan', prompt='Chọn phương án' if vi else 'Choose a design',
                         options=cards, reason=why + '\n' + warning)], 'plan')
    d = plans[int(selected or 0)]
    parts = d['components']
    region = f['region']
    if not d['count']:
        task = f'Create a static website. disable versioning. {region}'
        result, replies = design.prepare(engine,dict(text=task),brief,messages)
    else:
        size = supported(d)['size']
        task = f"{d['count']} private EC2 {size} public ALB 2 zones {region}"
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
            if 'autoscaling' in parts:
                result['notice'] += ('\nChưa có Auto Scaling.' if vi else '\nAuto Scaling is not included.')
            result['spec']['resources'] = [describe(actual), 'HTTP']
        result['notice'] += ('\nMã hóa khi lưu, không mở SSH, kho và dữ liệu riêng tư.' if vi else '\nEncrypted storage, no SSH, private buckets and databases.')
        brief.update(mode='supported_generation',unsupported=[])
    return result, replies
