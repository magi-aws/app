"""Questions and answers share one vocabulary in both directions."""
import re
from .text import normal
from . import design, weights as w
from .brief import REGIONS

TOPICS = {
    'password': ('Mật khẩu RDS nằm ở đâu?', 'Where is the RDS password?', 'mat khau|password'),
    'failover': ('Nếu RDS gặp sự cố thì sao?', 'What if RDS fails?', 'rds (?:gap su co|hong|fails)|database (?:fails|hong)'),
    'loss': ('Lỡ xoá file thì sao?', 'What if I delete a file?', 'lo xoa|xoa nham|recover my|delete a file|lay lai file'),
    'access': ('Ai xem được file của mình?', 'Who can see my files?', 'ai xem|ai mo duoc|who can see'),
    'https': ('Trang đã có HTTPS chưa?', 'Does the site have HTTPS?', 'https chua|have https'),
    'address': ('Mở trang bằng địa chỉ nào?', 'Where can I open the site?', 'dia chi nao|site address'),
    'backup': ('Máy hỏng thì mất gì?', 'What if the server fails?', 'may hong|server fails'),
    'login': ('Vào máy này bằng cách nào?', 'How can I reach this server?', 'vao may nay|reach this server'),
    'internet': ('Máy này có ra Internet được không?', 'Can it reach the Internet?', 'ra internet|reach the internet'),
    'network': ('Mạng này dùng để làm gì?', 'What is this network for?', 'mang nay dung|network for'),
    'add': ('Thêm server vào đây thế nào?', 'How do I add a server?', 'them (?:may chu|server) vao|add a server here'),
    'connections': ('Ai kết nối được vào máy?', 'Who can connect to the server?', 'ai ket noi|who can connect'),
    'upload': ('Đưa trang của mình lên thế nào?', 'How do I upload my site?', 'dua trang|tai trang len|upload my (?:site|page)|how do i upload'),
    'domain': ('Gắn domain riêng được không?', 'Can I use my own domain?', '(?:ten mien|domain) rieng|my own domain|custom domain'),
    'role': ('Role này được làm gì?', 'What can this role do?', 'role nay|this role do'),
    'disk': ('Tắt máy có mất dữ liệu không?', 'Does stopping erase the disk?', 'tat may co mat|erase the disk'),
    'share': ('Muốn gửi file cho người khác thì sao?', 'How do I share one file?', 'gui file cho nguoi|share one file|share a file'),
    'update': ('Vậy cài phần mềm lên máy thế nào?', 'How do I install software on it?', 'cai phan mem len may|install software on it'),
    'run': ('Chạy code này trên AWS thế nào?', 'How do I run this code on AWS?', 'chay code nay|run this code'),
    'undo': ('Không dùng nữa thì xoá sao?', 'How do I remove it later?', 'khong dung nua thi xoa|remove it later'),
    'next': ('Giờ mình làm gì tiếp?', 'What do I do next?', 'roi sao nua|lam gi tiep|what next|what do i do next'),
    'cost': ('Mỗi tháng tốn khoảng bao nhiêu?', 'How much per month?', 'ton khoang|ton nhieu|ton bao nhieu|ton tien|bao nhieu tien|how much|does it cost'),
    'safe': ('Có an toàn không?', 'Is it safe?', 'an toan khong|bi hack|is it safe|be hacked'),
    'why': ('Vì sao chọn cái này?', 'Why this design?', 'vi sao chon|why this design'),
    'compare': ('Khác nhau thế nào?', 'How do they differ?', 'khac nhau|difference between|how do they differ'),
    'keep': ('Thôi giữ như cũ', 'Keep it as is', 'giu nhu cu|keep it as is'),
    'cancel': ('Thôi không cần nữa', 'Cancel', 'thoi khong can nua|cancel'),
}
# What people usually ask after each topic. An answered topic is never offered again.
FOLLOWS = {
    'loss': ('keep_old', 'access'), 'access': ('share', 'loss'), 'share': ('loss', 'next'),
    'cost': ('cost_more', 'cost_part', 'undo'), 'next': ('run', 'cost'), 'run': ('undo', 'address', 'upload'),
    'login': ('internet', 'update'), 'internet': ('update', 'login'), 'update': ('cost', 'next'),
    'network': ('add', 'cost'), 'add': ('cost', 'run'), 'undo': ('cost', 'run'),
    'address': ('domain', 'https'), 'upload': ('address', 'domain'), 'domain': ('https', 'run'),
    'https': ('domain', 'address'), 'backup': ('disk', 'cost'), 'disk': ('backup', 'cost'),
    's3': ('access', 'loss', 'cost'), 'ec2': ('login', 'cost'), 'versioning': ('loss', 'keep_old'),
    'vpc': ('network', 'add'), 'cloudfront': ('address', 'domain'), 'terraform': ('run', 'undo'),
}
# Buttons that act instead of asking. The text goes through the same edit and cost paths as a typed message.
ACTIONS = {
    'keep_old': ('Bật giữ bản cũ', 'Enable versioning'),
    'cost_more': ('Nếu lưu 500 GB thì bao nhiêu tiền?', 'How much for 500 GB?'),
    'cost_part': ('Chỉ bật máy 8 tiếng mỗi ngày thì bao nhiêu tiền?', 'How much for 8 hours a day?'),
}
# Plain-language meanings, written from the AWS pages listed in iac_agent/knowledge/pages.py.
GLOSSARY = {
    's3': ('Chỗ cất file trên AWS, như ảnh, tài liệu, bản backup hay cả file của một trang web. Bạn quyết định ai được xem.', 'A place on AWS to keep files such as photos, documents, backups or the files of a website. You decide who can read them.'),
    'ec2': ('Một server ảo thuê trên AWS. Bạn tự cài phần mềm phù hợp và trả tiền theo thời gian máy bật.', 'A virtual server you rent on AWS. You install what you need and pay while it runs.'),
    'vpc': ('Mạng riêng của bạn trên AWS, tách khỏi mạng của người khác. Server nằm trong đó, giống máy tính nằm trong mạng văn phòng.', 'Your own network on AWS, separate from everyone else’s. Servers live inside it, like computers in an office network.'),
    'cloudfront': ('Dịch vụ giúp trang mở nhanh hơn. Nó giữ bản sao của trang ở nhiều nơi trên thế giới, khách ở đâu thì lấy từ chỗ gần đó.', 'It makes a site open faster by keeping copies around the world and serving each visitor from a nearby one.'),
    'security group': ('Người gác cổng của server. Nó quy định ai được kết nối vào và máy được kết nối ra đâu.', 'The gatekeeper of a server. It says who can connect in and where the server can connect out.'),
    'iam role': ('Giấy phép tạm thời để server dùng dịch vụ AWS khác, nên bạn không phải lưu mật khẩu trên máy.', 'A temporary pass that lets a server use other AWS services, so no password is stored on it.'),
    'terraform': ('Công cụ dựng hạ tầng bằng file chữ. Bạn mô tả cần gì, chạy file đó thì AWS dựng đúng như vậy.', 'A tool that builds infrastructure from text files. You describe what you need, run it, and AWS creates it.'),
    'versioning': ('Tính năng giữ lại các bản cũ của file trong S3. Lỡ xoá hay ghi đè nhầm thì vẫn lấy lại được, đổi lại tốn thêm dung lượng.', 'It keeps older copies of files in S3. You can recover from a mistaken delete or overwrite, at the cost of extra storage.'),
    'ebs': ('Ổ đĩa gắn vào server EC2, dùng như ổ cứng trong máy tính của bạn.', 'A disk attached to an EC2 server. You use it like the hard drive in your computer.'),
    'subnet': ('Một phần nhỏ của mạng VPC. Server được đặt vào từng phần để dễ tách và kiểm soát.', 'A smaller part of a VPC network. Servers are placed in these parts so they can be kept apart and controlled.'),
    'route table': ('Bảng chỉ đường của mạng, cho biết dữ liệu muốn tới đâu thì phải đi lối nào.', 'The network’s signpost. It says which way traffic goes to reach each destination.'),
    'internet gateway': ('Cánh cửa nối mạng VPC với Internet. Không có nó thì từ ngoài không vào được và bên trong cũng không ra trực tiếp được.', 'The door between a VPC network and the internet. Without it, nothing comes in or goes out directly.'),
    'nat gateway': ('Cửa một chiều. Máy trong mạng riêng ra Internet được, còn người ngoài không tự kết nối vào được.', 'A one-way door. Servers in a private network can reach the internet, but outsiders cannot start a connection to them.'),
    'lambda': ('Chỗ chạy code mà không cần thuê server. Có việc thì nó chạy, AWS lo phần máy móc phía sau.', 'It runs your code without a server to rent or look after. It runs when there is work, and AWS handles the machines.'),
    'rds': ('Database được AWS lo phần cài đặt và vận hành, dùng được các loại quen thuộc như PostgreSQL hay MySQL.', 'A database that AWS sets up and runs for you, with familiar types such as PostgreSQL or MySQL.'),
    'dynamodb': ('Database kiểu NoSQL do AWS lo toàn bộ. Nó giữ được tốc độ nhanh kể cả khi rất đông người dùng.', 'A NoSQL database fully run by AWS. It stays fast even with a very large number of users.'),
    'api gateway': ('Cổng nhận yêu cầu từ trang web hoặc app, rồi chuyển tới phần xử lý phía sau.', 'The front door that receives requests from your site or app and passes them to the code behind it.'),
    'cognito': ('Dịch vụ lo phần đăng ký và đăng nhập cho app, kể cả đăng nhập bằng Google hay Facebook.', 'It handles sign-up and sign-in for your app, including sign-in with Google or Facebook.'),
    'route 53': ('Dịch vụ domain của AWS, để mua domain và trỏ nó về trang của bạn.', 'The AWS domain name service. You can register a domain and point it to your site.'),
    'acm': ('Dịch vụ cấp và gia hạn certificate HTTPS, thứ giúp trang có biểu tượng ổ khoá.', 'It issues and renews the HTTPS certificates that let browsers connect to your site securely.'),
    'load balancer': ('Bộ chia khách cho nhiều server. Máy nào hỏng thì nó tự chuyển khách sang máy còn chạy tốt.', 'It spreads visitors across several servers and sends them only to the ones that are working.'),
    'auto scaling': ('Tính năng tự thêm máy khi đông khách và bớt máy khi vắng.', 'It adds servers when traffic grows and removes them when it drops.'),
    'ecs': ('Dịch vụ chạy và quản lý container (như Docker) giúp bạn.', 'It runs and manages containers, such as Docker containers, for you.'),
    'cloudwatch': ('Nơi theo dõi sức khoẻ của hệ thống, để xem số liệu, đọc log và nhận cảnh báo khi có chuyện.', 'Where you watch how your system is doing, with metrics, logs and alarms when something goes wrong.'),
    'session manager': ('Cách vào server ngay trên trình duyệt, không cần mở port SSH.', 'A way to get into a server from your browser without opening an SSH port.'),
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


def outside(text, vi):
    clean = normal(text)
    if re.search(r'\b(weather|thoi tiet)\b', clean):
        return ('Mình không tra cứu thời tiết, nhưng có thể giúp bạn thiết kế mạng riêng trên AWS.' if vi else
                'I don’t have weather data, but I can help design a private AWS network.')
    if re.search(r'\b(?:buy (?:a )?domain|mua (?:ten mien|domain))\b', clean):
        return ('Mình không mua domain giúp bạn được, nhưng có thể kiểm tra thiết kế đã có HTTPS chưa.' if vi else
                'I cannot buy a domain for you, but I can check your design for HTTPS.')
    if (re.search(r'\b(deploy|upload|push|trien khai|cai dat|cai phan mem|install|dua)\b', clean)
            and re.search(r'\b(source(?: code)?|ma nguon|my code|my app|my website|ung dung cua (?:toi|minh)|phan mem len may|software on it|trang cua minh len|my site)\b', clean)
            or re.search(r'\b(write (?:my |a )?website|viet (?:code )?trang web)\b', clean)):
        return ('Mình chỉ lo hạ tầng, bạn tự cài ứng dụng nhé. Mình có thể chuẩn bị server trên AWS.' if vi else
                'I only handle infrastructure and cannot install your app, but I can prepare an AWS server for you.')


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
    region = REGIONS.get(spec.get('region'), spec.get('region', ''))
    size = spec.get('instance_type')
    if draft.get('question'):
        question = draft['question']
        options = next((f['options'] for f in question.get('fields', [question]) if f.get('options')), [])
        if options:
            result['compare'] = ' '.join(o['label'] + ' — ' + o.get('description', '') for o in options[:3])
    if spec:
        put('next', 'Bạn xem lại sơ đồ, muốn đổi chỗ nào thì bấm vào chỗ đó. Ưng rồi thì tải code về và chạy trên AWS. Chưa chạy thì chưa tốn đồng nào.', 'Check the diagram and select any part you want to change. When it looks right, download the code and run it on AWS. Nothing is charged before that.')
    files = (run or {}).get('files', {}) if not draft else {}
    if files.get('main.tf'):
        cfn = files.get('template.yaml')
        put('run', 'Với Terraform: cài Terraform, đăng nhập tài khoản AWS trên máy bạn, mở thư mục code rồi chạy lần lượt `terraform init`, `terraform plan`, `terraform apply`. Lệnh plan chỉ cho xem trước, tới apply AWS mới tạo và bắt đầu tính tiền.'
            + (' Với CloudFormation: mở trang CloudFormation trên AWS, chọn Create stack rồi tải file template.yaml lên.' if cfn else ''),
            'Terraform: install it, sign in to your AWS account, open the code folder, then run `terraform init`, `terraform plan` and `terraform apply`. Plan is only a preview; apply creates resources and starts charges.'
            + (' CloudFormation: open CloudFormation in AWS, choose Create stack and upload template.yaml.' if cfn else ''))
        put('undo', ('Trong thư mục code, chạy `terraform destroy` là AWS xoá hết những gì code này đã tạo.' + (' Nếu dùng CloudFormation thì xoá stack.' if cfn else '')
            + (' Kho còn file thì AWS không cho xoá, bạn tải file cần giữ về rồi dọn kho trước.' if spec.get('s3') or spec.get('default_page') else ' Dữ liệu trên máy cũng mất theo, bạn nhớ backup trước.' if size else '')),
            ('Run `terraform destroy` in the code folder to remove everything this code created.' + (' With CloudFormation, delete the stack.' if cfn else '')
            + (' AWS will not delete a bucket that still has files, so save what you need and empty it first.' if spec.get('s3') or spec.get('default_page') else ' Data on the server is removed too, so back it up first.' if size else '')))
    if draft.get('design'):
        put('compare', 'Terraform dùng được với nhiều nhà cung cấp. CloudFormation là công cụ riêng của AWS.', 'Terraform works across providers. CloudFormation is specific to AWS.')
    survey = record.get('survey', {})
    if survey.get('next'):
        put('next', 'Bạn trả lời mấy câu trên rồi bấm gửi. Mình sẽ cho bạn xem thiết kế trước, ưng rồi mới tạo code.', 'Submit the form to review the design before creating code.')
        put('compare', 'Giữ bản cũ giúp lấy lại file xoá nhầm nhưng tốn thêm dung lượng. Không giữ thì chỉ còn bản mới nhất.' if survey.get('goal') == 'files' else 'Chỉ xem thông tin thì không cần server chạy liên tục. Nhận đơn cần thêm nơi xử lý và lưu đơn.',
            'Keeping old versions allows recovery but uses more storage. Otherwise only the latest copy remains.' if survey.get('goal') == 'files' else 'Reading pages needs no always-on server. Orders need processing and storage.')
    if spec.get('s3') or survey.get('goal') == 'files' or 's3' in normal(draft.get('text', '')):
        place = f' ở {region}' if region else ''
        location = f' in {region}' if region else ''
        put('cost', f'Bạn trả theo dung lượng lưu và số lần lấy file{place}, không có phí cố định. Tạo code xong mình tính ra số tiền cụ thể cho bạn.', f'You pay for storage and requests{location}, with no fixed monthly fee. I can give you a figure once the code is ready.')
        if draft or not run or 's3.private' in passed:
            put('access', 'Chỉ tài khoản AWS của bạn và những người bạn cấp quyền. Người lạ có đường link cũng không mở được.', 'Only your AWS account and people you authorize. A stranger with the link still cannot open a file.')
            put('share', 'Bạn tạo một link tạm cho đúng file đó (AWS gọi là presigned URL) rồi gửi đi. Link tự hết hạn, nên không phải mở cả kho cho người ngoài.', 'Create a temporary link for that one file (AWS calls it a presigned URL). It expires by itself, so the bucket stays private.')
            put('safe', 'Kho đã chặn truy cập công khai và mã hoá file khi lưu. Bạn vẫn cần kiểm tra ai được cấp quyền.', 'Public access is blocked and stored files are encrypted. Grant access only to people who need it.')
        versioning = spec.get('versioning') if draft or 's3.versioning' in passed else None
        if versioning is True:
            put('loss', 'Lấy lại được. Khi bạn xoá, S3 chỉ ẩn file và vẫn giữ bản cũ, nên bạn khôi phục được. Các bản cũ cũng tính tiền lưu.', 'You can recover it. S3 only hides a deleted file and keeps the older version, which also counts as storage.')
        elif versioning is False:
            put('loss', 'Hiện giờ xoá là mất luôn, không lấy lại được. Nếu file quan trọng, bạn nên bật giữ bản cũ, đổi lại tốn thêm chỗ lưu.', 'Deleted files are lost. Turn on versioning for recovery at the cost of extra storage.')
        put('why', 'Mình chọn S3 để lưu file và chặn truy cập công khai.', 'I chose S3 with public access blocked for private files.')
    if page := spec.get('default_page'):
        put('cost', 'Bạn trả theo số lượt xem, dữ liệu gửi cho người xem và dung lượng file. Không có server chạy suốt ngày. Chưa có báo giá chính xác.', 'You pay for visits, data sent to visitors and file storage. There is no always-on server and no verified estimate yet.')
        put('access', 'Ai có địa chỉ cũng xem được trang. Khách không mở trực tiếp được kho file gốc.', 'Anyone with the address can view the site. Visitors cannot open the bucket directly.')
        put('safe', 'Người xem chỉ vào được trang, không vào được kho chứa file gốc. Kết nối được mã hoá (HTTPS). Đừng để file riêng tư vào kho này.', 'Visitors can view the site but cannot open the bucket directly. HTTPS encrypts the connection. Do not put private files in this bucket.')
        put('https', 'Có. Trang dùng HTTPS với địa chỉ có sẵn của CloudFront.', 'Yes. The site uses HTTPS on its CloudFront address.')
        put('address', 'Sau khi bạn chạy code trên AWS, địa chỉ sẽ hiện ở phần kết quả url. Lúc này chưa có gì được tạo.', 'After you apply the code on AWS, the url output shows the address. Nothing has been created yet.')
        put('upload', f'Đặt {page} và các file của trang vào thư mục site, rồi chạy hai lệnh có sẵn trong README sau khi đã tạo trên AWS.', f'Put {page} and your files in the site folder, then run the two README commands after creating it on AWS.')
        put('domain', 'Được, nhưng mẫu này chưa thêm sẵn. Bạn cần domain và một certificate HTTPS miễn phí của AWS, tạo ở Bắc Virginia (us-east-1).', 'Yes, but this template does not include it. You need a domain and an AWS certificate in N. Virginia (us-east-1).')
        put('why', 'Khách chỉ vào xem nên không cần server chạy suốt ngày, bạn cũng đỡ phải trông coi.', 'Visitors only read, so there is no always-on server to maintain.')
    if size:
        put('cost', f'Bạn trả theo giờ máy {size} bật, cộng tiền ổ đĩa. Tắt máy thì vẫn tính tiền ổ đĩa.', f'You pay for the hours {size} runs plus disk space. Disk charges continue while stopped.')
        if 'delivery' in spec:
            if draft or not run or 'web.http_only' in passed:
                put('https', 'Chưa có HTTPS. Trang đang chạy HTTP port 80 nên trình duyệt sẽ báo “không bảo mật”. Trước khi cho khách dùng, bạn cần thêm domain và certificate.', 'No. Port 80 uses unencrypted HTTP. Set up a domain and certificate before launch.')
                result['safe'] = result['https']
                source = spec.get('http_source', '0.0.0.0/0')
                put('connections', f'Port 80 nhận kết nối từ {source}.' + (' Ai trên Internet cũng vào được.' if source == '0.0.0.0/0' else ' Chỉ các địa chỉ trong dải này vào được.'), f'Port 80 allows {source}.' + (' Anyone on the Internet can connect.' if source == '0.0.0.0/0' else ' Only this address range can connect.'))
            put('address', 'Sau khi bạn chạy code trên AWS, địa chỉ sẽ hiện ở phần kết quả public_ip. Lúc này chưa có gì được tạo.', 'After you apply the code on AWS, public_ip shows the address. Nothing has been created yet.')
            put('backup', f'Mọi dữ liệu nằm trên một máy {size} và chưa có backup tự động, nên máy hỏng là có thể mất. Bạn nhớ backup trước khi dùng thật nhé.', f'One {size} holds the data with no automatic backup. Back up before launch.')
            if 'web.ssm_access' in passed:
                put('role', 'Quyền AmazonSSMManagedInstanceCore cho phép máy liên lạc với dịch vụ quản lý máy của AWS.', 'AmazonSSMManagedInstanceCore lets the server communicate with AWS Systems Manager.')
            if 'web.instance' in passed:
                disk = spec.get('disk_size', 20)
                put('disk', f'Tắt máy thì dữ liệu trên ổ {disk} GB vẫn còn. Nhưng xoá máy thì khác, bạn nên backup trước.', f'Stopping keeps the {disk} GB disk. Back up before deleting the server.')
            put('why', 'Trang của bạn cần cài phần mềm riêng, nên mình chọn EC2 để bạn toàn quyền cài đặt.', 'EC2 lets you install your own web software.')
        elif spec.get('ec2') and (draft or not run or 'ec2.isolated' in passed):
            put('internet', 'Không. Máy không ra Internet được và bên ngoài cũng không vào được. Như vậy kín hơn, nhưng máy không tự tải phần mềm hay bản cập nhật.', 'No. It cannot reach the Internet and nothing outside can reach it. That is safer, but it cannot download software or updates by itself.')
            put('login', 'Thiết kế này chưa có đường vào, vì máy không nối Internet. Cách nên dùng là Session Manager: bạn vào máy qua trang AWS, không phải mở cổng nào. Muốn vậy cần thêm một kết nối riêng tới AWS và một IAM role.', 'This design has no way in yet, because the server is not on the Internet. The usual choice is Session Manager: you connect through AWS without opening a port. It needs a private connection to AWS and an IAM role.')
            put('update', 'Có hai cách. Thêm NAT gateway để máy tự tải được mà người ngoài vẫn không vào được, nhưng tốn phí theo giờ. Hoặc chọn bản cài máy (AMI) đã có sẵn phần mềm bạn cần.', 'Two ways: add a NAT gateway so the server can download while outsiders stay out, at an hourly fee, or start from a machine image (AMI) that already has the software.')
            result.update(safe=result['internet'], connections=result['internet'], why=result['internet'])
    if cidr := spec.get('vpc_cidr') or ('10.42.0.0/16' if 'web.network' in passed else None):
        put('network', f'Đây là mạng riêng của bạn trên AWS, giống mạng nội bộ trong văn phòng. Server hay database đặt trong đó sẽ tách khỏi mạng của người khác. {cidr} là dải địa chỉ cấp cho các máy bên trong.', f'It is your own network on AWS, like an office network. Servers and databases inside it are kept apart from everyone else. {cidr} is the address range for machines inside.')
        if not size:
            put('add', f'Mạng này còn trống. Bạn mở đoạn chat mới rồi nhắn “Tạo VPC {cidr} kèm máy EC2 t3.micro”, mình sẽ làm bộ mới có sẵn server.', f'This network is empty. Open a new chat and send “Create VPC {cidr} with a t3.micro EC2 server” for a design that includes one.')
            result.update(safe=result['network'], why=result['network'])
            put('cost', 'Mạng riêng thì miễn phí. Khi bạn đặt server hay database vào thì mới tính tiền phần đó.', 'The network itself is free. You pay for servers or databases you put inside it.')
    if size and spec.get('s3'):
        put('cost', f'Bạn trả theo giờ máy {size} bật, tiền ổ đĩa và dung lượng cùng số lần đọc file ở {region}.',
            f'You pay for {size} running hours and disk space plus file storage and requests in {region}.')
    if region:
        put('region', f"{definition('region', True)} Của bạn đang đặt ở {region}.", f"{definition('region', False)} Yours is {region}.")
    if not size and not spec and (survey.get('goal') == 'server' or 'website' in draft.get('text', '').lower()):
        put('cost', 'Bạn trả theo giờ máy bật, cộng tiền ổ đĩa. Tắt máy thì vẫn tính tiền ổ đĩa.', 'You pay for running hours and storage. Disk charges continue when stopped.')
    blueprint = ((run or {}).get('requirements') or {}).get('blueprint') or {}
    resources = {r['type']: r['properties'] for r in blueprint.get('resources', [])}
    if resources:
        paid = [label for kind,label in [('ec2.instance','EC2'), ('ec2.nat_gateway','NAT gateway'),
                ('elbv2.load_balancer','Load Balancer'), ('rds.instance','RDS')] if kind in resources]
        if paid:
            names = ', '.join(paid)
            put('cost', f'{names} tính phí theo giờ. Còn có phí lưu trữ, địa chỉ IPv4 công khai và traffic tuỳ mức dùng.',
                f'{names} incur hourly charges. Storage, public IPv4 and traffic may cost extra.')
        if 'elbv2.load_balancer' in resources:
            put('https', 'Load Balancer chỉ dùng HTTP. Cần thêm certificate ACM và HTTPS trước khi gửi dữ liệu thật.',
                'The load balancer uses HTTP only. Add an ACM certificate and HTTPS before sending real data.')
        if 'ec2.instance' in resources:
            put('login', 'Máy ở mạng riêng, không mở SSH. Bạn cần cấu hình Session Manager để vào máy.',
                'The private server has no open SSH port. Configure Session Manager for access.')
            if 'ec2.nat_gateway' in resources:
                put('internet', 'Máy ra Internet qua NAT gateway. Người ngoài không thể mở kết nối ngược qua NAT.',
                    'Servers reach the internet through a NAT gateway. NAT blocks unsolicited inbound connections.')
        if db := resources.get('rds.instance'):
            put('password', 'RDS quản lý mật khẩu trong Secrets Manager. Chỉ cấp quyền đọc cho người hoặc ứng dụng cần dùng.',
                'RDS manages the password in Secrets Manager. Grant read access only where needed.')
            if db.get('multi_az'):
                put('failover', 'RDS Multi-AZ tự chuyển sang máy dự phòng. Ứng dụng cần kết nối lại.',
                    'RDS Multi-AZ switches to the standby. Your app must reconnect.')
            else:
                put('failover', 'RDS chỉ chạy ở một Availability Zone, không có máy dự phòng. Có thể phải khôi phục từ bản backup.',
                    'Single-AZ RDS has no standby. You may need to restore a backup.')
    if record.get('app') and not draft and (run or {}).get('requirements', {}).get('profile') == 'blueprint':
        put('https', 'Mẫu thử chỉ có HTTP. Trước khi nhận dữ liệu thật, thêm certificate ACM cho domain và cấu hình HTTPS trên ALB.',
            'The test template only has HTTP. Add an ACM certificate for your domain and configure HTTPS on the ALB before sending real data.')
        put('next', 'Máy riêng chưa có đường ra Internet. Chuẩn bị sẵn ứng dụng trong AMI hoặc thêm NAT để tải phần mềm.',
            'Private instances have no internet route. Package your app in an AMI or add NAT to download software.')
        if record.get('estimate'):
            result['cost'] = record['estimate']
        needs = record['app'].get('needs', [])
        if 'uploads' in needs:
            put('share', 'Giữ kho S3 riêng tư. Tạo liên kết có thời hạn cho từng tệp cần gửi.',
                'Keep S3 private. Create a presigned URL with a short expiry for each file you share.')
            put('access', 'S3 chặn truy cập công khai. Chỉ cấp quyền đọc từng tệp cho người được phép.',
                'S3 blocks public access. Grant read permission only for the specific objects each person needs.')
        if set(needs) & {'data', 'accounts'}:
            put('backup', 'RDS giữ bản backup 7 ngày. Hãy thử khôi phục vào một database riêng trước khi nhận đơn thật.',
                'RDS keeps seven days of backups. Test a restore to a separate database before taking real orders.')
        if 'domain' in record['app'].get('priorities', []):
            put('domain', 'Sau khi có certificate, trỏ domain đến ALB bằng bản ghi Alias trong Route 53.',
                'After configuring the certificate, point a Route 53 alias record at the ALB.')
        if 'update' in record['app'].get('priorities', []):
            result['update'] = result.pop('next')
    return result


def next_changes(state, run, vi):
    """For an app design, offer changes that fit it. Each label is a message the chat really understands."""
    draft, run = state.get('draft') or {}, run or {}
    done = not draft and run.get('status') == 'SUCCEEDED'
    task = draft.get('text') if draft.get('design') else run.get('text') if done else None
    match = design.APP.fullmatch(task or '')
    if not match:
        return
    low, high, extras = int(match[4]), int(match[5]), match[6]
    app = state.get('brief', {}).get('intake', {}).get('steps', {}).get('app', {})
    must = app.get('uptime') == 'must'
    pairs = []
    if low == high and low < 6:
        top = max(low + 2, 4)
        pairs.append(('scale', f'Từ {low} đến {top} server khi đông khách', f'{low} to {top} servers when busy'))
    if ' RDS' in extras and 'multi-az' not in extras:
        pairs.append(('standby', 'Thêm RDS dự phòng', 'Add a standby RDS'))
    if 'S3' not in extras:
        pairs.append(('files', 'Thêm S3 để lưu ảnh và file', 'Add S3 for photos and files'))
    if not must and low > 1:
        pairs.append(('one', 'Chỉ dùng 1 server cho rẻ', 'Use only 1 server to save money'))
    if not must and 'multi-az' in extras:
        pairs.append(('single', 'Bỏ RDS dự phòng cho rẻ', 'Remove the standby RDS to save money'))
    said = {normal(m.get('text', '')) for m in state['messages'] if m['role'] == 'user'}
    rows = [dict(id='change_' + key, group='chat', label=(en, vn)[vi], labels=dict(vi=vn, en=en), parts={})
            for key, vn, en in pairs if not {normal(vn), normal(en)} & said][:2]
    if not done:
        return rows
    replies = answers(state, run, vi)
    asked = {identify(text) for text in said} | {route['topic'] for route in state.get('routes', []) if 'topic' in route}
    for key in ('run', 'https', 'password', 'failover'):
        if key in replies and key not in asked and len([r for r in rows if r['group'] == 'chat']) < 3:
            vn, en = TOPICS[key][:2]
            rows.append(dict(id=key, group='chat', label=(en, vn)[vi], labels=dict(vi=vn, en=en), parts={}))
    return rows


def suggest(state, run, vi):
    if part := state.get('brief', {}).get('suggested_part'):
        return [dict(id='part', group='chat', label=part, parts={})]
    if (state.get('draft') or {}).get('spec', {}).get('llmops') or ((run or {}).get('requirements') or {}).get('profile') == 'llmops':
        return []
    if offer := (state.get('draft') or {}).get('offer'):
        labels = dict(vi=offer.replace('private', 'riêng').replace('Private S3', 'S3 riêng tư'),
                      en=offer.replace('S3 riêng tư', 'Private S3').replace('riêng', 'private'))
        return [dict(id='network_offer', group='chat', label=offer, labels=labels, parts={})]
    draft = state.get('draft') or {}
    if (changes := next_changes(state, run, vi)) is not None:
        return changes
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
    asked = next((m['text'] for m in reversed(messages) if m['role'] == 'user'), '')
    current = 'cost' if amounts(asked) else identify(asked)
    follows = FOLLOWS.get(current, ())
    pressed = {normal(m['text']) for m in messages if m['role'] == 'user'}
    risks = {'loss': spec.get('versioning') is False and not spec.get('default_page'), 'https': True, 'login': True}
    groups = {'chat': ['cost', 'safe', 'why'] if ready else
              ['upload', 'address', 'domain', 'next', 'cost', 'loss', 'run', 'undo'] if spec.get('default_page') else
              ['loss', 'access', 'next', 'cost', 'share', 'run', 'undo'] if spec.get('s3') else
              ['https', 'address', 'backup', 'next', 'cost', 'disk', 'run', 'undo'] if 'delivery' in spec else
              ['login', 'internet', 'next', 'cost', 'update', 'run', 'undo'] if spec.get('ec2') else ['network', 'add', 'next', 'cost', 'run', 'undo']}
    if not ready:
        if spec.get('s3'):
            groups.update(s3=['loss', 'access', 'share', 'cost'])
        if spec.get('instance_type'):
            groups.update(security_group=['connections'], iam_role=['role'], ebs=['disk'],
                          ec2=['https', 'login', 'address', 'disk', 'backup', 'cost'])
        groups.update(vpc=['network'])
    if spec.get('default_page') and not ready:
        groups.update(cloudfront=['address', 'https', 'domain'], s3=['upload', 'loss'])
    if ((run or {}).get('requirements') or {}).get('blueprint'):
        groups['chat'] = ['https', 'cost', 'password', 'failover', 'login', 'internet', 'run', 'undo']
    steps = intake.get('steps', {})
    app = steps.get('app', {})
    survey = steps.get('survey', {})
    tags = set(app.get('priorities', []))
    if set(app.get('needs', [])) & {'accounts','data'}:
        tags.add('personal')
    if survey.get('recovery') in ('prefer','required'):
        tags.add('keep')
    if survey.get('access') == 'shared':
        tags.add('share')
    if survey.get('access') == 'private':
        tags.add('secret')
    if app and spec.get('default_page') and not ready:
        tags.add('publish')
    if app and not ready and 'https' in replies and not spec.get('default_page'):
        groups['chat'] = ['https', 'next', 'cost', 'password', 'failover', 'login', 'domain']
        if 'keep' in tags:
            groups['chat'].append('backup')
        if 'share' in tags:
            groups['chat'].append('share')
        if 'secret' in tags:
            groups['chat'].append('access')
        if 'short' in tags:
            groups['chat'].append('undo')
    boosts = {'publish': {'upload': 5}, 'personal': {'https': 12, 'backup': 6}, 'keep': {'loss': 9, 'backup': 7},
              'money': {'cost': 5}, 'share': {'share': 9}, 'secret': {'access': 9, 'share': -20},
              'domain': {'domain': 10}, 'update': {'update': 9}, 'short': {'cost': 5, 'undo': 4},
              'loose': {'loss': -20, 'backup': -20}}
    rows = []
    for group, keys in groups.items():
        used = set()
        for key in keys:
            if key in ('upload', 'update'):
                continue
            if key == 'undo' and not tags & {'short', 'loose'}:
                continue
            if key in seen or replies.get(key) in said or key == 'loss' and spec.get('versioning') is True and 'keep' in tags:
                continue
            if key not in replies or replies[key] in used:
                continue
            used.add(replies[key])
            label = TOPICS[key][int(not vi)]
            if ready and key == 'cost' and vi:
                label = 'Tốn khoảng bao nhiêu mỗi tháng?'
            parts = dict(risk=w.RISK if risks.get(key) else 0, step=w.STEP + int(key in ('next', 'address', 'network')),
                         component=w.COMPONENT if group != 'chat' else 0,
                         follow=w.FOLLOW - follows.index(key) if key in follows else 0,
                         recent=w.RECENT if any(word in last for word in TOPICS[key][2].split('|')) else 0,
                         seen=-w.SEEN if key in seen or replies[key] in said else 0)
            parts.update({tag: boosts[tag][key] for tag in tags if key in boosts.get(tag, {})})
            if sum(parts.values()) >= w.MINIMUM:
                rows.append(dict(id=key, group=group, label=label, parts=parts))
    if not ready:
        offers = {'keep_old': spec.get('versioning') is False and not spec.get('default_page') and 'loss' in seen,
                  'cost_more': bool(spec.get('s3')) and not (spec.get('instance_type') or spec.get('default_page')) and current == 'cost',
                  'cost_part': bool(spec.get('instance_type')) and current == 'cost'}
        for key, offered in offers.items():
            label = ACTIONS[key][int(not vi)]
            if offered and normal(label) not in pressed:
                rows.append(dict(id=key, group='chat', label=label, parts=dict(
                    step=w.STEP, follow=w.FOLLOW - follows.index(key) if key in follows else 0)))
    ranked = sorted(rows, key=lambda row: -sum(row['parts'].values()))
    for row in ranked:
        pair = TOPICS.get(row['id']) or ACTIONS[row['id']]
        row['labels'] = dict(vi=pair[0], en=pair[1])
        if ready and row['id'] == 'cost':
            row['labels']['vi'] = 'Tốn khoảng bao nhiêu mỗi tháng?'
    return [row for group in groups for row in [x for x in ranked if x['group'] == group][:3]]


def amounts(text):
    """Monthly usage a person typed: stored GB and server hours. Only explicit numbers with a unit count."""
    clean = normal(text).strip()
    found = {}
    if hit := re.search(r'(?<![\w.,])(\d{1,7}(?:[.,]\d{1,2})?)\s*(gb|gib|tb|tib)\b', clean):
        number = float(hit[1].replace(',', '.')) * (1024 if hit[2].startswith('t') else 1)
        found['s3_storage_gb'] = int(number) if number == int(number) else number
    if hit := re.search(r'(?<![\w.,])(\d{1,2})\s*(?:tieng|gio|hours?|h)\s*(?:/|moi|mot|per|a|each)?\s*(?:ngay|day)\b', clean):
        if 0 < int(hit[1]) <= 24:
            found['monthly_hours'] = 730 if int(hit[1]) == 24 else int(hit[1]) * 30
    return found


def cost_asked(text, previous):
    """A cost question, or a bare amount that answers or continues one."""
    if identify(text) == 'cost':
        return True
    found, clean = amounts(text), normal(text)
    if not found or re.search(r'\b(doi|sua|thay|tang|giam|o dia|change|set|resize|disk|tao|create|them|add)\b', clean):
        return False
    return bool(re.search(r'\b(tien|chi phi|cost|how much|price)\b', clean) or (previous == 'cost' and len(clean) <= 60))


def price_reply(value, spec, vi):
    """Turn one priced scenario into a sentence; None when AWS gave no price."""
    amount = value.get('monthly_subtotal')
    if amount is None:
        return None
    usage, place = value['usage'], REGIONS.get(spec.get('region'), spec.get('region', ''))
    money = f'{float(amount):,.2f}'
    money = money.replace(',', ' ').replace('.', ',') + ' USD' if vi else '$' + money
    gb, size = f"{usage['s3_storage_gb']:g}", spec.get('instance_type')
    if value.get('has_ec2'):
        full = usage['monthly_hours'] >= 720
        hours = ('bật suốt ngày đêm' if full else f"bật khoảng {usage['monthly_hours']:g} giờ mỗi tháng") if vi else (
            'running all day' if full else f"running about {usage['monthly_hours']:g} hours a month")
        store = (f', cộng {gb} GB trong S3' if vi else f', plus {gb} GB in S3') if value.get('has_s3') else ''
        ip = (', địa chỉ IP công khai' if vi else ', the public IP address') if 'delivery' in spec else ''
        return (f'Khoảng {money} mỗi tháng nếu máy {size} ở {place} {hours}, đã gồm ổ đĩa{store}. Chưa gồm thuế{ip} và dữ liệu gửi ra ngoài. Tắt máy thì vẫn tính tiền ổ đĩa.'
                if vi else f'About {money} a month for {size} in {place} {hours}, disk included{store}. Tax{ip} and outgoing data are extra. The disk is charged even while the server is off.')
    return (f'Khoảng {money} mỗi tháng nếu bạn lưu {gb} GB ở {place}. Lưu ít thì trả ít, không có phí cố định. Chưa gồm thuế và dữ liệu tải ra ngoài. Bạn lưu mức khác thì nhắn số GB, mình tính lại.'
            if vi else f'About {money} a month to store {gb} GB in {place}. You pay less if you store less. Tax and downloads out of AWS are extra. Send another number of GB and I will recalculate.')
