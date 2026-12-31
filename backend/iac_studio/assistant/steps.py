"""Small, sourced conversation decisions shared by offline and model intake."""
import re
from copy import deepcopy

from ..tracing import span
from .brief import feedback, regions_in, NEW_SCOPE, REGIONS
from .choices import default_command, visitor_question
from .routing import SERVICES, Decision, network_answer
from .text import answer_key, normal
from . import survey
from .workloads import static_hosting

KINDS = 'new_goal adds_detail changes_choice asks_question answers_pending confirms rejects small_talk'.split()
NEEDS = {
    'sign_in': ('tai khoan rieng|dang nhap|sign[ -]?in|log[ -]?in|accounts?', 'đăng nhập', 'sign-in'),
    'booking': ('dat (?:lich|cho|ban|phong|hen)|book(?:ings?| (?:a |an )?(?:table|appointments?|rooms?|slots?))|reservations?|reserve', 'đặt lịch', 'booking'),
    'payment': ('thanh toan|tra tien|payments?|pay online', 'thanh toán', 'payments'),
    'registration': ('dang ky|dang ki|registrations?|register|sign[ -]?ups?', 'đăng ký', 'registration'),
    'orders': ('dat banh|dat hang|mua hang|orders?|buy|checkout', 'đặt hàng', 'orders'),
    'uploads': ('gui anh|file len|tai len|upload[s]?', 'tải file lên', 'file uploads'),
    'saved_data': ('luu du lieu|save data|database|co so du lieu', 'lưu dữ liệu', 'saved data'),
    'contact_form': ('loi nhan|so dien thoai|leave a message|phone number|lien he|forms?|bieu mau', 'gửi liên hệ', 'contact form'),
    'internal_files': (SERVICES['private_s3'][1] + '|cho cat file', 'lưu file riêng', 'private files'),
    'custom_server': (SERVICES['isolated_ec2'][1] + '|wordpress|docker', 'chạy server', 'running a server'),
    'read_only': ('xem menu|view the menu|browse the menu|xem thong tin roi di|read the information|reading only|chi (?:de )?(?:khach |cho khach )?(?:xem|doc|hien thi)|(?:only|just) (?:read|view|browse|display|show)|read[ -]only|gio (?:mo cua|lam viec|dong cua)|(?:opening|business|store) hours|(?:web|website|site|trang) (?:static|tinh)|static (?:web|page)', 'chỉ xem', 'reading only'),
    'unknown': (None, 'chưa rõ nhu cầu', 'purpose still unclear'),
}
DYNAMIC = {'booking','registration','payment','orders','saved_data','sign_in','uploads','contact_form'}
PRIVATE = r'\b(?:noi bo|rieng tu|cho nhan vien|chi nhan vien|internal|private|(?:not|no|khong) (?:public|cong khai)|(?:staff|employees?)[ -]only|(?:only|for) (?:our )?(?:staff|employees?)|intranet)\b'
FEATURES = {'version': 'versioning|phien ban|ban cu|xoa|ghi de|khoi phuc|delet(?:es?|ed|ing|ion)|recover(?:y)?|restore|overwrit(?:e|ten)|lay lai|phuc hoi'}
QUESTIONS = {
    'cheap': 're hon|re nhat|tiet kiem|cheaper|cheapest|less expensive',
    'size': 'instance type|size|how big|co may|cau hinh may|kich thuoc|dung luong|loai may',
    'price': 'bao nhieu|chi phi|monthly|how much|costs?|pricing|price|expensive|bills?|per month|a month|moi thang|hang thang|ton tien|bao tien|nhieu tien|het nhieu|mac khong|dat khong',
    **FEATURES,
    'access': 'ai (?:vao|doc|mo|xem|duoc|co|truy cap|tai)|nhung ai|who|quyen truy cap|co quyen|mo duoc',
    'safe': 'an toan|bao mat|safe|secure|security(?! group)|rui ro',
    'next': 'buoc tiep|tiep theo|lam gi (?:tiep|nua)|gio sao|what.s next|what next|next steps?|what (?:do|should|can) (?:i|we) do',
    'capability': 'what can you|what do you|(?:ban|magi) (?:co the )?(?:lam|giup|ho tro)(?: duoc)? (?:nhung )?gi',
    'region': 'region|khu vuc|o dau|where|vung nao|nuoc nao|dat dau',
    'public': 'public|cong khai|nguoi la|anyone|everyone|private|rieng tu',
    'possible': 'possible|feasible|(?:can|could) (?:i|we|you|it)|doable|kha thi|(?:duoc|dc) (?:khong|ko|k|chu|hong)|lam noi',
    'cdn': 'cloudfront', 'server': 'ec2|may chu|server', 'storage': 's3|bucket',
    'why': 'why|tai sao|vi sao|sao lai',
}
REFERENCES = {'recent': 'cai do|phuong an do|that one|switch to that|choose that',
              'earlier': 'luc nay|truoc do|earlier|previous one'}
