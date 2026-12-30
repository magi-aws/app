"""Everyday descriptions of the work people want to host."""
from typing import NamedTuple
import re

from .text import normal


class Kind(NamedTuple):
    words: str
    needs: str
    noun: tuple[str, str]
    action: tuple[str, str]
    pause: tuple[str, str]


KINDS = {
    'forum': Kind('forum|community|dien dan|cong dong|hoi dap', 'accounts data uploads',
                  ('diễn đàn', 'forum'), ('thành viên đăng nhập, đăng bài và gửi ảnh', 'members sign in, post and share photos'),
                  ('Diễn đàn lỡ sập vài tiếng thì sao?', 'Could members wait a few hours if the forum went offline?')),
    'shop': Kind('shop|online store|online shopping|e-commerce|ecommerce|ban hang|cua hang|dat hang|don hang|dat banh|bam mua|checkout|take orders|orders',
                 'accounts data', ('cửa hàng', 'shop'), ('khách đăng nhập, chọn sản phẩm rồi đặt hàng', 'customers sign in, pick items and place orders'),
                 ('Nếu khách không đặt hàng được vài tiếng thì sao?', 'Could your shop pause orders for a few hours?')),
    'booking': Kind('bookings?|appointments?|reservations?|book (?:a |an )?(?:room|table|slot)|dat cho|dat ban|dat lich|dat phong|dat hen|clinic|phong kham|tiem nail|salon|khach san|hotel|dat san',
                    'data', ('trang đặt lịch', 'booking page'), ('khách chọn giờ trống rồi để lại tên và số điện thoại', 'visitors pick a time and leave their name and phone number'),
                    ('Nếu khách không đặt lịch được vài tiếng thì sao?', 'Could bookings pause for a few hours?')),
    'page': Kind('trang cong ty|website cong ty|web cong ty|trang gioi thieu|web(?:site)? gioi thieu|company (?:page|website|site)|cafe|ca phe|quan ca phe|information site',
                 'pages', ('trang giới thiệu', 'website'), ('khách xem thông tin và địa chỉ', 'visitors read about you and find your address'),
                 ('Trang tạm đóng vài tiếng có sao không?', 'Could the page go offline for a few hours?')),
    'blog': Kind('portfolio|blog|ho so ca nhan|trang ca nhan|nhat ky', 'pages', ('trang cá nhân', 'personal site'),
                 ('khách xem bài và ảnh của bạn', 'visitors browse your work and photos'),
                 ('Bạn đọc chờ vài tiếng được không?', 'Could readers wait a few hours?')),
    'news': Kind('tin tuc|news|bao dien tu', 'pages', ('trang tin', 'news site'), ('bạn đọc xem tin mới', 'readers browse the latest stories'),
                 ('Nếu bạn đọc không xem được tin vài tiếng thì sao?', 'Could readers go a few hours without news updates?')),
    'school': Kind('school|homework|students?|truong hoc|hoc sinh|giao vien|nop bai|bai tap|lop hoc', 'accounts data uploads',
                   ('lớp học', 'classroom'), ('học sinh đăng nhập, xem bài tập rồi nộp tệp', 'students sign in, read assignments and submit files'),
                   ('Nếu học sinh không nộp bài được vài tiếng thì sao?', 'Could students wait a few hours to submit homework?')),
    'staff': Kind('(?:cong cu|phan mem|app|quan ly|ung dung|he thong) noi bo|quan ly nhan vien|cham cong|internal (?:staff )?(?:tool|app|portal)|staff (?:tool|portal|management)|employees only',
                  'accounts data', ('công cụ nội bộ', 'staff tool'), ('nhân viên đăng nhập và cập nhật công việc', 'staff sign in and update their work'),
                  ('Nhân viên có thể chờ vài tiếng để làm tiếp không?', 'Could staff wait a few hours to resume work?')),
    'sharing': Kind('(?:photo|file)s? sharing|share (?:photos|files)|chia se (?:hinh anh|anh|tep|file)', 'accounts uploads',
                    ('kho chia sẻ', 'shared folder'), ('mọi người đăng nhập rồi gửi và tải tệp', 'people sign in to share and download files'),
                    ('Nếu mọi người không mở được tệp vài tiếng thì sao?', 'Could people wait a few hours to open files?')),
    'video': Kind('video|phim truc tuyen', 'uploads jobs', ('trang video', 'video site'),
                  ('mọi người gửi video lên và chờ bản xem được', 'people upload videos and wait for playback to be ready'),
                  ('Nếu không xem được video vài tiếng thì sao?', 'Could video playback stop for a few hours?')),
    'chat': Kind('chat|nhan tin|tro chuyen|messaging', 'accounts data', ('phòng chat', 'chat room'),
                 ('mọi người đăng nhập, nhắn tin và đọc lại tin cũ', 'people sign in, send messages and read past chats'),
                 ('Nếu mọi người không nhắn được vài tiếng thì sao?', 'Could messages wait a few hours?')),
    'sender': Kind('gui (?:e?mail|thu)|nhac (?:lich|hen)|reminders?|email sender|send emails?', 'data jobs',
                   ('lịch gửi thư', 'email service'), ('bạn lên lịch để gửi thư cho từng người', 'you schedule messages for each recipient'),
                   ('Nếu thư đến muộn vài tiếng thì sao?', 'Could emails arrive a few hours late?')),
    'events': Kind('ban ve|dat ve|su kien|tickets?|events?', 'data', ('trang bán vé', 'ticket office'),
                   ('khách chọn sự kiện và đặt vé', 'guests choose an event and reserve tickets'),
                   ('Nếu khách không mua vé được vài tiếng thì sao?', 'Could ticket sales pause for a few hours?')),
    'members': Kind('members.only|paid membership|subscriptions?|hoi vien|thanh vien tra phi|dang ky tra phi|thu phi', 'accounts data',
                    ('trang hội viên', 'membership site'), ('hội viên đăng nhập để xem nội dung trả phí', 'members sign in to see paid content'),
                    ('Nếu hội viên phải chờ vài tiếng thì sao?', 'Could members wait a few hours for access?')),
    'api': Kind('api|back[ -]?end', 'data', ('API', 'API'), ('phần mềm khác gửi và đọc thông tin qua API', 'other software sends and reads records via the API'),
                ('Nếu API không trả lời vài tiếng thì sao?', 'Could the API be unavailable for a few hours?')),
}
GENERIC = Kind('', 'data', ('phần mềm', 'app'), ('mọi người nhập thông tin để xem lại sau', 'people save information for later'),
               ('Nếu mọi người phải chờ vài tiếng thì sao?', 'Could people wait a few hours while you fix a fault?'))


