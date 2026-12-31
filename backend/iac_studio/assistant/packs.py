"""Offline wording and priors. Packs never select a template."""
import math
import re
from .text import normal
from . import weights

# Goal, nouns, example, probability of a read-only visit.
PACKS = {
    'food': ('site', 'tiem banh|quan ca phe|nha hang|quan an|bakery|cafe|restaurant', ('Xem menu', 'Browse the menu'), .55),
    'store': ('app', 'shop online|cua hang online|online store|online shop', ('Đặt hàng', 'Place orders'), .1),
    'page': ('site', 'cong ty|ho so ca nhan|portfolio|company page', ('Xem dự án', 'View projects'), .85),
    'booking': ('app', 'phong kham|dat san|booking service|clinic', ('Đặt lịch', 'Book a visit'), .1),
    'class': ('site', 'lop hoc|truong hoc|school|classroom', ('Xem lịch học', 'See class times'), .5),
    'team': ('app', 'cong cu noi bo|internal tool|team tool', ('Đăng nhập', 'Sign in'), .05),
    'archive': ('files', 'kho luu file|luu anh|sao luu file|backup file|file archive|file backup', ('Ảnh gốc', 'Original photos'), .5),
    'developer': ('server', '(?:may chu|server) rieng|dev server|developer server', ('Máy thử nghiệm', 'Test server'), .5),
    'neutral': (None, '', ('Xem thông tin', 'Read information'), .5),
}


def identify(text):
    for key, (goal, pattern, _, _) in PACKS.items():
        if pattern and (hit := re.search(r'\b(?:' + pattern + r')\b', normal(text))):
            return key, goal, text[hit.start():hit.end()]
    return 'neutral', None, ''


PROMPTS = {
    'access': ('Ai cần mở các file này?', 'Who needs to open these files?'),
    'region': ('Người dùng của bạn chủ yếu ở đâu?', 'Where are most of your users?'),
    'recovery': ('Lỡ xoá hoặc ghi đè nhầm, bạn có cần lấy lại file cũ không?', 'Do you need to recover deleted or overwritten files?'),
    'traffic': ('Lúc đông nhất, khoảng bao nhiêu người dùng cùng lúc?', 'How many people will use the server at the same time during peak hours?'),
    'visitors': ('Khách vào trang sẽ làm gì?', 'What will visitors do?'),
}
ACTIVITIES = {
    'food': ('Khách của {noun} sẽ làm gì?', 'What will customers do on your {noun} site?', 'read_only'),
    'store': ('Khách của {noun} sẽ làm gì?', 'What will shoppers do in your {noun}?', 'orders'),
    'class': ('Học viên sẽ làm gì trên trang của {noun}?', 'What will students do on the {noun} site?', 'registration'),
    'booking': ('Khách sẽ làm gì khi vào trang đặt lịch?', 'What will customers do on the booking page?', 'orders'),
    'team': ('Đồng nghiệp sẽ dùng công cụ này để làm gì?', 'What will your team do with this tool?', 'registration'),
    'page': ('Khách vào xem {noun} sẽ làm gì?', 'What will visitors do on your {noun}?', 'read_only'),
}


def questions(missing, conversation, pack, reword=None, *, vi=False, noun='', files=False):
    """Independent settings partition the remaining product by their value."""
    from .forms import OPTIONS
    p = PACKS[pack][3]
    rows = []
    for field in missing:
        ids = list(OPTIONS[field])
        prompt = PROMPTS[field][int(not vi)]
        example = ''
        if field == 'visitors' and pack in ACTIVITIES and noun:
            activity = ACTIVITIES[pack]
            prompt = activity[int(not vi)].format(noun=noun)
            ids.insert(0, ids.pop(ids.index(activity[2])))
            example = PACKS[pack][2][int(not vi)]
        elif field == 'region' and files:
            prompt = 'Bạn và mọi người mở file chủ yếu từ đâu?' if vi else 'Where will people open the files most often?'
        elif field == 'recovery' and not files:
            prompt = 'Bạn có cần khôi phục dữ liệu nếu máy hỏng không?' if vi else 'Do you need to recover data after a server failure?'
        probabilities = ([p, 1-p] if field == 'visitors' else [1/len(ids)] * len(ids))
        parts = dict(gain=-sum(x * math.log2(x) for x in probabilities),
                     required=weights.REQUIRED if field in ('region', 'visitors') else 0,
                     security=weights.SECURITY if field in ('access', 'recovery', 'visitors') else 0,
                     effort=-weights.EFFORT if field == 'visitors' else 0)
        rows.append(dict(field=field, ids=ids, prompt=prompt, example=example, parts=parts))
    rows.sort(key=lambda row: -sum(row['parts'].values()))
    if reword:
        try:
            proposed = reword(missing, conversation, pack)
            if (type(proposed) is list and sorted(x['field'] for x in proposed) == sorted(missing)
                    and all(set(x) == {'field', 'prompt', 'ids'} and type(x['prompt']) is str
                            and type(x['ids']) is list and 0 < len(x['prompt'].strip()) <= 160 and sorted(x['ids']) == sorted(OPTIONS[x['field']])
                            for x in proposed)):
                scores = {x['field']: x['parts'] for x in rows}
                return [dict(x, parts=scores[x['field']]) for x in proposed]
        except Exception:
            pass
    return rows