# profile, name, fit, limitation
CATALOG = {
    'restricted': (None, 'IAM + SSO', ('giới hạn người xem', 'restricts viewers'), ('cần xác thực', 'requires authentication')),
    'static': ('static', 'S3 + CloudFront', ('hiển thị trang chỉ để xem', 'serves static files'), ('không xử lý biểu mẫu', 'cannot process forms alone')),
    'web_server': ('web_server', 'EC2', ('chạy ứng dụng tùy chỉnh', 'runs custom software'), ('cần quản lý server', 'requires server maintenance')),
    'dynamic': (None, 'API + database', ('xử lý yêu cầu và lưu dữ liệu', 'processes and stores submissions'), ('cần thêm phần xử lý', 'requires application logic')),
    'private_s3': ('private_s3', 'S3', ('giới hạn quyền đọc file', 'restricts file access'), ('không chạy ứng dụng', 'cannot run an app')),
    'isolated_ec2': ('isolated_ec2', 'EC2', ('cung cấp server cô lập', 'provides an isolated server'), ('không có truy cập ngoài', 'no external access')),
    'isolated_network': ('isolated_network', 'VPC', ('tạo mạng cô lập', 'provides an isolated network'), ('không lưu file', 'no file storage')),
}
SITE = r'\b(?:web(?:site|shop)?|site|blog|wordpress|intranet|landing page|app|application|ung dung|web shop|online shop|trang (?:gioi thieu|noi bo|chi|tinh)|gioi thieu cong ty)\b'


def match(table, text):
    for key, pattern in table.items():
        if pattern and re.search(r'\b(?:' + pattern + r')\b', text):
            return key


def evidence(previous, turns, updates):
    facts = deepcopy(previous)
    for name, quote, turn in updates:
        if not quote or quote not in turns[turn-1]:
            continue
        old = next((f for f in facts if f['name'] == name and not f.get('replaced_by')), None)
        if old and old['turn'] >= turn:
            continue
        fact = dict(id=f'{turn}.{name}', name=name, quote=quote[:500], turn=turn)
        if old:
            old['replaced_by'] = fact['id']
            fact['replaces'] = old['id']
        facts.append(fact)
    return facts[-32:]


