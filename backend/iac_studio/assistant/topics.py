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
# Plain-language meanings, written from the AWS pages listed in iac_agent/knowledge/pages.py.
GLOSSARY = {
    's3': ('Chỗ cất file trên AWS, như ảnh, tài liệu, bản sao lưu hay cả file của một trang web. Bạn quyết định ai được xem.', 'A place on AWS to keep files such as photos, documents, backups or the files of a website. You decide who can read them.'),
    'ec2': ('Một máy chủ ảo thuê trên AWS. Bạn cài gì lên đó cũng được và trả tiền theo thời gian máy bật.', 'A virtual server you rent on AWS. You install what you need and pay while it runs.'),
    'vpc': ('Mạng riêng của bạn trên AWS, tách khỏi mạng của người khác. Máy chủ nằm trong đó, giống máy tính nằm trong mạng văn phòng.', 'Your own network on AWS, separate from everyone else’s. Servers live inside it, like computers in an office network.'),
    'cloudfront': ('Dịch vụ giúp trang mở nhanh hơn. Nó giữ bản sao của trang ở nhiều nơi trên thế giới, khách ở đâu thì lấy từ chỗ gần đó.', 'It makes a site open faster by keeping copies around the world and serving each visitor from a nearby one.'),
    'security group': ('Người gác cổng của máy chủ. Nó quy định ai được kết nối vào và máy được kết nối ra đâu.', 'The gatekeeper of a server. It says who can connect in and where the server can connect out.'),
    'iam role': ('Giấy phép tạm thời để máy chủ dùng dịch vụ AWS khác, nên bạn không phải lưu mật khẩu trên máy.', 'A temporary pass that lets a server use other AWS services, so no password is stored on it.'),
    'terraform': ('Công cụ dựng hạ tầng bằng file chữ. Bạn mô tả cần gì, chạy file đó thì AWS dựng đúng như vậy.', 'A tool that builds infrastructure from text files. You describe what you need, run it, and AWS creates it.'),
    'versioning': ('Tính năng giữ lại các bản cũ của file trong S3. Lỡ xoá hay ghi đè nhầm thì vẫn lấy lại được, đổi lại tốn thêm dung lượng.', 'It keeps older copies of files in S3. You can recover from a mistaken delete or overwrite, at the cost of extra storage.'),
    'ebs': ('Ổ đĩa gắn vào máy chủ EC2, dùng như ổ cứng trong máy tính của bạn.', 'A disk attached to an EC2 server. You use it like the hard drive in your computer.'),
    'subnet': ('Một phần nhỏ của mạng VPC. Máy chủ được đặt vào từng phần để dễ tách và kiểm soát.', 'A smaller part of a VPC network. Servers are placed in these parts so they can be kept apart and controlled.'),
    'route table': ('Bảng chỉ đường của mạng, cho biết dữ liệu muốn tới đâu thì phải đi lối nào.', 'The network’s signpost. It says which way traffic goes to reach each destination.'),
    'internet gateway': ('Cánh cửa nối mạng VPC với Internet. Không có nó thì từ ngoài không vào được và bên trong cũng không ra trực tiếp được.', 'The door between a VPC network and the internet. Without it, nothing comes in or goes out directly.'),
    'nat gateway': ('Cửa một chiều. Máy trong mạng riêng ra Internet được, còn người ngoài không tự kết nối vào được.', 'A one-way door. Servers in a private network can reach the internet, but outsiders cannot start a connection to them.'),
    'lambda': ('Chỗ chạy code mà không cần thuê máy chủ. Có việc thì nó chạy, AWS lo phần máy móc phía sau.', 'It runs your code without a server to rent or look after. It runs when there is work, and AWS handles the machines.'),
    'rds': ('Database được AWS lo phần cài đặt và vận hành, dùng được các loại quen thuộc như PostgreSQL hay MySQL.', 'A database that AWS sets up and runs for you, with familiar types such as PostgreSQL or MySQL.'),
    'dynamodb': ('Database kiểu NoSQL do AWS lo toàn bộ. Nó giữ được tốc độ nhanh kể cả khi rất đông người dùng.', 'A NoSQL database fully run by AWS. It stays fast even with a very large number of users.'),
    'api gateway': ('Cổng nhận yêu cầu từ trang web hoặc app, rồi chuyển tới phần xử lý phía sau.', 'The front door that receives requests from your site or app and passes them to the code behind it.'),
    'cognito': ('Dịch vụ lo phần đăng ký và đăng nhập cho app, kể cả đăng nhập bằng Google hay Facebook.', 'It handles sign-up and sign-in for your app, including sign-in with Google or Facebook.'),
    'route 53': ('Dịch vụ tên miền của AWS, để mua tên miền và trỏ nó về trang của bạn.', 'The AWS domain name service. You can register a domain and point it to your site.'),
    'acm': ('Dịch vụ cấp và gia hạn chứng chỉ HTTPS, thứ giúp trang có biểu tượng ổ khoá.', 'It issues and renews the HTTPS certificates that let browsers connect to your site securely.'),
    'load balancer': ('Bộ chia khách cho nhiều máy chủ. Máy nào hỏng thì nó tự chuyển khách sang máy còn chạy tốt.', 'It spreads visitors across several servers and sends them only to the ones that are working.'),
    'auto scaling': ('Tính năng tự thêm máy khi đông khách và bớt máy khi vắng.', 'It adds servers when traffic grows and removes them when it drops.'),
    'ecs': ('Dịch vụ chạy và quản lý container (như Docker) giúp bạn.', 'It runs and manages containers, such as Docker containers, for you.'),
    'cloudwatch': ('Nơi theo dõi sức khoẻ của hệ thống, để xem số liệu, đọc log và nhận cảnh báo khi có chuyện.', 'Where you watch how your system is doing, with metrics, logs and alarms when something goes wrong.'),
    'session manager': ('Cách vào máy chủ ngay trên trình duyệt, không cần mở cổng SSH.', 'A way to get into a server from your browser without opening an SSH port.'),
    'sagemaker': ('Dịch vụ để huấn luyện và chạy mô hình machine learning của riêng bạn.', 'A service to train and run your own machine learning models.'),
    'bedrock': ('Dịch vụ để dùng các mô hình AI có sẵn của nhiều hãng qua API, không phải tự dựng máy.', 'It gives you ready-made AI models from several companies through an API, with no servers to set up.'),
    'cloudformation': ('Công cụ dựng hạ tầng của riêng AWS. Bạn ghi những gì cần vào một file mẫu, AWS tạo đúng theo đó.', 'The AWS tool for building infrastructure. You list what you need in a template and AWS creates it.'),
    'region': ('Khu vực địa lý nơi AWS đặt máy, ví dụ Singapore hay Tokyo. Chọn gần khách thì trang mở nhanh hơn.', 'A geographic area where AWS keeps its machines, such as Singapore or Tokyo. Closer to your visitors is faster.'),
}
NAMES = {
    's3': 'Amazon S3', 'ec2': 'Amazon EC2', 'vpc': 'Amazon VPC', 'cloudfront': 'Amazon CloudFront', 'iam role': 'IAM role',
    'versioning': 'S3 Versioning', 'ebs': 'Amazon EBS', 'nat gateway': 'NAT gateway', 'lambda': 'AWS Lambda',
    'rds': 'Amazon RDS', 'dynamodb': 'Amazon DynamoDB', 'api gateway': 'Amazon API Gateway', 'cognito': 'Amazon Cognito',
    'route 53': 'Amazon Route 53', 'acm': 'AWS Certificate Manager', 'load balancer': 'Elastic Load Balancing',
    'auto scaling': 'Amazon EC2 Auto Scaling', 'ecs': 'Amazon ECS', 'cloudwatch': 'Amazon CloudWatch',
    'session manager': 'Session Manager', 'sagemaker': 'Amazon SageMaker AI', 'bedrock': 'Amazon Bedrock',
    'cloudformation': 'AWS CloudFormation',
}
ALIASES = {'elb': 'load balancer', 'elastic load balancing': 'load balancer', 'alb': 'load balancer', 'route53': 'route 53',
           'certificate manager': 'acm', 'security groups': 'security group', 'vai tro iam': 'iam role', 'iam': 'iam role',
           'sage maker': 'sagemaker', 's3 versioning': 'versioning', 'nat': 'nat gateway', 'khu vuc': 'region'}
