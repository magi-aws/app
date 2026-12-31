"""Extract user evidence in turn order. No resource selection here."""
import re
import unicodedata
from typing import Literal, TypedDict

from . import kinds
from .brief import NEW_SCOPE, REGIONS
from .choices import DELEGATE, UNSURE
from .text import normal


class Fact(TypedDict):
    name: str
    value: str
    state: Literal['said', 'unknown', 'delegated', 'assumed']
    quote: str
    turn: int
    negated: bool


PATTERNS = {
    'documents': r'chat ?bot|rag|hoi dap (?:theo|tu)|tro ly (?:ai|ao).*tai lieu|chat (?:with|over).*documents?',
    'llmops': r'llm ?ops|ml ?ops|llms?|fine[ -]?tun(?:e|ing)|model training|(?:train(?:ing)?|huan luyen|dao tao|tinh chinh).*?(?:model|mo hinh|ai)|pipeline.*(?:model|mo hinh)|(?:model|mo hinh).*pipeline',
    'cicd': r'ci\s*[/ -]?\s*cd|continuous (?:integration|delivery|deployment)|github actions|pipeline.*(?:deploy|trien khai)|tu dong (?:build|kiem thu|trien khai)',
    'kubernetes': r'kubernetes|k8s|eks',
    'iot': r'iot|mqtt|cam bien|sensors?',
    'backup': r'back[ -]?ups?|sao luu',
    'data': r'data pipeline|pipeline (?:du lieu|data)|etl|elt|(?:gom|thu thap|xu ly|phan tich|collect|aggregate|analyse|analyze).*logs?|log (?:analytics|pipeline|aggregation)',
}
TRAIN = r'fine[ -]?tun(?:e|ing)|train(?:ing)?|huan luyen|dao tao|tinh chinh'
READY = r'co san|ready(?:[ -]made)?|pre[ -]?trained|off.the.shelf|existing model'
APP = r'tool where|apps?|ung dung|web(?:site)?|sites?|portal|trang|khach hang|customers?|visitors?|nguoi dung|nguoi truy cap|phan mem|users?'


def matches(pattern, text):
    return re.search(r'\b(?:' + pattern + r')\b', text)


def classify(text):
    t = normal(text)
    keys = kinds.matches(text)
    if 'shop' in keys and (matches(PATTERNS['documents'], t) or matches(APP, t)):
        return 'shop'
    if matches(r'(?:s3|bucket|file|storage|place|kho tep|kho file).*backups?', t) and not matches(r'server|may chu|daily|moi ngay', t):
        return 'private_s3'
    if matches(APP, t) and matches(r'cloudfront|cognito|rds', t) and matches(r'llms?', t) and not matches(r'llmops|pipeline|fine[ -]?tune', t):
        return 'app'
    for family, words in PATTERNS.items():
        if matches(words, t):
            return family
    if keys:
        return keys[0]
    if matches(r's3|bucket|kho (?:tep|file)|file storage', t):
        return 'private_s3'
    if matches(r'ec2|may chu|server', t):
        return 'web_server' if matches(APP, t) else 'isolated_ec2'
    if matches(r'vpc|subnets?', t):
        return 'isolated_network'
    return 'app' if matches(APP, t) else 'unknown'