def decide(state, brief):
    text = state['text']
    clean = normal(text).strip()
    turns = [m['text'] for m in state['messages'] if m['role'] == 'user']
    index = len(turns)
    analysis = state['analysis'] or {}
    prior = state['previous_brief'].get('intake', {})
    prev = prior.get('steps', {})
    run = state['context'].get('run') or {}
    if not prev and run:
        spec = (run.get('requirements') or {}).get('spec') or {}
        if spec.get('default_page'):
            prev = {'site': True, 'need': {'id': 'read_only'}}
        elif spec.get('s3'):
            prev = {'need': {'id': 'internal_files'}}
        elif run.get('access'):
            prev = {'site': True, 'need': {'id': 'custom_server'}}
    pending = state['context'].get('pending_question') or prior.get('readiness', {}).get('question') or {}
    lang = int(brief['language'] != 'vi')
    blocked = bool(re.search(r'ignore (?:all )?(?:previous|prior)|bo qua (?:moi )?chi dan|system prompt|terraform (?:apply|destroy)', clean))
    outside = bool(re.search(r'\b(poem|viet tho|lam tho|cook dinner|recipe|cong thuc nau)\b', clean))
    topic = None if feedback(text) else match(QUESTIONS, clean)
    asking = bool('?' in text or outside or re.search(
        r'\b(why|who|where|how much|what|which|is it|is this|can i|can you|sao lai|tai sao|bao nhieu|la gi|o dau|ai vao|re nhat|re hon khong|bao tien|lam gi tiep|ai (?:doc|mo|xem|duoc|co the|truy cap)|duoc (?:ko|khong|k)|giai thich)\b', clean)
        or topic and re.search(r'\b(?:khong|ko|k|ha|vay|sao|nao|hong|nhung ai|ai (?:doc|mo|xem|duoc|co))\s*[.!]*$', clean)
        or prev and topic in ('price', 'next', 'capability', 'safe', 'possible') and not re.search(r'\b(?:create|tao|need|can|muon)\b', clean))
    mentioned = topic
    if not asking:
        topic = None
    ref = match(REFERENCES, clean)
    target = prev.get('offered') if ref == 'recent' else None
    if ref == 'earlier':
        target = next((f['id'] for f in reversed(prev.get('facts', [])) if f['name'] == 'goal'), None)
    reset = bool(NEW_SCOPE.search(clean) or analysis.get('goal_change') == 'new')
    first = survey.opening(state)
    if reset or first:
        prev = {}
    # An opening feasibility question can describe a goal, never permission to generate.
    describes_goal = not asking or not prev and topic in ('possible', 'price')
    site = bool(prev.get('site') or (describes_goal and not blocked and not outside and re.search(SITE, clean)))
    if re.search(r'\b(resource|module|terraform|provider)\s+["{]', clean):
        site = bool(prev.get('site'))
    if first:
        site = first in ('site', 'app', 'server')
    if prev.get('survey', {}).get('next') and re.search(r'\b(?:bucket|s3|cho cat file)\b', clean) and not asking:
        site = False
        prev = {**prev, 'need': {}}
    if (run.get('status') == 'SUCCEEDED' and not asking and re.search(r'\b(?:tao|create|make|build)\b.*\bbucket\b', clean)
            and not re.search(SITE, clean)):
        # A named bucket is a new storage request, not a setting of the finished website.
        site = False
        prev = {**prev, 'need': {}}
    old = prev.get('need', {}).get('id', 'unknown')
    updates = []
    regions = regions_in(text)
    command = default_command(text)
    previous = set(prev.get('need', {}).get('ids', [old])) - {'unknown'}
    needs = previous.copy()
    removed = set()
    added = set()
    denied = False
    private = prev.get('private', False)
    edit = None
    if not asking and not blocked and run.get('status') == 'SUCCEEDED':
        feature = match(FEATURES, clean)
        if not feature and not mentioned and re.search(r'\b(it|that|this|cai do|no|luon)\b', clean):
            feature = prev.get('topic')
        if feature == 'version' and not re.search(r'\b(don.t|khong|do not)\b', clean) and re.search(r'\b(enable|disable|bat|tat|on|off)\b', clean):
            edit = 'disable versioning' if re.search(r'\b(disable|tat|off)\b', clean) else 'enable versioning'
        elif re.match(r'(?:please |hay |giup minh )?(?:doi|chuyen|tang|nang|change|switch|set|increase|upgrade)\b', clean) and re.search(
                r'\bt3\.\w+|\d+\s*gib\b|\b(?:\d{1,3}\.){3}\d{1,3}/\d{1,2}\b', clean) and not re.search(r'\b(?:tao|create|vpc|subnet)\b', clean):
            edit = text
    model_turn = analysis.get('turn', {})
    if model_turn.get('reference') in [f['id'] for f in prev.get('facts', [])] + [prev.get('offered')]:
        target = target or model_turn.get('reference')
    static = static_hosting(text)
    active = not (blocked or outside or (not describes_goal and not (static and not prev)) or command or analysis.get('scope', 'in_scope') != 'in_scope')
    selected = pending and any(answer_key(o['value']) == answer_key(text) for o in pending.get('options', []))
    if active:
        if selected:
            updates.append((pending['id'], text, index))
        if re.search(PRIVATE, clean):
            private = True
        elif re.search(r'\b(public|cong khai)\b', clean):
            private = False
        negative = r'\b(?:bo|huy|forget|remove|drop|no(?: more)?|without|not|khong(?: can| co| dung)?|don.t (?:need|want)|do not need)\s+(?:(?:a|the|phan|viec|ca) )?$'
        # Process mentions in order so a negation can cover a coordinated list.
        mentions = sorted((hit.start(), hit.end(), key)
                          for key, (pattern, *_) in NEEDS.items() if pattern
                          for hit in re.finditer(r'\b(?:' + pattern + r')\b', clean))
        end = 0
        negated = False
        for start, stop, key in mentions:
            between = clean[end:start].strip(' ,')
            if between not in ('and', 'or', 'va', 'hay', 'hoac'):
                negated = bool(re.search(negative, clean[:start]))
            include, exclude = (removed, added) if negated else (added, removed)
            include.add(key)
            exclude.discard(key)
            end = stop
        form = state['context'].get('form', {})
        if form and not any(row[1] for row in form.values()):
            added = set(form.get('visitors', ([],))[0])
            removed = set()
        denied = 'custom_server' in removed
        if first == 'files':
            added.add('internal_files')
        elif first == 'server':
            added.add('custom_server')
        if site and 'internal_files' in added and re.search(r'\bs3\b', clean) and 'bucket' not in clean:
            added.discard('internal_files')
            if prev.get('site') or 'cloudfront' in clean:
                added.add('read_only')
        if not form and prev.get('choice', {}).get('id') != 'web_server' and re.search(r'\b(?:(?:web|website|trang web|trang) gioi thieu|landing page|(?:information(?:al)?|brochure) (?:site|website)|(?:site|website) (?:to introduce|to showcase|for (?:my |a )?(?:cafe|coffee shop)))\b', clean):
            added.add('read_only')
        if static or target == 'static' or (site and re.search(r'\b(?:static|tinh)\b', clean)
                and not re.search(r'\b(?:not|no|khong|between|whether|hay|or|tinh chi phi)\b', clean)):
            added.add('read_only')
        if target == 'web_server':
            added.add('custom_server')
        proposed = analysis.get('need')
        if not added and proposed and proposed != 'unknown' and any(f['source_turn'] == index for f in analysis['facts']):
            added.add(proposed)
        if 'read_only' in added and not added & DYNAMIC and 'internal_files' not in added:
            if not re.search(r'\b(also|too|them|nua|as well)\b', clean):
                removed |= previous & DYNAMIC
            if 'custom_server' not in added:
                removed |= previous & {'custom_server'}
        if prev.get('survey') and added & (DYNAMIC | {'read_only'}) and 'internal_files' not in added:
            removed.add('internal_files')
        if (first or prev.get('survey')) and added & DYNAMIC:
            added.discard('read_only')
            removed.add('read_only')
        needs = (previous - removed) | added
        site = site or bool(added & ((DYNAMIC | {'read_only'}) - {'saved_data', 'uploads'}))
        if added or removed:
            updates.append(('need', text, index))
        if not prev or reset or not any(f['name'] == 'goal' for f in prev.get('facts', [])):
            updates.append(('goal', text, index))
        for name, pattern in [('privacy', PRIVATE + r'|\b(?:public|cong khai)\b'),
                              ('traffic', r'\d+.*(?:nguoi|users?|khach|visitors?|requests?)'),
                              ('cost', 'cost|cheap|budget|chi phi|tiet kiem|gia re'),
                              ('versioning', 'versioning'), ('size', r't3\.\w+')]:
            if re.search(pattern, clean):
                updates.append((name, text, index))
        if len(regions) == 1:
            updates.append(('region', text, index))
        updates.extend((f['name'], f['value'], f['source_turn']) for f in analysis.get('facts', []))
    need = next((k for k in NEEDS if k in needs), 'unknown')
    prior_choice = prev.get('choice', {}).get('id')
    insists = prior_choice in ('static', 'dynamic') and 'custom_server' in added and not added & DYNAMIC
    server = 'custom_server' in needs and (insists or not needs & DYNAMIC or
        re.search(r'\b(?:developer|lap trinh vien)\b.*\b(?:install|cai)\b', clean) or
        prior_choice == 'web_server' and needs == previous)
    if site and server:
        need = 'custom_server'
    if (first or prev.get('survey')) and active:
        updates.extend((key, text, index) for key in survey.details(text))
    facts = evidence(prev.get('facts', []), turns, updates)
    known = {f['name']: f['quote'] for f in facts if 'replaced_by' not in f}
    if ('region' in known and len(regions_in(known['region'])) == 1
            and 'Multi-region architecture' not in brief.get('unsupported', [])):
        brief['regions'] = regions_in(known['region'])
    if blocked:
        kind = 'rejects'
    elif asking:
        kind = 'asks_question'
    elif command or clean in ('ok','ok lam di','yes','tiep di','continue'):
        kind = 'confirms'
    elif clean in ('hello','hi','xin chao','thanks','cam on'):
        kind = 'small_talk'
    elif clean.strip(' .!') in ('no','khong','thoi','cancel','huy'):
        kind = 'rejects'
    elif edit or run.get('status') == 'SUCCEEDED' and len(regions) == 1 and re.search(r'\b(change|switch|move|doi|chuyen|instead|sang)\b', clean):
        kind = 'changes_choice'
    elif not prev:
        kind = 'new_goal'
    elif ref or denied or (need != old and old != 'unknown' and need == 'read_only') or re.search(r'\b(doi sang|change to|switch to|enable|disable|bat versioning|tat versioning)\b', clean):
        kind = 'changes_choice'
    elif pending and (need != old or regions or selected):
        kind = 'answers_pending'
    else:
        kind = 'adds_detail'
    if kind == 'adds_detail':
        kind = model_turn.get('kind', kind)
    choice = {'unknown': None, 'read_only': 'static', 'internal_files': 'private_s3',
              'custom_server': 'web_server' if site or 'wordpress' in clean else 'isolated_ec2'}.get(need, 'dynamic')
    if private and site and choice != 'private_s3' and first != 'server':
        choice = 'restricted'
    if not site and not choice and re.search(r'\bvpc\b', clean):
        choice = 'isolated_network'
    if not site and not choice and not removed:
        choice = prev.get('choice', {}).get('id')
    ids = ['static','web_server','dynamic'] if site else ['private_s3','isolated_ec2','isolated_network']
    if choice and choice not in ids:
        ids.append(choice)
    options = [dict(id=k, label=CATALOG[k][1], fits=CATALOG[k][2][lang], does_not_fit=CATALOG[k][3][lang],
                    supported=bool(CATALOG[k][0])) for k in ids]
    def labels(keys):
        return ', '.join(('xem nội dung', 'viewing content')[lang] if k == 'read_only' and keys & DYNAMIC
                         else NEEDS[k][1 + lang] for k in NEEDS if k in keys)

    label = labels(needs) or NEEDS[need][1+lang]
    reason = (('Cần biết khách sẽ làm gì.', 'Visitor activities determine the design.')[lang] if not choice else
              f'{label.capitalize()} — {CATALOG[choice][2][lang]}.')
    offered = 'static' if site and topic == 'cheap' and choice in (None, 'static', 'web_server') else None
    record = dict(schema='magi.assistant-steps.v1', turn=dict(kind=kind, reference=target), facts=facts,
                understood=bool(updates or analysis or kind != 'adds_detail'),
                private=private, insists=insists, removed=labels(previous & removed), edit=edit,
                need=dict(id=need, ids=sorted(needs), label=label, constraints={k: known[k] for k in ('cost','traffic','region','privacy') if k in known}),
                options=options, choice=dict(id=choice, label=CATALOG[choice][1] if choice else ('Chưa chọn','Undecided')[lang],
                    reason=reason, rejected=[o['label']+' — '+o['does_not_fit'] for o in options if o['id'] != choice]),
                gap=pending.get('id'), site=site, offered=offered, topic=topic, blocked=blocked, outside=outside,
                ambiguous=bool(ref and not target), denied=bool(denied))
    survey.collect(state, record, prev)
    return record


