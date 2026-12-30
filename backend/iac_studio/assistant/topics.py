"""Questions and answers share one vocabulary in both directions."""
import re
from .text import normal
from . import weights as w

TOPICS = {
    'loss': ('Lỡ xoá file thì sao?', 'What if I delete a file?', 'lo xoa|xoa nham|recover my|delete a file|lay lai file'),
    'access': ('Ai xem được file của mình?', 'Who can see my files?', 'ai xem|ai mo duoc|who can see'),
    'https': ('Trang đã có HTTPS chưa?', 'Does the site have HTTPS?', 'https chua|have https'),
    'address': ('Mở trang bằng địa chỉ nào?', 'Where can I open the site?', 'dia chi nao|site address'),
    'backup': ('Máy hỏng thì mất gì?', 'What if the server fails?', 'may hong|server fails'),
    'login': ('Vào máy này bằng cách nào?', 'How can I reach this server?', 'vao may nay|reach this server'),
    'internet': ('Máy này có ra Internet được không?', 'Can it reach the Internet?', 'ra internet|reach the internet'),
    'network': ('Mạng này dùng để làm gì?', 'What is this network for?', 'mang nay dung|network for'),
    'add': ('Thêm máy chủ vào đây thế nào?', 'How do I add a server?', 'them may chu vao|add a server here'),
    'connections': ('Ai kết nối được vào máy?', 'Who can connect to the server?', 'ai ket noi|who can connect'),
    'upload': ('Đưa trang của mình lên thế nào?', 'How do I upload my site?', 'dua trang|tai trang len|upload my (?:site|page)|how do i upload'),
    'domain': ('Gắn tên miền riêng được không?', 'Can I use my own domain?', 'ten mien rieng|my own domain|custom domain'),
    'role': ('Role này được làm gì?', 'What can this role do?', 'role nay|this role do'),
    'disk': ('Tắt máy có mất dữ liệu không?', 'Does stopping erase the disk?', 'tat may co mat|erase the disk'),
    'next': ('Giờ mình làm gì tiếp?', 'What do I do next?', 'roi sao nua|lam gi tiep|what next|what do i do next'),
    'cost': ('Mỗi tháng tốn khoảng bao nhiêu?', 'How much per month?', 'ton khoang|ton nhieu|ton bao nhieu|ton tien|bao nhieu tien|how much|does it cost'),
    'safe': ('Có an toàn không?', 'Is it safe?', 'an toan khong|bi hack|is it safe|be hacked'),
    'why': ('Vì sao chọn cái này?', 'Why this design?', 'vi sao chon|why this design'),
    'compare': ('Khác nhau thế nào?', 'How do they differ?', 'khac nhau|difference between|how do they differ'),
    'keep': ('Thôi giữ như cũ', 'Keep it as is', 'giu nhu cu|keep it as is'),
    'cancel': ('Thôi không cần nữa', 'Cancel', 'thoi khong can nua|cancel'),
}
GLOSSARY = {
    's3': ('Kho lưu file trên mạng của AWS. Phần mềm hoặc người bạn cho phép mới lấy được file, và không có giao diện kéo thả như Google Drive.', 'Amazon S3 stores objects such as photos and documents. Only authorized people or software can retrieve them. There is no Google Drive style drag and drop.'),
    'ec2': ('Một máy tính thuê trên mạng. Bạn tự cài phần mềm và trả tiền theo thời gian máy bật.', 'A rented computer. You install software and pay while it runs.'),
    'vpc': ('Mạng riêng của bạn trên AWS, giống mạng nội bộ trong văn phòng.', 'A private network on AWS, like an office network.'),
    'cloudfront': ('Dịch vụ giúp trang mở nhanh hơn, bằng cách đặt bản sao ở gần người xem.', 'It makes pages load faster by keeping copies near visitors.'),
    'security group': ('Danh sách cho phép ai được kết nối vào máy.', 'Rules for who can connect to the server.'),
    'iam role': ('Giấy phép cho máy chủ dùng dịch vụ AWS khác mà không cần lưu mật khẩu.', 'Permission for the server to use AWS services without storing a password.'),
    'terraform': ('File mô tả hạ tầng bằng chữ. Chạy file này thì AWS dựng đúng như mô tả.', 'A file describing infrastructure. Applying it builds those resources on AWS.'),
}