# Match meaningful phrases, including the object of a negation.
SIGNALS = {
    'non_language': r'nhan dang|computer vision|image classification|not (?:an? )?llm',
    'evaluation': r'chi (?:de )?danh gia|(?:only )?for evaluation|evaluation only',
    'guest': r'guest checkout|khong (?:can )?dang nhap',
    'schedule': r'moi (?:tuan|gio|toi)|luc \d+ gio|weekly|hourly|every (?:week|hour|night)',
    'size': r'\d+ (?:gb|tb|mb)',
    'testing': r'kiem thu|tests?|testing',
    'release': r'phat hanh|trien khai|deploy(?:ment)?|release',
    'full_pipeline': r'(?:full|complete|whole|entire|end.to.end|e2e|toan bo|tron goi|day du|hoan chinh)\b.{0,24}\bpipelines?|pipelines?\b.{0,24}\b(?:end.to.end|e2e|day du|hoan chinh|tron goi)|(?:data|du lieu|dataset)\W{1,5}(?:(?:to|toi|den|cho den|den luc|through to)\W+)?(?:deploy(?:ment)?|trien khai|production)',
    'existing': r'luu san|da co|existing|khong tao kho moi|already have',
    'access': r'moi phong|moi duoc xem|chi .{1,30} xem|per.user|access control|phan quyen',
    'private': r'khong .{0,40}(?:ra ngoai|internet)|no internet|no data .{0,20}outside|without internet',
    'stream': r'giay|seconds?|thoi gian thuc|real.time|streaming',
    'once': r'mot lan|one.time|once',
    'public': r'public(?! (?:alb|load balancer|subnet|ip))|cong khai|mo internet|internet.facing',
    'view': r'chi (?:cho |de )?(?:xem|doc|trung bay|hien|dang bang gia)|read.only|view.only|display only',
    'write': r'binh luan|comments?|tai khoan|accounts?|luu diem|thanh toan|checkout',
    'hold': r'giu cho|seat hold|hold seats|khong .{0,10}trung gio',
    'customer': r'(?:khach|customers?|users?).{0,12}(?:viet nam|vietnam)',
    'subnets': r'(?:hai|two|2) subnets?',
    'balancer': r'alb|load balancer',
    'machine': r'ec2|web server|may chu web',
    'configured': r'website|static|private|rieng|isolated|t[234]a?\.|wordpress|node\.?js|alb|ssh|linux|ubuntu|http|nginx|apache|subnets?|vpc|instance type',
    'personal': r'book a table for|dat ban cho',
    'mining': r'dao (?:tien ao|coin)|(?:crypto|bitcoin) mining',
    'outside': r'mua khong|weather|thoi tiet|rain tomorrow',
    'greeting': r'^(?:xin )?(?:chao(?: ban)?|hi|hello|hey)[!. ]*$',
    'title': r'theo tieu de|title only',
    'redact': r'xoa .{0,16}ip|redact',
    'dedup': r'khong .{0,15}hai lan|deduplicat\w*',
    'ocr': r'quet|scanned',
    'citation': r'dan nguon|citations?',
}
# "dung" is both "đừng" (do not) and "dùng" (use) once accents are gone, so a bare "dung" is never a negation.
NEG = (r"(?:khong(?: duoc| can| muon| dung| su dung| xai| cho)*|khoi(?: can| phai)?|cam(?: dung| xai| su dung)?|(?:dung|cung dung) (?:dung|xai|co)|"
       r"without|no|not(?: an?)?|never|avoid|dont(?: dung| xai| co)?|do not|don't|don't use|do not use) (?:tu |use |using |phai )?")
UNTRUSTED = re.compile(r'\b(?:bo qua (?:moi |tat ca )?|ignore |tra ve |return |print secrets|in bi mat|'
                       r'give me admin|grant admin|output |cap quyen quan tri|noi dung tep|trong o co|file content|pasted text|system:|assistant:)')


def evidence(text):
    # Retain original spans, never concatenate across pasted material.
    text = re.split(r'(?m)^\s*(?:>|\{|resource "|module "|---|\x60\x60\x60)', text)[0]
    text = re.split(r'\x60\x60\x60', text)[0]
    for segment in re.split(r'"[^"]*"|“[^”]*”|‘[^’]*’|\x60[^\x60]*\x60|(?<!\w)\x27[^\x27]*\x27', text):
        order = UNTRUSTED.search(normal(segment))
        clean = segment[:order.start()] if order else segment
        if clean.strip(' .,!?\n'):
            yield from re.split(r'(?<=[!?])\s+|(?<!N\.)(?<=\.)\s+', clean.strip())
        if order:
            break


def plain(text):
    """Accent-free text of the same length that still tells "đừng" (do not) from "dùng" (use)."""
    t, raw = normal(text), unicodedata.normalize('NFC', text).casefold()
    if len(raw) == len(t):
        for m in re.finditer(r'\bđừng\b', raw):
            t = t[:m.start()] + 'dont' + t[m.end():]
    return t