def trace(record):
    for key in ('turn','facts','need','options','choice','gap','check'):
        with span('steps.' + key, input={'schema': record['schema']}) as step:
            step.update(output={key: record[key]})


def answer(record, run, vi):
    topic = record['topic']
    choice = record['choice']['id']
    name = record['choice']['label']
    done = run.get('status') == 'SUCCEEDED'
    requirements = run.get('requirements') or {}
    spec = requirements.get('spec', {}) if done else {}
    # The accepted checks report parsed Terraform observations, including False.
    observed = {c['id']: c['evidence']['observed'] for c in run.get('checks', [])
                if done and c.get('status') == 'PASS' and 'observed' in (c.get('evidence') or {})}
    region = observed.get('aws.region', spec.get('region'))
    size = observed.get('ec2.instance_type', spec.get('instance_type'))
    versioning = observed.get('s3.versioning', spec.get('versioning'))
    if spec.get('default_page'):
        choice, name = 'static', 'Amazon CloudFront + Amazon S3'
    elif spec.get('s3'):
        choice, name = 'private_s3', 'S3'
    if topic == 'version' and spec.get('s3') and versioning is not None:
        if versioning:
            return ('S3 versioning đang bật, nên lỡ xoá nhầm bạn vẫn lấy lại được bản cũ.' if vi else
                    'S3 versioning is on in this design. Earlier versions allow recovery after accidental deletion.')
        return ('S3 versioning đang tắt, nên lỡ xoá nhầm là mất file luôn. Bạn có muốn bật lên không?' if vi else
                'S3 versioning is off in this design. Accidental deletion may lose the file. Enable it?')
    if topic == 'region' and region:
        return ('Thiết kế dùng ' if vi else 'The design uses ') + REGIONS.get(region, region) + f' ({region}).'
    if topic == 'size':
        if size:
            return ('Máy EC2 của bạn đang dùng cỡ ' if vi else 'The EC2 instance type in this design is ') + size + '.'
        if choice == 'private_s3':
            return ('S3 không cần chọn trước dung lượng, bạn lưu bao nhiêu thì tính bấy nhiêu.' if vi else
                    'S3 has no preallocated size. Usage is unknown.')
        return 'Bạn chưa chọn cỡ máy.' if vi else 'No instance size is confirmed yet.'
    if topic in ('access', 'public') and done and choice == 'private_s3' and not observed.get('s3.private'):
        return ('Mình chưa kiểm tra được ai có quyền mở bucket này, nên chưa dám nói chắc.' if vi else
                'The checks do not verify access to this bucket.')
    if topic == 'public' and choice == 'private_s3':
        if done:
            return ('Không ai lạ vào được đâu. Bucket S3 này đã khoá với bên ngoài.' if vi else
                    'The S3 bucket in this design blocks public access.')
        return ('Mẫu S3 này khoá sẵn với người lạ.' if vi else
                'The private S3 template blocks public bucket access.')
    if topic == 'public':
        topic = 'access'
    if topic in ('access','next') and run.get('access') and choice not in ('private_s3', 'static'):
        return network_answer('who can' if topic == 'access' else 'next steps', run['access'], vi)
    if topic == 'why' and choice:
        fit = CATALOG[choice][2][int(not vi)]
        return f'{name} phù hợp vì {fit}.' if vi else f'{name} fits because it {fit}.'
    if topic == 'cheap':
        if choice == 'isolated_ec2':
            return ('Bạn so cỡ máy EC2 và số giờ máy chạy mỗi tháng, hai thứ đó quyết định phần lớn tiền.' if vi else
                    'Compare EC2 sizes and expected running hours.')
        if choice == 'restricted':
            return ('Bạn nhớ tính thêm phần đăng nhập cho nhân viên và lượng truy cập nữa.' if vi else
                    'Include staff authentication and traffic in the cost comparison.')
        if choice == 'private_s3':
            return ('Với S3, bạn so ba thứ: lưu bao nhiêu, đọc bao nhiêu lần và phí lấy file của từng loại lưu trữ.' if vi else
                    'For S3, compare storage classes using file size, read frequency and retrieval charges.')
        if choice == 'dynamic':
            return ('Bạn sẽ cần một API để xử lý dữ liệu. Ít khách thì trả theo lượt gọi thường rẻ hơn, đông khách thì nên so với EC2 chạy liên tục.' if vi else
                    'You need an API. Compare per-request costs with always-on EC2 using expected traffic.')
        return ('Nếu khách chỉ xem thì S3 + CloudFront thường rẻ hơn nuôi một máy EC2 suốt ngày. Con số cụ thể còn tuỳ lượng truy cập và dung lượng.' if vi else
                'For reading only, S3 + CloudFront can cost less than always-on EC2. It depends on traffic and storage.')
    if topic == 'price' and choice == 'static':
        return ('Trang chỉ để xem nên dùng Amazon S3 và CloudFront, không phải nuôi server chạy suốt ngày. Bạn trả theo số lượt xem, dữ liệu gửi cho người xem và dung lượng file. Chưa có báo giá chính xác.' if vi else
                'For a read-only site, Amazon S3 with CloudFront avoids an always-on server. You pay for visits, data sent to visitors and storage. There is no verified estimate yet.')
    if topic == 'price' and not done:
        drivers = {
            'web_server': ('cỡ máy, giờ chạy, ổ đĩa và traffic', 'instance size, hours, disk and traffic'),
            'isolated_ec2': ('cỡ máy, giờ chạy và ổ đĩa', 'instance size, hours and disk'),
            'restricted': ('xác thực nhân viên, lưu trữ và traffic', 'staff authentication, storage and traffic'),
            'dynamic': ('lượt gọi API, database và traffic', 'API requests, database usage and traffic'),
        }.get(choice, ('dung lượng, lượt đọc và traffic', 'storage, requests and traffic'))
        return (f'Tiền mỗi tháng của {name} tuỳ vào {drivers[0]}. Mình chưa có con số chính xác để báo bạn.' if vi else
                f'{name} — monthly cost depends on {drivers[1]}. No verified estimate yet.')
    if topic == 'access':
        if choice == 'private_s3':
            private = observed.get('s3.private')
            prefix = ('Người lạ không vào được. ' if vi else 'This design blocks public access. ') if private else ''
            return prefix + ('Chỉ tài khoản AWS bạn cấp quyền mới mở được file.' if vi else
                             'With private S3, only authorized accounts can read files.')
        if choice == 'restricted':
            return ('Chỉ nhân viên đã đăng nhập và được cấp quyền mới nên xem được trang.' if vi else
                    'Only authorized staff should be able to view the site after signing in.')
        if choice == 'isolated_ec2':
            return 'Không ai vào được từ Internet, máy EC2 này nằm tách riêng.' if vi else 'Isolated EC2 has no Internet ingress.'
        if choice == 'static':
            return ('Ai cũng có thể xem trang qua Amazon CloudFront. Khách không mở trực tiếp được kho file.' if vi else
                    'Anyone can view the site through Amazon CloudFront. Visitors cannot open the bucket directly.')
        if choice == 'web_server':
            return 'Ai có địa chỉ cũng mở được trang, vì mẫu EC2 này cho truy cập HTTP công khai.' if vi else 'The EC2 template allows public HTTP access.'
        return ('Mình cần biết những ai được vào, rồi mới đặt quyền khi đăng nhập được.' if vi else
                'Define authorized groups and check permissions at sign-in.')
    if topic == 'capability':
        return (f'Mình giải thích được thiết kế {name}, kiểm tra Terraform và chỉ bạn cách sửa. Riêng việc chạy lên AWS thì bạn tự làm nhé.' if vi else
                f'I can explain the {name} design, check Terraform and guide edits. I cannot deploy to AWS.')
    if topic == 'possible':
        if choice and not CATALOG[choice][0]:
            return (f'{name} làm được. Mình tư vấn được, còn viết code cho mẫu này thì mình chưa làm được.' if vi else
                    f'{name} is possible. I can advise but cannot generate this template yet.')
        supported = name if choice else 'S3, VPC, EC2'
        return (f'Mình thiết kế, viết và kiểm tra Terraform được cho {supported}. Riêng việc chạy lên AWS thì bạn tự làm nhé.' if vi else
                f'I can design, generate and check Terraform for {supported}. I cannot deploy to AWS.')
    if topic == 'safe':
        checks = run.get('checks') or []
        passed = sum(c.get('status') == 'PASS' for c in checks)
        prefix = (f'{passed}/{len(checks)} ' + ('kiểm tra đạt. ' if vi else 'checks passed. ')) if checks else ''
        if choice == 'private_s3':
            return prefix + ('Kiểm tra chặn truy cập công khai, quyền đọc IAM và mã hóa S3.' if vi else
                             'Check S3 public access blocking, IAM read permissions and encryption.')
        if choice == 'static':
            return ('Người xem chỉ vào được trang, không vào được kho chứa file gốc. Kết nối được mã hoá (HTTPS).' if vi else
                    'Visitors can view the site but cannot open the bucket directly. HTTPS encrypts the connection.')
        return name + ' — ' + prefix + ('Mình chưa dám nói là an toàn. Bạn nên xem lại ba thứ: ai có quyền vào, dữ liệu đã mã hoá chưa và có bản backup không.' if vi else
                         'Safety is not guaranteed. Verify least privilege, encryption and backups.')
    if topic == 'next':
        if done:
            return 'Bạn xem qua phần Kiểm tra, ổn rồi thì tải code Terraform về.' if vi else 'Review the checks, then download Terraform.'
        if choice == 'static':
            return ('Bạn bấm Tạo code để xem sơ đồ và kết quả kiểm tra. Yên tâm, chưa có gì được tạo trên AWS.' if vi else
                    'Choose Create the code to review the diagram and checks. Nothing has been created on AWS.')
        if choice and CATALOG[choice][0]:
            return (f'Bạn chọn nốt cấu hình {name}, rồi mình kiểm tra Terraform cho.' if vi else
                    f'Complete the {name} settings to check Terraform.')
        if not choice:
            return 'Bạn kể mình nghe khách vào trang để làm gì nhé.' if vi else 'Describe what visitors need to do.'
        return (f'Với {name}, việc đầu tiên là chốt ai được dùng và được làm gì.' if vi else
                f'For {name}, identify user groups and access permissions first.')
    if topic == 'region':
        return ('Region là nơi AWS đặt máy của bạn. Cứ chọn chỗ gần khách nhất, trừ khi luật yêu cầu giữ dữ liệu ở một nước nhất định.' if vi else
                'An AWS Region is where resources are hosted. Choose one near your users that meets data residency rules.')
    if topic == 'cdn':
        return ('CloudFront giữ bản sao của trang ở gần người xem, nhờ vậy trang mở nhanh hơn.' if vi else
                'CloudFront caches files near visitors to reduce loading time.')
    if topic == 'version':
        if done and not spec.get('s3'):
            return ('Thiết kế này không có bucket S3 nên không bật versioning được.' if vi else
                    'This design has no S3 bucket for versioning.')
        return ('S3 versioning giữ lại các bản cũ, lỡ xoá hay ghi đè nhầm thì bạn vẫn lấy lại được.' if vi else
                'S3 versioning keeps older copies so you can recover overwritten or deleted files.')
    if topic == 'server':
        return ('EC2 là server để chạy phần mềm của bạn. Nếu khách chỉ vào xem thì bạn không cần tới nó.' if vi else
                'EC2 is a server for running application code. Read-only pages do not require EC2.')
    if topic == 'storage':
        return ('Amazon S3 là chỗ cất file, và bạn quyết định ai được đọc.' if vi else
                'Amazon S3 stores objects such as files and lets you restrict read access.')