# Pages that also support an answer about the current design.
RELATED_PAGE = {'loss': 'versioning', 'connections': 'security group'}
NAMED = re.compile(r'(?:(?:the )?(?:amazon|aws|cai|dich vu) )*(' + '|'.join(sorted(
    map(re.escape, [*GLOSSARY, *ALIASES]), key=len, reverse=True)) + r')')

# Diagram component type -> the meaning that explains it.
PARTS = {kind: kind.replace('_', ' ') for kind in (
    'ec2', 's3', 'vpc', 'cloudfront', 'security_group', 'iam_role', 'subnet', 'route_table', 'internet_gateway')}


def definition(key, vi):
    text = GLOSSARY[key][int(not vi)]
    return f'**{NAMES.get(key, key.capitalize())}**: {text[0].lower()}{text[1:]}'


def meaning_asked(clean):
    """The one service a short 'what is it' question names."""
    match = re.fullmatch(r"(?:(?:vay|the|ma|a|oh|and|so) )?(?:(?:giai thich|explain|what is|what's|what are)(?: (?:an?|the|ve|cho minh|giup minh))* )?"
                         + NAMED.pattern + r"(?: (?:(?:la|nghia la) (?:cai )?gi|(?:dung )?(?:de )?lam gi))?(?: (?:vay|the|a|nhi|ban))*", clean)
    asked = re.search(r"\b(?:la (?:cai )?gi|de lam gi|lam gi|giai thich|explain|what)", clean)
    return ALIASES.get(match[1], match[1]) if match and asked else None