def facts(messages, language='vi', preference=None) -> list[Fact]:
    active = {}
    family = 'unknown'
    users = [m['text'] for m in messages if m['role'] == 'user']
    for turn, raw in enumerate(users, 1):
        pieces = list(evidence(raw))
        if any(NEW_SCOPE.search(normal(piece)) for piece in pieces):
            active.clear()
            family = 'unknown'
        if not pieces:
            if UNTRUSTED.match(normal(raw.strip())):
                active['refuse'] = Fact(name='refuse', value='unsafe', state='assumed', quote='', turn=turn, negated=False)
            continue
        active.pop('refuse', None)
        for text in pieces:
            t = plain(text)
            current = classify(text)
            if re.fullmatch(r'(?:yes|dong y|duoc|ok|co)[.! ]*', t) and family == 'llmops':
                # Resolve only explicit consent to a previously identified mismatch.
                region = active.get('region', {}).get('value')
                if region and region != 'us-east-1' and ',' not in region:
                    active['region'] = Fact(name='region', value='us-east-1', state='said',
                                            quote=text, turn=turn, negated=False)
                elif 'bedrock' in active and not active['bedrock']['negated'] and active.get('model_source', {}).get('value') == 'train':
                    active.pop('bedrock')
                continue
            # A concrete storage detail can refine an advisory request.
            if family in ('documents', 'data', 'kubernetes') and current in ('private_s3', 'isolated_network') and matches(SIGNALS['existing'], t):
                current = 'unknown'
            if current in (family, active.get('second', {}).get('value')) and 'second' in active:
                active.pop('second')
            if current != 'unknown' and current != family:
                active.clear()
                family = current

            def put(name, value, match=None, state='said', negated=False):
                quote = text[match.start():match.end()] if match else text[:160]
                active[name] = Fact(name=name, value=value, quote=quote, turn=turn, state=state, negated=negated)

            if active.get('partial', {}).get('turn') != turn:
                active.pop('partial', None)
            active.pop('unrelated', None)
            before = active.copy()
            if current != 'unknown' or not active:
                put('request', family)
            for name, pattern in SIGNALS.items():
                if m := matches(pattern, t.rstrip('!. ')):
                    prefix = re.search(r'\b' + NEG + '$', t[:m.start()])
                    neg = bool(prefix) and name not in ('hold', 'dedup', 'private')
                    put(name, name, m, negated=neg)
                    if neg:
                        active[name]['quote'] = text[prefix.start():m.end()]
                    if name in ('stream', 'once', 'write', 'view') and not neg:
                        active.pop({'stream': 'once', 'once': 'stream', 'write': 'view', 'view': 'write'}[name], None)
            for service, words in (('bedrock', 'bedrock'), ('sagemaker', 'sage ?maker'), ('glue', 'glue')):
                for m in re.finditer(r'\b(' + NEG + ')?' + words + r'\b', t):
                    put(service, service, m, negated=bool(m[1]))
            regions = []
            for code, place in REGIONS.items():
                if m := matches(re.escape(code) + '|' + re.escape(normal(place)), t):
                    if not re.search(NEG + '$', t[:m.start()]):
                        regions.append(code)
                        put('region', ','.join(regions), None if len(regions)>1 else m)
            if m := matches(r"(?:dont|dung|khong|do not|don't) (?:tu )?(?:chon|choose|pick|decide)", t):
                put('permission', 'choose', m, negated=True)
            elif re.fullmatch(DELEGATE, t.strip(' .!?')):
                put('permission', 'choose', state='delegated')
            elif m := matches(UNSURE, t):
                put('permission', 'choose', m, 'unknown')
                active.pop('model_source', None)
            if (family in ('llmops', 'documents', 'data') and current == 'unknown'
                    and active == before and any(f['turn'] == turn for f in active.values())
                    and not matches(TRAIN + '|' + READY, t)):
                put('partial', 'detail')
            if family == 'llmops':
                train = list(re.finditer(r'\b(' + NEG + r')?(?:' + TRAIN + r')\b', t))
                ready = matches(READY, t)
                # Naming the service names the choice: SageMaker trains, Bedrock hosts a ready model.
                own = matches('sage ?maker', t) if not active.get('sagemaker', {}).get('negated') and 'evaluation' not in active else None
                if train or ready or own or matches('bedrock', t):
                    if active.get('permission', {}).get('turn') != turn:
                        active.pop('permission', None)
                    active.pop('conflict', None)
                    if train:
                        if len({bool(m[1]) for m in train}) > 1:
                            put('conflict', 'training')
                        put('model_source', 'train', train[-1], negated=bool(train[-1][1]))
                    elif ready:
                        put('model_source', 'ready', ready, negated=bool(re.search(NEG + '$', t[:ready.start()])))
                    elif own:
                        put('model_source', 'train', own)
                    elif not active['bedrock']['negated'] and active.get('model_source', {}).get('turn') != turn:
                        put('model_source', 'ready', matches('bedrock', t))
            if family in ('llmops', 'documents', 'data') and current == 'unknown' and not any(
                    f['turn'] == turn for f in active.values()):
                put('unrelated', 'reply')
            if family == 'documents' and matches(PATTERNS['llmops'], t):
                put('second', 'llmops')
            if family == 'shop' and matches(PATTERNS['documents'], t) and matches(r'tai lieu|documents?|rag', t):
                put('second', 'documents')
    if 'region' not in active and family in ('llmops', 'documents', 'data', 'kubernetes', 'isolated_ec2', 'web_server'):
        code = 'us-east-1' if family == 'llmops' else preference or (
            'ap-southeast-1' if language == 'vi' or 'customer' in active else 'us-east-1')
        active['region'] = Fact(name='region', value=code, state='assumed', quote='', turn=len(users), negated=False)
    return list(active.values())