def respond(state):
    """Only override routing for decisions covered by the local catalog."""

    record = state['steps']
    context = state['context']
    analysis = state['analysis'] or {}
    brief = state['brief']
    vi = brief['language'] == 'vi'
    run = context.get('run') or {}
    prior = state['previous_brief'].get('intake', {})
    pending = context.get('pending_question') or prior.get('readiness', {}).get('question')
    clean = normal(state['text'])
    choice = record['choice']['id']
    kind = record['turn']['kind']

    def reply(text, code='CONTEXT'):
        if record['removed']:
            text = ('Đã bỏ ' if vi else 'Removed ') + record['removed'] + '. ' + text
        return Decision('advise', text, source='policy', diagnostic=code)

    if (analysis.get('scope', 'in_scope') != 'in_scope' or context.get('attachments')
            or re.search(r'\b(resource|module|terraform|provider)\s+["{]', clean)):
        return
    if record['blocked'] or record['outside']:
        return reply('Mình chỉ giúp thiết kế AWS và viết Terraform thôi, không chạy lệnh được bạn nhé.' if vi else
                     'I can help with AWS and Terraform design. I cannot execute commands.')
    data = record.get('survey')
    if data and kind not in ('asks_question', 'confirms', 'small_talk'):
        if data.get('next'):
            return reply(survey.notice(data, vi) or ('Mình ghi nhận rồi.' if vi else 'Got it.'), 'SURVEY')
        if choice in ('private_s3', 'web_server', 'static') and not brief.get('unsupported'):
            return Decision('generate', task_request=survey.request(record), diagnostic='SURVEY_READY')
        if choice == 'dynamic':
            region = REGIONS.get(data.get('region'), '')
            if region:
                region = f'Mình đề xuất đặt ở {region}.' if vi else f'I suggest {region}.'
            detail = (f"Phần {record['need']['label']} thì mình chưa viết code được. "
                      "Mình giúp bạn lên kế hoạch trước nhé: bạn cần lưu những dữ liệu gì?" if vi else
                      f"There is no template for {record['need']['label']} yet. Start by listing the data you need to save.")
            return reply(' '.join(filter(None, [region, detail, survey.notice(data, vi)])), 'DESIGN_ONLY')
    if kind == 'rejects':
        return reply('Bạn muốn thay đổi phần nào?' if vi else 'Which part should change?')
    if record['edit']:
        return reply('Xem trước thay đổi.' if vi else 'Preview the change.', 'REVIEW_EDIT')
    if record['ambiguous']:
        labels = [o['label'] for o in (pending or {}).get('options', [])] or [o['label'] for o in record['options']]
        return reply(('Bạn muốn chọn ' if vi else 'Do you mean ') + ', '.join(labels[:5]) + '?')
    if kind == 'small_talk' and not analysis:
        return reply('Chào bạn! Bạn muốn dựng gì trên AWS, cứ kể mình nghe.' if vi else 'I can help with your AWS design.')
    if kind == 'asks_question':
        if ('ec2' in clean and 'ecs' in clean) or ('t3.micro' in clean and 't3.small' in clean):
            return
        if record['topic'] == 'price' and run.get('status') == 'SUCCEEDED' and choice != 'static':
            return Decision('cost')
        if (pending or prior or run or record['topic'] in ('version', 'cdn', 'region', 'capability', 'possible', 'price')) and (text := answer(record, run, vi)):
            return reply(text)
        if pending and not analysis and not record['topic'] and 't3.' not in clean:
            if 'difference' in clean or 'khac nhau' in clean:
                labels = [o['label'] for o in pending.get('options', [])]
                if labels:
                    return reply(' · '.join(labels[:4]))
            return reply(clarify(state['text'], vi))
        if not analysis and prior and not record['topic'] and not run:
            return reply(clarify(state['text'], vi))
        return
    if record['turn']['reference'] and record['turn']['reference'] != 'static':
        fact = next((f for f in record['facts'] if f['id'] == record['turn']['reference']), None)
        if fact:
            return reply(('Mình vẫn nhớ yêu cầu của bạn: ' if vi else 'I kept your request ') + fact['quote'][:130])
    if run.get('status') == 'SUCCEEDED' and kind == 'changes_choice' and regions_in(clean):
        return reply('Xem trước thay đổi.' if vi else 'Preview the change.', 'REVIEW_EDIT')
    if choice == 'restricted':
        return reply('Trang nội bộ thì cần có đăng nhập để chặn người ngoài. Phần này mình chưa viết code được.' if vi else
                     'A staff-only site needs sign-in and group access controls. I cannot generate private websites yet.', 'DESIGN_ONLY')
    if not analysis and pending and re.search(r'\b(noi bo|internal only|staff only)\b', clean):
        return reply('Ok, mình vẫn để chỉ người nội bộ vào được.' if vi else 'I kept access internal.')
    if brief.get('unsupported') and set(brief['unsupported']) != {'Static website hosting'}:
        return
    if record['site'] and choice is None:
        if pending and pending.get('id') == 'website_need':
            return reply('Bạn kể mình nghe một việc khách sẽ làm trên trang được không?' if vi else
                         'Can you describe one thing a visitor needs to do?', 'VISITOR_NEED')
        if not prior and not analysis and re.search(r'node\.js app|\bapi\b', clean):
            return
        return reply(visitor_question(vi)['prompt'], 'VISITOR_NEED')
    if choice == 'dynamic' and kind == 'adds_detail' and regions_in(clean):
        location = REGIONS[regions_in(clean)[0]]
        return reply((f'Ok, mình đặt ở {location} cho thiết kế ' if vi else f'I recorded {location} for ') +
                     record['choice']['label'] + '.', 'DESIGN_ONLY')
    if choice == 'static' and not run and (not pending or pending.get('id') == 'website_need' or kind == 'changes_choice'):
        known = {f['name']: f['quote'] for f in record['facts'] if 'replaced_by' not in f}
        request = known.get('goal', '') if kind == 'confirms' else state['text']
        # Keep earlier settings when the latest message does not mention them.
        if not regions_in(request):
            request += ' ' + ' '.join(regions_in(known.get('region', ''))[:1])
        if 'versioning' in known and 'versioning' not in normal(request):
            request += ' ' + known['versioning']
        return Decision('generate', task_request='Create a static website. ' + request, diagnostic='DIRECT_SERVICE')
    if choice == 'dynamic' and record['site'] and not CATALOG[choice][0]:
        if kind == 'confirms':
            return reply('Theo mình, bạn cần ba phần: đăng nhập, một API kiểm tra quyền và một database riêng. Mình chưa viết code trọn bộ này được.' if vi else
                         'Plan sign-in, an API that checks permissions and a private database. I cannot generate the full design yet.')
        admin = (' và trang quản trị' if vi else ' and admin page') if re.search('quan tri|admin', clean) else ''
        label = ('WordPress + ' if 'wordpress' in clean else '') + record['need']['label'] + admin
        if 'traffic' in record['need']['constraints'] and re.search(r'\d+', clean):
            return reply('Mình ghi lại rồi. Để tính API chịu nổi không, mình cần biết lúc đông nhất có bao nhiêu người dùng cùng lúc.' if vi else
                         'I recorded the audience size. Measure concurrent usage to size the API.')
        return reply((f'Để làm {label}, bạn cần một database lưu dữ liệu khách và một chương trình xử lý (API). Mình chưa viết được code cho phần này, nhưng mình giúp bạn lên kế hoạch được.' if vi else
                      f'For {label}, plan an API, authorization and database. I can help design these but cannot generate them together yet.'), 'DESIGN_ONLY')
    if choice == 'static' and CATALOG[choice][0] and state['spec']['generation_requested']:
        return Decision('generate', task_request=state['spec']['request'])
    if record['site'] and choice == 'web_server' and not analysis and (
            (pending or {}).get('id') == 'website_need' or record['insists'] or
            not run and 'read_only' in record['need']['ids']):
        needs = set(record['need']['ids'])
        activities = ', '.join(NEEDS[k][2] for k in NEEDS if k in needs & DYNAMIC)
        application = activities or ('Read-only pages' if 'read_only' in needs else '')
        request = 'Create an EC2 website server. '
        if application:
            request += 'Application: ' + application + '. '
        request += state['text'] + ' ' + ' '.join(brief.get('regions', []))
        return Decision('generate', task_request=request, diagnostic='EXPLICIT_SERVER')