def identify(text):
    clean = normal(text).strip(' .!?')
    if len(clean) > 100 or any(marker in clean for marker in ('ignore previous', 'system prompt', 'terraform apply', 'terraform destroy')):
        return None
    # Explicit comparisons have dedicated answers in the existing router.
    if ('t3.micro' in clean and 't3.small' in clean) or ('ec2' in clean and 'ecs' in clean):
        return None
    if 'la gi' in clean or clean.startswith('what is'):
        if 'region' in clean:
            return 'region'
        if service := next((key for key in GLOSSARY if key in clean), None):
            return service
    for key, (vi, en, aliases) in TOPICS.items():
        if clean in (normal(vi).rstrip('?'), normal(en).rstrip('?')) or re.search(r'\b(?:' + aliases + r')\b', clean):
            return key


def answers(state, run, vi):
    draft = state.get('draft') or {}
    record = state.get('brief', {}).get('intake', {}).get('steps', {})
    spec = draft.get('spec') or ((run or {}).get('requirements') or {}).get('spec') or {}
    passed = {c['id'] for c in (run or {}).get('report', {}).get('checks', []) if c['status'] == 'PASS'}
    result = {k: v[int(not vi)] for k, v in GLOSSARY.items()}
    def put(key, vietnamese, english):
        result[key] = vietnamese if vi else english
    put('keep', 'Mình giữ nguyên như cũ.', 'I’ll keep the current settings.')
    put('cancel', 'Mình đã dừng. Bạn có thể bắt đầu lại bằng đoạn chat mới.', 'I’ve stopped. Start a new chat to begin again.')
    region = spec.get('region', '')
    size = spec.get('instance_type')
    if draft.get('question'):
        question = draft['question']
        options = next((f['options'] for f in question.get('fields', [question]) if f.get('options')), [])
        if options:
            result['compare'] = ' '.join(o['label'] + ' — ' + o.get('description', '') for o in options[:3])
    if spec:
        put('next', f'Xem sơ đồ ở {region}, đổi gì chưa ưng, rồi tải code về. MAGI chưa tạo gì trên AWS nên chưa tốn tiền.', f'Review the diagram for {region}, make any changes, then download the code. MAGI has created nothing on AWS, so there is no charge yet.')
    if draft.get('design'):
        put('compare', 'Terraform dùng được với nhiều nhà cung cấp. CloudFormation là công cụ riêng của AWS.', 'Terraform works across providers. CloudFormation is specific to AWS.')
    survey = record.get('survey', {})
    if survey.get('next'):
        put('next', 'Chọn các câu trả lời rồi gửi để xem thiết kế trước khi tạo code.', 'Submit the form to review the design before creating code.')
        put('compare', 'Giữ bản cũ giúp lấy lại file xoá nhầm nhưng tốn thêm dung lượng. Không giữ thì chỉ còn bản mới nhất.' if survey.get('goal') == 'files' else 'Chỉ xem thông tin thì không cần máy chủ chạy liên tục. Nhận đơn cần thêm nơi xử lý và lưu đơn.',
            'Keeping old versions allows recovery but uses more storage. Otherwise only the latest copy remains.' if survey.get('goal') == 'files' else 'Reading pages needs no always-on server. Orders need processing and storage.')
    if spec.get('s3') or survey.get('goal') == 'files' or 's3' in normal(draft.get('text', '')):
        place = f' ở {region}' if region else ''
        location = f' in {region}' if region else ''
        put('cost', f'Bạn trả theo dung lượng lưu và số lần lấy file{place}, không có phí cố định mỗi tháng. Bạn định lưu bao nhiêu GB?', f'You pay for storage and requests{location}, with no fixed monthly fee. How many GB will you store?')
        if draft or not run or 's3.private' in passed:
            put('access', 'Người lạ không xem được. Chỉ tài khoản AWS bạn cấp quyền mới mở được file.', 'Public access is blocked. Only AWS accounts you authorize can open files.')
            put('safe', 'Kho đang khoá với người lạ và file được mã hoá khi lưu. Phần còn lại là bạn chỉ nên cấp quyền cho đúng người.', 'Public access is blocked and stored files are encrypted. Grant access only to people who need it.')
        versioning = spec.get('versioning') if draft or 's3.versioning' in passed else None
        if versioning is True:
            put('loss', 'Lấy lại được, vì kho đang giữ các bản cũ.', 'You can recover files because the bucket keeps previous versions.')
        elif versioning is False:
            put('loss', 'Hiện xoá là mất luôn. Bạn có thể bật giữ bản cũ để lấy lại được, đổi lại tốn thêm chỗ lưu.', 'Deleted files are lost. Turn on versioning for recovery at the cost of extra storage.')
        put('why', 'Bạn cần lưu file riêng tư nên mình chọn S3 để chặn người lạ.', 'I chose S3 with public access blocked for private files.')
    if page := spec.get('default_page'):
        put('cost', 'Bạn trả theo số lượt xem, dữ liệu gửi cho người xem và dung lượng file. Không có máy chủ chạy suốt ngày. Chưa có báo giá chính xác.', 'You pay for visits, data sent to visitors and file storage. There is no always-on server and no verified estimate yet.')
        put('access', 'Ai có địa chỉ cũng xem được trang. Khách không mở trực tiếp được kho file gốc.', 'Anyone with the address can view the site. Visitors cannot open the bucket directly.')
        put('safe', 'Người xem chỉ vào được trang, không vào được kho chứa file gốc. Kết nối được mã hoá (HTTPS). Đừng để file riêng tư vào kho này.', 'Visitors can view the site but cannot open the bucket directly. HTTPS encrypts the connection. Do not put private files in this bucket.')
        put('https', 'Có. Trang dùng HTTPS với địa chỉ có sẵn của CloudFront.', 'Yes. The site uses HTTPS on its CloudFront address.')
        put('address', 'Sau khi bạn chạy code trên AWS, địa chỉ sẽ hiện ở phần kết quả url. Lúc này chưa có gì được tạo.', 'After you apply the code on AWS, the url output shows the address. Nothing has been created yet.')
        put('upload', f'Đặt {page} và các file của trang vào thư mục site, rồi chạy hai lệnh có sẵn trong README sau khi đã tạo trên AWS.', f'Put {page} and your files in the site folder, then run the two README commands after creating it on AWS.')
        put('domain', 'Được, nhưng mẫu này chưa thêm sẵn. Bạn cần tên miền và một chứng chỉ HTTPS miễn phí của AWS, tạo ở us-east-1.', 'Yes, but this template does not include it. You need a domain and an AWS certificate in us-east-1.')
        put('why', 'Khách chỉ xem nên không cần máy chủ chạy suốt ngày. Đỡ phải trông coi hơn.', 'Visitors only read, so there is no always-on server to maintain.')
    if size:
        put('cost', f'Bạn trả theo giờ máy {size} bật, cộng tiền ổ đĩa. Tắt máy thì vẫn tính tiền ổ đĩa.', f'You pay for the hours {size} runs plus disk space. Disk charges continue while stopped.')
        if 'delivery' in spec:
            if draft or not run or 'web.http_only' in passed:
                put('https', 'Máy chưa cấu hình HTTPS. Hiện trang dùng HTTP cổng 80, trình duyệt sẽ báo “không bảo mật”. Cần tên miền và chứng chỉ trước khi cho khách dùng.', 'No. Port 80 uses unencrypted HTTP. Set up a domain and certificate before launch.')
                result['safe'] = result['https']
                source = spec.get('http_source', '0.0.0.0/0')
                put('connections', f'Cổng 80 nhận kết nối từ {source}.' + (' Ai trên Internet cũng vào được.' if source == '0.0.0.0/0' else ' Chỉ các địa chỉ trong dải này vào được.'), f'Port 80 allows {source}.' + (' Anyone on the Internet can connect.' if source == '0.0.0.0/0' else ' Only this address range can connect.'))
            put('address', 'Sau khi bạn chạy code trên AWS, địa chỉ sẽ hiện ở phần kết quả public_ip. Lúc này chưa có gì được tạo.', 'After you apply the code on AWS, public_ip shows the address. Nothing has been created yet.')
            put('backup', f'Dữ liệu nằm trên một máy {size} duy nhất và chưa có sao lưu tự động. Nên sao lưu trước khi đưa vào dùng thật.', f'One {size} holds the data with no automatic backup. Back up before launch.')
            if 'web.ssm_access' in passed:
                put('role', 'Quyền AmazonSSMManagedInstanceCore cho phép máy liên lạc với dịch vụ quản lý máy của AWS.', 'AmazonSSMManagedInstanceCore lets the server communicate with AWS Systems Manager.')
            if 'web.instance' in passed:
                disk = spec.get('disk_size', 20)
                put('disk', f'Tắt máy vẫn giữ ổ {disk} GB. Xoá máy khác với tắt máy, nên sao lưu trước.', f'Stopping keeps the {disk} GB disk. Back up before deleting the server.')
            put('why', 'Máy EC2 cho phép bạn tự cài phần mềm cho trang web.', 'EC2 lets you install your own web software.')
        elif spec.get('ec2') and (draft or not run or 'ec2.isolated' in passed):
            put('internet', f'Máy {size} không nối với Internet, cả vào lẫn ra.', f'The {size} server has no Internet connection in either direction.')
            put('login', f'Không có đường đăng nhập từ Internet vào máy {size}.', f'There is no Internet login route to the {size} server.')
            result.update(safe=result['internet'], connections=result['internet'], why=result['internet'])
    if cidr := spec.get('vpc_cidr') or ('10.42.0.0/16' if 'web.network' in passed else None):
        put('network', f'Dải {cidr} dành cho các máy trong mạng riêng của bạn trên AWS.', f'{cidr} is the address range for machines in your private AWS network.')
        if not size:
            put('add', f'Hãy yêu cầu tạo mạng {cidr} kèm máy EC2 trong đoạn chat mới. Mạng hiện tại chưa có máy.', f'Ask for a new design with network {cidr} and EC2. This network has no server yet.')
            result.update(safe=result['network'], why=result['network'])
            put('cost', f'Mạng riêng {cidr} không có phí cố định. Thêm máy sẽ tính tiền riêng.', f'The private network {cidr} has no fixed fee. Servers cost extra.')
    if size and spec.get('s3'):
        put('cost', f'Bạn trả theo giờ máy {size} bật, tiền ổ đĩa và dung lượng cùng số lần đọc file ở {region}.',
            f'You pay for {size} running hours and disk space plus file storage and requests in {region}.')
    if region:
        put('region', f'Nơi đặt máy của AWS. Của bạn là {region}.', f'The AWS location for your resources is {region}.')
    if not size and not spec and (survey.get('goal') == 'server' or 'website' in draft.get('text', '').lower()):
        put('cost', 'Bạn trả theo giờ máy bật, cộng tiền ổ đĩa. Tắt máy thì vẫn tính tiền ổ đĩa.', 'You pay for running hours and storage. Disk charges continue when stopped.')
    return result