def matches(text):
    t = normal(text)
    keys = [key for key, row in KINDS.items() if re.search(r'\b(?:' + row.words + r')\b', t)]
    if 'booking' in keys and re.search(r'opening hours|gio mo cua|gioi thieu', t) and not re.search(r'book|dat lich|dat phong', t):
        keys.remove('booking')
    return keys


def profile(text, keys, vi):
    row = KINDS[keys[0]] if keys else GENERIC
    i = int(not vi)
    noun, action, pause = row.noun[i], row.action[i], row.pause[i]
    t = normal(text)
    for names in [('tiệm nail', 'nail salon'), ('phòng khám', 'clinic'), ('khách sạn', 'hotel'),
                  ('salon', 'salon'), ('shop', 'shop'), ('blog', 'blog'), ('portfolio', 'portfolio')]:
        if any(re.search(r'\b' + normal(name) + r'\b', t) for name in names):
            noun = names[i]
            break
    if noun in ('hotel', 'khách sạn'):
        action = 'khách chọn phòng, ngày đến và ngày đi' if vi else 'guests choose a room and their travel dates'
        pause = 'Nếu khách không đặt phòng được vài tiếng thì sao?' if vi else 'Could room reservations pause for a few hours?'
    if keys == ['page'] and re.search(r'ca phe|cafe', t):
        noun = 'trang quán cà phê' if vi else 'café page'
        action = 'khách xem menu, giờ mở cửa và địa chỉ quán' if vi else 'guests check your menu, hours and address'
    return noun, action, pause