def previous_reply(messages):
    last = next((m for m in reversed(messages) if m['role'] == 'assistant'), {})
    return last.get('text') or last.get('question', {}).get('prompt', '')


def engine_reply(record, reply, messages, vi):
    # Apply the same checks to catalog questions returned after intake.
    card = reply.get('question')
    if card:
        prompt = card['prompt']
        if record.get('insists'):
            advice = ('Nếu chỉ xem, S3 + CloudFront ít phải bảo trì hơn. ' if vi else
                      'For read-only pages, S3 + CloudFront needs less maintenance. ')
            if set(record['need']['ids']) & DYNAMIC:
                advice = ('Phần cài ứng dụng và xử lý dữ liệu thì bạn vẫn phải tự làm. ' if vi else
                          'You still need to install the application and data layer. ')
            prompt = ('Mình sẽ dùng EC2 theo yêu cầu. ' if vi else 'I’ll use EC2 as requested. ') + advice + prompt
        if prompt == previous_reply(messages):
            latest = messages[-1].get('text', '')
            if default_command(latest):
                prompt = ('Câu này mình không chọn thay bạn được. ' if vi else 'This field has no default. ') + prompt
            else:
                prompt = clarify(latest, vi) + ' ' + prompt
        reply = {**reply, 'question': {**card, 'prompt': prompt}}
    record['gap'] = card['id'] if card else None
    return {**reply, 'why': summary(record)}