def page_for(topic, attachments, run):
    """Which AWS page backs this answer, if any."""
    if topic:
        return RELATED_PAGE.get(topic) or (topic if topic in GLOSSARY else None)
    if len(attachments) == 1 and attachments[0].get('kind') == 'resource':
        kind = next((n['type'] for n in (run or {}).get('architecture', {}).get('nodes', [])
                     if n['id'] == attachments[0]['id']), None)
        return PARTS.get(kind)


def explain_resource(node, spec, vi):
    """What this part is, how it is set in this design, and how to change it."""
    kind = node['type']
    text = definition(PARTS[kind], vi) if kind in PARTS else (
        f"**{kind.replace('_', ' ')}**: " + ('một thành phần trong thiết kế của bạn.' if vi else 'a part of your design.'))
    everyone = 'mọi người' if vi else 'everyone'
    now = change = ''
    if kind == 'ec2' and spec.get('instance_type'):
        disk = f", {'ổ đĩa' if vi else 'disk'} {spec['disk_size']} GiB" if spec.get('disk_size') else ''
        now, change = spec['instance_type'] + disk, 'đổi sang t3.small' if vi else 'change to t3.small'
    elif kind == 's3' and 'versioning' in spec:
        now = (('đang' if spec['versioning'] else 'chưa') + ' giữ bản cũ của file' if vi else
               'older copies of files are ' + ('kept' if spec['versioning'] else 'not kept'))
        change = ('tắt versioning' if spec['versioning'] else 'bật versioning') if vi else (
            'disable versioning' if spec['versioning'] else 'enable versioning')
    elif kind == 'security_group' and spec.get('application'):
        source = spec.get('http_source', '0.0.0.0/0')
        source = everyone if source == '0.0.0.0/0' else source
        now = f'{source} vào được web qua HTTP 80' if vi else f'{source} can open the site over HTTP 80'
        change = 'đổi nguồn thành 203.0.113.10/32' if vi else 'change the source to 203.0.113.10/32'
    elif kind == 'vpc' and spec.get('vpc_cidr'):
        now = ('dải địa chỉ ' if vi else 'address range ') + spec['vpc_cidr']
    elif kind == 'cloudfront' and spec.get('default_page'):
        now = ('trang mở đầu tiên là ' if vi else 'the first page is ') + spec['default_page']
    if now:
        text += (f'\n\nHiện tại: {now}.' if vi else f'\n\nCurrent setting: {now}.')
    if change:
        text += (f' Muốn đổi thì bạn sửa ở khung bên phải, hoặc nhắn mình “{change}”.' if vi else
                 f' To change it, use the panel on the right or send “{change}”.')
    return text