def suggest(state, run, vi):
    draft = state.get('draft') or {}
    ready = draft.get('design')
    intake = state.get('brief', {}).get('intake', {})
    if intake.get('readiness', {}).get('question') or intake.get('steps', {}).get('survey', {}).get('next'):
        return []
    if draft.get('question') or (not ready and (run or {}).get('status') != 'SUCCEEDED'):
        return []
    spec = draft.get('spec') or ((run or {}).get('requirements') or {}).get('spec') or {}
    replies = answers(state, run, vi)
    messages = state['messages']
    seen = {identify(m['text']) for m in messages if m['role'] == 'user'}
    seen.update(route['topic'] for route in state.get('routes', []) if 'topic' in route)
    if 'safe' in seen:
        seen.update(('https', 'internet'))
    said = {m.get('text') for m in messages if m['role'] == 'assistant'}
    last = next((normal(m.get('text', '')) for m in reversed(messages) if m['role'] == 'user'), '')
    risks = {'loss': spec.get('versioning') is False and not spec.get('default_page'), 'https': True, 'login': True}
    groups = {'chat': ['cost', 'safe'] if ready else
              ['upload', 'address', 'domain', 'next', 'cost', 'loss'] if spec.get('default_page') else
              ['loss', 'access', 'next', 'cost'] if spec.get('s3') else
              ['https', 'address', 'backup', 'next', 'cost'] if 'delivery' in spec else
              ['login', 'internet', 'next', 'cost'] if spec.get('ec2') else ['network', 'add']}
    if not ready:
        groups.update(s3=['loss', 'access', 'cost'], security_group=['connections'], iam_role=['role'],
                      ebs=['disk'], ec2=['https', 'login', 'address', 'disk', 'backup', 'cost'], vpc=['network'])
    if spec.get('default_page') and not ready:
        groups.update(cloudfront=['address', 'https', 'domain'], s3=['upload', 'loss'])
    rows = []
    for group, keys in groups.items():
        used = set()
        for key in keys:
            if key not in replies or replies[key] in used:
                continue
            used.add(replies[key])
            label = TOPICS[key][int(not vi)]
            if ready and key == 'cost' and vi:
                label = 'Tốn khoảng bao nhiêu mỗi tháng?'
            parts = dict(risk=w.RISK if risks.get(key) else 0, step=w.STEP + int(key in ('next', 'address')),
                         component=w.COMPONENT if group != 'chat' else 0,
                         recent=w.RECENT if any(word in last for word in TOPICS[key][2].split('|')) else 0,
                         seen=-w.SEEN if key in seen or replies[key] in said else 0)
            if sum(parts.values()) >= w.MINIMUM:
                rows.append(dict(id=key, group=group, label=label, parts=parts))
    ranked = sorted(rows, key=lambda row: -sum(row['parts'].values()))
    return [row for group in groups for row in [x for x in ranked if x['group'] == group][:3]]