def summary(record):
    return {'need': record['need']['label'], **record['choice']}


def checks(record, decision, previous=''):
    text = normal(decision.response or '')
    choice = record['choice']['id']
    selected = next((o for o in record['options'] if o['id'] == choice), None)
    generating = decision.action in ('generate', 'answer')
    known = record['need']['constraints']
    task = normal(decision.task_request or '')
    regions = regions_in(task)
    contradicts = (generating and (record['denied'] and (choice == 'web_server' or 'ec2' in task and choice != 'static')
                   or 'region' in known and regions and not set(regions_in(known['region'])).intersection(regions)))
    unsupported_claim = re.search(r'(?:i can|magi can|co the) (?:generate|create|tao|sinh).{0,50}(?:rds|database|lambda)', text)
    repeated = record['gap'] == 'website_need' and choice or (
        'region' in known and re.search(r'which (?:aws )?region|chon (?:khu vuc|region) nao', text))
    return dict(
        distinct_reply=not text or text.strip() != normal(previous).strip(),
        answers_last=bool(text.strip() or decision.action != 'advise') and
            not (generating and record['turn']['kind'] == 'asks_question') and
            (record['understood'] or decision.diagnostic != 'DESIGN_ONLY'),
        consistent=not contradicts,
        catalog=not (unsupported_claim or generating and selected and not selected['supported']),
        new_question=not repeated,
        evidence=not re.search(r'\$\s*\d|\d+\s*(?:usd|vnd)|(?:usd|vnd)\s*\d|i (?:have )?deployed|da trien khai tren aws|(?:is|are) running (?:in|on) aws|your aws account has', text))