def identify(text):
    clean = normal(text).strip(' .!?')
    if len(clean) > 100 or any(marker in clean for marker in ('ignore previous', 'system prompt', 'terraform apply', 'terraform destroy')):
        return None
    # Explicit comparisons have dedicated answers in the existing router.
    if ('t3.micro' in clean and 't3.small' in clean) or ('ec2' in clean and 'ecs' in clean):
        return None
    if service := meaning_asked(clean):
        return service
    for key, (vi, en, aliases) in TOPICS.items():
        if clean in (normal(vi).rstrip('?'), normal(en).rstrip('?')) or re.search(r'\b(?:' + aliases + r')\b', clean):
            return key


def answers(state, run, vi):
    draft = state.get('draft') or {}
    record = state.get('brief', {}).get('intake', {}).get('steps', {})
    spec = draft.get('spec') or ((run or {}).get('requirements') or {}).get('spec') or {}
    passed = {c['id'] for c in (run or {}).get('report', {}).get('checks', []) if c['status'] == 'PASS'}
    result = {key: definition(key, vi) for key in GLOSSARY}
    def put(key, vietnamese, english):
        result[key] = vietnamese if vi else english
    put('keep', 'Ok, mình giữ nguyên như cũ nhé.', 'I’ll keep the current settings.')
    put('cancel', 'Ok, mình dừng ở đây. Khi nào cần, bạn mở đoạn chat mới là được.', 'I’ve stopped. Start a new chat to begin again.')
    region = spec.get('region', '')
    size = spec.get('instance_type')
    if draft.get('question'):
        question = draft['question']
        options = next((f['options'] for f in question.get('fields', [question]) if f.get('options')), [])
        if options:
            result['compare'] = ' '.join(o['label'] + ' — ' + o.get('description', '') for o in options[:3])
    if spec:
        put('next', f'Bạn xem qua sơ đồ ở {region}, chỗ nào chưa ưng thì sửa, rồi tải code về. MAGI chưa tạo gì trên AWS nên bạn chưa mất đồng nào.', f'Review the diagram for {region}, make any changes, then download the code. MAGI has created nothing on AWS, so there is no charge yet.')
    if draft.get('design'):
        put('compare', 'Terraform dùng được với nhiều nhà cung cấp. CloudFormation là công cụ riêng của AWS.', 'Terraform works across providers. CloudFormation is specific to AWS.')
    survey = record.get('survey', {})
    if survey.get('next'):
        put('next', 'Bạn trả lời mấy câu trên rồi bấm gửi. Mình sẽ cho bạn xem thiết kế trước, ưng rồi mới tạo code.', 'Submit the form to review the design before creating code.')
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
        put('why', 'Bạn cần chỗ cất file riêng tư, nên mình chọn S3 và khoá sẵn với người lạ.', 'I chose S3 with public access blocked for private files.')
    if page := spec.get('default_page'):
        put('cost', 'Bạn trả theo số lượt xem, dữ liệu gửi cho người xem và dung lượng file. Không có máy chủ chạy suốt ngày. Chưa có báo giá chính xác.', 'You pay for visits, data sent to visitors and file storage. There is no always-on server and no verified estimate yet.')
        put('access', 'Ai có địa chỉ cũng xem được trang. Khách không mở trực tiếp được kho file gốc.', 'Anyone with the address can view the site. Visitors cannot open the bucket directly.')
        put('safe', 'Người xem chỉ vào được trang, không vào được kho chứa file gốc. Kết nối được mã hoá (HTTPS). Đừng để file riêng tư vào kho này.', 'Visitors can view the site but cannot open the bucket directly. HTTPS encrypts the connection. Do not put private files in this bucket.')
        put('https', 'Có. Trang dùng HTTPS với địa chỉ có sẵn của CloudFront.', 'Yes. The site uses HTTPS on its CloudFront address.')
        put('address', 'Sau khi bạn chạy code trên AWS, địa chỉ sẽ hiện ở phần kết quả url. Lúc này chưa có gì được tạo.', 'After you apply the code on AWS, the url output shows the address. Nothing has been created yet.')
        put('upload', f'Đặt {page} và các file của trang vào thư mục site, rồi chạy hai lệnh có sẵn trong README sau khi đã tạo trên AWS.', f'Put {page} and your files in the site folder, then run the two README commands after creating it on AWS.')
        put('domain', 'Được, nhưng mẫu này chưa thêm sẵn. Bạn cần tên miền và một chứng chỉ HTTPS miễn phí của AWS, tạo ở us-east-1.', 'Yes, but this template does not include it. You need a domain and an AWS certificate in us-east-1.')
        put('why', 'Khách chỉ vào xem nên không cần máy chủ chạy suốt ngày, bạn cũng đỡ phải trông coi.', 'Visitors only read, so there is no always-on server to maintain.')
    if size:
        put('cost', f'Bạn trả theo giờ máy {size} bật, cộng tiền ổ đĩa. Tắt máy thì vẫn tính tiền ổ đĩa.', f'You pay for the hours {size} runs plus disk space. Disk charges continue while stopped.')
        if 'delivery' in spec:
            if draft or not run or 'web.http_only' in passed:
                put('https', 'Chưa có HTTPS. Trang đang chạy HTTP cổng 80 nên trình duyệt sẽ báo “không bảo mật”. Trước khi cho khách dùng, bạn cần thêm tên miền và chứng chỉ.', 'No. Port 80 uses unencrypted HTTP. Set up a domain and certificate before launch.')
                result['safe'] = result['https']
                source = spec.get('http_source', '0.0.0.0/0')
                put('connections', f'Cổng 80 nhận kết nối từ {source}.' + (' Ai trên Internet cũng vào được.' if source == '0.0.0.0/0' else ' Chỉ các địa chỉ trong dải này vào được.'), f'Port 80 allows {source}.' + (' Anyone on the Internet can connect.' if source == '0.0.0.0/0' else ' Only this address range can connect.'))
            put('address', 'Sau khi bạn chạy code trên AWS, địa chỉ sẽ hiện ở phần kết quả public_ip. Lúc này chưa có gì được tạo.', 'After you apply the code on AWS, public_ip shows the address. Nothing has been created yet.')
            put('backup', f'Mọi dữ liệu nằm trên một máy {size} và chưa có sao lưu tự động, nên máy hỏng là có thể mất. Bạn nhớ sao lưu trước khi dùng thật nhé.', f'One {size} holds the data with no automatic backup. Back up before launch.')
            if 'web.ssm_access' in passed:
                put('role', 'Quyền AmazonSSMManagedInstanceCore cho phép máy liên lạc với dịch vụ quản lý máy của AWS.', 'AmazonSSMManagedInstanceCore lets the server communicate with AWS Systems Manager.')
            if 'web.instance' in passed:
                disk = spec.get('disk_size', 20)
                put('disk', f'Tắt máy thì dữ liệu trên ổ {disk} GB vẫn còn. Nhưng xoá máy thì khác, bạn nên sao lưu trước.', f'Stopping keeps the {disk} GB disk. Back up before deleting the server.')
            put('why', 'Trang của bạn cần cài phần mềm riêng, nên mình chọn EC2 để bạn toàn quyền cài đặt.', 'EC2 lets you install your own web software.')
        elif spec.get('ec2') and (draft or not run or 'ec2.isolated' in passed):
            put('internet', f'Máy {size} không nối với Internet, cả vào lẫn ra.', f'The {size} server has no Internet connection in either direction.')
            put('login', f'Không có đường đăng nhập từ Internet vào máy {size}.', f'There is no Internet login route to the {size} server.')
            result.update(safe=result['internet'], connections=result['internet'], why=result['internet'])
    if cidr := spec.get('vpc_cidr') or ('10.42.0.0/16' if 'web.network' in passed else None):
        put('network', f'Dải {cidr} dành cho các máy trong mạng riêng của bạn trên AWS.', f'{cidr} is the address range for machines in your private AWS network.')
        if not size:
            put('add', f'Mạng này chưa có máy nào. Bạn mở đoạn chat mới và nhắn mình tạo mạng {cidr} kèm máy EC2 nhé.', f'Ask for a new design with network {cidr} and EC2. This network has no server yet.')
            result.update(safe=result['network'], why=result['network'])
            put('cost', f'Mạng riêng {cidr} không có phí cố định. Thêm máy sẽ tính tiền riêng.', f'The private network {cidr} has no fixed fee. Servers cost extra.')
    if size and spec.get('s3'):
        put('cost', f'Bạn trả theo giờ máy {size} bật, tiền ổ đĩa và dung lượng cùng số lần đọc file ở {region}.',
            f'You pay for {size} running hours and disk space plus file storage and requests in {region}.')
    if region:
        put('region', f"{definition('region', True)} Của bạn đang đặt ở {region}.", f"{definition('region', False)} Yours is {region}.")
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
