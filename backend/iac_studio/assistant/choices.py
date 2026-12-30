"""Choices for checked fields before a run exists (including remote engines)."""

import re

from .text import normal

# Mirrored in the engine's choices.py; both sides must accept the same phrases.
# Whole-message match on normalized text: a question or a named value never counts as delegation.
UNSURE = (r"(?:(?:minh|toi|em) )?(?:(?:khong|ko|k|hong|chua) (?:biet|ro|ranh)(?: (?:nua|lam|luon|gi))*"
          r"|i (?:do not|don't|dont) know|(?:i'm |im |i am )?not sure|no idea)")
DELEGATE = (r"(?:thoi )?(?:ban|app|he thong) (?:cu |tu )*(?:chon|quyet dinh)(?: (?:giup|ho|dai|dum|minh|toi|em|di|nha|nhe))*"
            r"|(?:thoi )?chon (?:giup|ho|dai|dum)(?: (?:minh|toi|em|di|nha|nhe))*"
            r"|(?:sao|cai nao|gi|the nao) cung (?:duoc|ok)(?: (?:het|nha|nhe))*"
            r"|tuy(?: (?:ban|app|he thong))?(?: (?:nha|nhe))?"
            r"|(?:you (?:decide|choose|pick)|choose for me|pick (?:one )?for me|up to you|whatever|any(?: is fine)?)"
            r"|(?:dung |use )?(?:mac dinh|(?:the )?default)")
CHOOSE = re.compile(rf"(?:{UNSURE})(?:[ ,.]+(?:{DELEGATE}))?|{DELEGATE}")
REST = re.compile(r"(?:dung )?mac dinh cho (?:tat ca |cac )?(?:phan|cau) con lai(?: (?:di|nha|nhe))?|(?:use )?(?:the )?defaults? for (?:the rest|everything else)")


def default_command(text):
    value = normal(text).strip(' .!?')
    if REST.fullmatch(value):
        return 'rest'
    if CHOOSE.fullmatch(value):
        return 'one'


def intake_question(readiness, prompt, vi):
    field = next((c['field'] for c in readiness['checks'] if c['status'] != 'VALID'), None)
    if not field:
        return None
    if field in ('image', 'port'):
        return dict(id='website_' + field, options=[], prompt=prompt, reason='')
    cards = {
        'region': [('Singapore', 'Singapore (ap-southeast-1)', 'Gần khách ở Việt Nam.' if vi else 'Starting point near Southeast Asian visitors.'),
                   ('Tokyo', 'Tokyo (ap-northeast-1)', 'Gần khách ở Nhật.' if vi else 'For visitors in Japan.'),
                   ('Frankfurt', 'Frankfurt (eu-central-1)', 'Gần khách ở châu Âu.' if vi else 'For visitors in Europe.')],
        'application': [('Chưa rõ' if vi else 'Still deciding', 'Chưa rõ' if vi else 'Still deciding',
                         'Chọn ứng dụng sau.' if vi else 'Choose the app later.'),
                        ('WordPress', 'Blog (WordPress)', 'Nếu bạn dùng WordPress.' if vi else 'If you use WordPress.')],
        'size': [('t3.micro', 'Dưới khoảng 100 người mỗi ngày' if vi else 'Under about 100 people daily', 'Web ít khách.' if vi else 'For light traffic.'),
                 ('t3.small', 'Vài trăm đến vài nghìn' if vi else 'Hundreds to a few thousand', 'Cần thêm bộ nhớ.' if vi else 'For more memory.'),
                 ('t3.medium', 'Nhiều hơn hoặc tăng đột biến' if vi else 'More or sudden peaks', 'Ứng dụng nặng.' if vi else 'For demanding apps.')],
        'delivery': [('Chuẩn bị máy chủ' if vi else 'Prepare server', 'Cài web sau' if vi else 'Install later',
                      'Máy chủ HTTP công khai.' if vi else 'Prepare a public HTTP server.'),
                     ('Docker', 'Đã đóng gói để chạy' if vi else 'Already packaged to run',
                      'Khi đã có gói công khai.' if vi else 'If you have a public image.')],
    }
    topic = ('website_' if readiness['checked_profile'] == 'web_server' else '') + field
    options = [dict(value=value, label=label, description=description) for value, label, description in cards[field]]
    if all(c['status'] != 'INVALID' for c in readiness['checks']):
        # A fallback is used only on explicit delegation. Facts never receive a badge.
        fallback = {'application': 'Chưa rõ' if vi else 'Still deciding', 'region': 'Singapore',
                    'size': 't3.micro', 'delivery': 'Chuẩn bị máy chủ' if vi else 'Prepare server'}
        for option in options:
            if option['value'] == fallback[field]:
                option['fallback'] = True
    return dict(id=topic, options=options, prompt=prompt, reason='')


def visitor_question(vi):
    labels = (['Chỉ xem', 'Gửi biểu mẫu liên hệ', 'Đăng nhập', 'Đặt hàng', 'Lưu dữ liệu'] if vi else
              ['Only read', 'Submit a contact form', 'Sign in', 'Place orders', 'Save data'])
    prompt = ('Khách sẽ làm gì trên trang của bạn?' if vi else
              'What will visitors do — only read, send a contact form, sign in, buy or save data?')
    return dict(id='website_need', prompt=prompt, reason='',
                options=[dict(value=label, label=label) for label in labels])