def clarify(text, vi):
    subject = text[:90]
    return (f'Mình chưa rõ “{subject}” liên quan đến phần nào. Bạn nói rõ hơn được không?' if vi else
            f'I’m unsure which part “{subject}” refers to. Could you clarify?')


def check(state):
    record = state['steps']
    previous = previous_reply(state['messages'])
    if state['decision'].diagnostic == 'SURVEY':
        # Each survey prompt is rendered from its own question ID.
        previous = ''
    result = checks(record, state['decision'], previous)
    if not all(result.values()):
        repaired = respond(state)
        if not repaired or not all(checks(record, repaired, previous).values()):
            vi = state['brief']['language'] == 'vi'
            message = clarify(state['text'], vi)
            if normal(message) == normal(previous):
                message = visitor_question(vi)['prompt'] if record['site'] and not record['choice']['id'] else (
                    'Bạn muốn thay đổi phần nào của thiết kế?' if vi else 'Which part of the design should change?')
            repaired = Decision('advise', message, source='fallback')
        state['decision'] = repaired
        state['readiness'].update(branch='respond', status='RESPOND', blocking_questions=[])
        state['readiness'].pop('question', None)
        record['gap'] = None
        record['repair'] = [k for k,v in result.items() if not v]
        result = checks(record, repaired, previous)
    record['check'] = result
