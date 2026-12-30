"""One bounded, evidence-linked decision before routing. Only catalog IDs drive actions."""
import re

from . import kinds
from .brief import regions_in
from .choices import default_command
from .text import normal

# The advisory families deliberately have no executable design.
ADVICE = {
    'documents': ('tra cứu tài liệu bằng chatbot', 'answer questions from documents',
                  'Amazon S3 lưu tài liệu. Knowledge Bases for Amazon Bedrock tìm đoạn liên quan để model trả lời.',
                  'Amazon S3 stores documents. Knowledge Bases for Amazon Bedrock retrieves relevant passages for the model.'),
    'data': ('gom và phân tích dữ liệu', 'collect and analyse data',
             'Amazon S3 lưu dữ liệu. AWS Glue làm sạch theo lịch và Amazon Athena truy vấn kết quả.',
             'Amazon S3 stores data. AWS Glue cleans it on a schedule and Amazon Athena queries the results.'),
    'cicd': ('tự động kiểm thử và phát hành', 'automate testing and releases',
             'AWS CodePipeline điều phối bản phát hành. AWS CodeBuild kiểm thử và đóng gói, AWS CodeDeploy triển khai.',
             'AWS CodePipeline coordinates releases. AWS CodeBuild tests and packages code, then AWS CodeDeploy rolls it out.'),
    'kubernetes': ('chạy dịch vụ trên Kubernetes', 'run services on Kubernetes',
                   'Amazon EKS quản lý Kubernetes. Amazon VPC tách mạng và Amazon ECR lưu image cho các dịch vụ.',
                   'Amazon EKS manages Kubernetes. Amazon VPC isolates the network and Amazon ECR stores service images.'),
    'iot': ('thu dữ liệu thiết bị', 'collect device data',
            'AWS IoT Core xác thực thiết bị và nhận tin MQTT. Quy tắc IoT chuyển dữ liệu vào Amazon S3 để phân tích.',
            'AWS IoT Core authenticates devices and receives MQTT messages. IoT rules send data to Amazon S3 for analysis.'),
    'backup': ('sao lưu dữ liệu', 'back up data',
               'AWS Backup đặt lịch và quản lý thời gian lưu cho tài nguyên được hỗ trợ. AWS DataSync có thể chép tệp từ máy chủ vào Amazon S3.',
               'AWS Backup schedules backups and retention for supported resources. AWS DataSync can copy server files to Amazon S3.'),
}
PATTERNS = {
    'documents': r'chat ?bot|rag|hoi dap (?:theo|tu)|tro ly (?:ai|ao).*tai lieu|chat (?:with|over).*documents?',
    'llmops': r'llm ?ops|ml ?ops|llms?|fine[ -]?tun(?:e|ing)|model training|(?:train(?:ing)?|huan luyen|dao tao|tinh chinh).*?(?:model|mo hinh|ai)|pipeline.*(?:model|mo hinh)|(?:model|mo hinh).*pipeline',
    'cicd': r'ci\s*[/ -]?\s*cd|continuous (?:integration|delivery|deployment)|github actions|pipeline.*(?:deploy|trien khai)|tu dong (?:build|kiem thu|trien khai)',
    'kubernetes': r'kubernetes|k8s|eks',
    'iot': r'iot|mqtt|cam bien|sensors?',
    'backup': r'back[ -]?ups?|sao luu',
    'data': r'data pipeline|pipeline (?:du lieu|data)|etl|elt|(?:gom|thu thap|xu ly|phan tich|collect|aggregate|analyse|analyze).*logs?|log (?:analytics|pipeline|aggregation)',
}
TRAIN = r'fine[ -]?tun(?:e|ing)|train(?:ing)?|huan luyen|dao tao|tinh chinh|sagemaker'
READY = r'co san|ready(?:[ -]made)?|pre[ -]?trained|off.the.shelf|bedrock|existing model'
APP = r'tool where|apps?|ung dung|web(?:site)?|sites?|portal|trang|khach hang|customers?|visitors?|nguoi dung|nguoi truy cap|phan mem|users?'
DESIGNS = {
    'ready': ('aws_s3_bucket aws_scheduler_schedule aws_lambda_function aws_iam_role aws_cloudwatch_log_group aws_cloudwatch_metric_alarm',
              'không tốn phí huấn luyện', 'there is no training cost'),
    'fine_tune': ('aws_s3_bucket aws_ecr_repository aws_sagemaker_pipeline aws_sagemaker_model_package_group aws_cloudwatch_event_rule aws_lambda_function aws_scheduler_schedule aws_iam_role aws_cloudwatch_log_group aws_cloudwatch_metric_alarm',
                  'cần GPU để huấn luyện theo dữ liệu riêng', 'custom training needs GPU time'),
    'private_s3': ('aws_s3_bucket', 'lưu tệp riêng tư', 'private file storage'),
    'isolated_network': ('aws_vpc aws_subnet', 'tách mạng riêng', 'network isolation'),
    'isolated_ec2': ('aws_vpc aws_subnet aws_instance', 'máy chủ không mở Internet', 'no public access'),
    'web_server': ('aws_vpc aws_instance aws_security_group', 'chạy code máy chủ', 'runs server code'),
    'static': ('aws_s3_bucket aws_cloudfront_distribution', 'không cần máy chủ', 'no server required'),
    'application': ('aws_vpc aws_lb aws_instance aws_db_instance', 'lưu thay đổi của người dùng', 'persists user changes'),
}
PURPOSE = {
    'aws_ecr_repository': ('lưu image', 'store the container image'),
    'aws_s3_bucket': ('lưu tệp', 'store files'), 'aws_scheduler_schedule': ('hẹn giờ', 'schedule runs'),
    'aws_lambda_function': ('chạy tác vụ', 'run tasks'), 'aws_iam_role': ('giới hạn truy cập', 'limit access'),
    'aws_cloudwatch_log_group': ('lưu nhật ký', 'keep logs'), 'aws_cloudwatch_metric_alarm': ('báo lỗi', 'detect failures'),
    'aws_sagemaker_pipeline': ('huấn luyện', 'train'), 'aws_sagemaker_model_package_group': ('duyệt phiên bản', 'approve versions'),
    'aws_cloudwatch_event_rule': ('nhận sự kiện duyệt', 'handle approval'),
    'aws_vpc': ('tách mạng', 'isolate traffic'), 'aws_subnet': ('chia mạng', 'segment traffic'),
    'aws_instance': ('chạy ứng dụng', 'run software'), 'aws_security_group': ('lọc truy cập', 'filter traffic'),
    'aws_cloudfront_distribution': ('phân phối trang', 'deliver pages'), 'aws_lb': ('chia tải', 'balance traffic'),
    'aws_db_instance': ('lưu bản ghi', 'store records'),
}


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


def model_choice(t):
    if matches(r'(?:without|no|khong(?: can)?|do not) (?:tu )?(?:' + TRAIN + ')', t):
        return 'ready'
    if matches(r'pre[ -]?trained', t) and not matches(r'fine[ -]?tun(?:e|ing)', t):
        return 'ready'
    if matches(TRAIN, t):
        return 'fine_tune'
    if matches(READY, t) or default_command(t):
        return 'ready'


def rules(messages, language, prior=None, pending=False):
    i = int(language != 'vi')
    texts = [m['text'] for m in messages if m['role'] == 'user']
    text = texts[-1]
    t = normal(text)
    family = classify(text)
    facts = []
    if prior and (family == 'unknown' or pending and family == 'llmops'):
        family = prior['family']
        facts = prior['facts'][:1]
    facts.append(dict(name='request' if not facts else 'reply', quote=text[:160]))
    if family == 'llmops' and len(text) == len(t) and (source := matches(TRAIN + '|' + READY, t)):
        facts.append(dict(name='model_source', quote=text[source.start():source.end()]))
    missing, candidates, choice = [], [], None
    if family == 'llmops':
        choice = model_choice(t)
        if not choice and prior and family == prior['family']:
            choice = prior.get('chosen')
        if pending and not choice:
            choice = 'ready'  # Do not repeat the question. The card still needs confirmation.
        candidates = [choice] if choice else ['ready', 'fine_tune']
        if not choice:
            missing.append('model_source')
        goal = ('đánh giá model và quản lý phiên bản', 'evaluate models and manage releases')[i]
        if choice == 'fine_tune':
            goal = ('huấn luyện, đánh giá và duyệt model', 'train, evaluate and approve a model')[i]
        elif choice:
            goal = ('đánh giá model có sẵn theo lịch', 'evaluate a ready model on a schedule')[i]
    elif family in ADVICE:
        goal = ADVICE[family][i]
    elif family in kinds.KINDS or family == 'app':
        kind = kinds.KINDS.get(family, kinds.GENERIC)
        goal = ('tạo ' if not i else 'build a ') + kind.noun[i]
        if family == 'app':
            candidates, missing = ['static', 'application'], ['usage']
        else:
            choice = 'static' if kind.needs == 'pages' else 'application'
            candidates = [choice]
    elif family in DESIGNS:
        goal = DESIGNS[family][1+i]
        choice, candidates = family, [family]
        if not any(regions_in(s) for s in texts):
            missing.append('region')
    else:
        goal = ('làm rõ mục tiêu', 'clarify the goal')[i]
        missing.append('goal')
    # Advisory plans may offer just the independently buildable storage/network part.
    component = 'isolated_network' if family == 'kubernetes' else 'private_s3'
    designs = candidates or ([component] if family in ADVICE else [])
    resources = dict.fromkeys(part for design in designs for part in DESIGNS[design][0].split())
    parts = [dict(type=p, why=PURPOSE[p][i]) for p in resources]
    return dict(goal=goal, family=family, facts=facts, parts=parts, missing=missing,
                question=next(iter(missing), None), candidates=[dict(design=k, tradeoff=DESIGNS[k][1+i]) for k in candidates],
                chosen=choice, confidence='low' if family == 'unknown' else 'medium' if missing else 'high')


def respond(engine, plan, brief):
    """Return just one explanation or a certified design. Never pass proposed prose to the engine."""
    vi = brief['language'] == 'vi'
    family = plan['family']
    if family in ADVICE:
        text = ADVICE[family][2 if vi else 3]
        text += ('\nMình chưa tạo được toàn bộ thiết kế này. Mình có thể tạo riêng phần sau.' if vi else
                 '\nI can’t generate this whole design yet. I can generate this part separately.')
        network = family == 'kubernetes'
        offer = ('Tạo VPC riêng ở Singapore' if vi else 'Create a private VPC in Singapore') if network else (
            'Tạo S3 riêng tư ở Singapore' if vi else 'Create private S3 in Singapore')
        brief.pop('intake', None)
        brief['suggested_part'] = offer
        return None, [dict(role='assistant', kind='text', text=text)]
    # Only use reviewed copy in chat, never free-form model output.
    choice = plan['chosen']
    i = int(not vi)
    goal = {None: ('đánh giá model và quản lý phiên bản', 'evaluate models and manage releases'),
            'ready': ('đánh giá model có sẵn theo lịch', 'evaluate a ready model on a schedule'),
            'fine_tune': ('huấn luyện, đánh giá và duyệt model', 'train, evaluate and approve a model')}[choice][i]
    lines = [('Mình hiểu là bạn muốn ' if vi else 'You want to ') + goal + '.',
             ('Cần có S3 để lưu dữ liệu và CloudWatch để theo dõi lỗi.' if vi else
              'S3 stores data and CloudWatch tracks errors.')]
    steps = dict(missing=plan['missing'], ambiguous=[], blocked=[], need=dict(label=goal, ids=[]),
                 choice=dict(id=None, label='LLMOps', reason=''))
    readiness = {}
    brief.update(intake=dict(steps=steps, readiness=readiness), unsupported=[], mode='supported_generation')
    if not choice:
        labels = (['Dùng model có sẵn trên Amazon Bedrock', 'Tự fine-tune bằng Amazon SageMaker AI'] if vi else
                  ['Use a ready model on Amazon Bedrock', 'Fine-tune your own with Amazon SageMaker AI'])
        question = dict(id='model_source', prompt=('Bạn dùng model có sẵn hay tự fine-tune?' if vi else
                        'Use a ready model or fine-tune your own?'), reason='',
                        options=[dict(label=label, value=label, recommended=j == 0, description=DESIGNS[c['design']][1+i])
                                 for j, (label, c) in enumerate(zip(labels, plan['candidates']))])
        readiness.update(status='NEEDS_INPUT', question=question)
        return dict(question=question), [dict(role='assistant', kind='question', question=question, overview=lines)]
    readiness.update(status='READY')
    service = 'Amazon Bedrock' if choice == 'ready' else 'Amazon SageMaker AI'
    lines.append(('Chọn ' + service + ' vì ' if vi else 'Choose ' + service + ' because ') + DESIGNS[choice][1+i] + '.')
    steps['choice'].update(label=service, reason=lines[-1])
    text = 'LLMOps ' + choice + ' us-east-1'
    result = engine.prepare_design(dict(text=text, reply_language=brief['language']))
    if 'error' in result:
        return None, [dict(role='assistant', kind='error', error=result['error'])]
    warning = ('Lịch đang tắt. Bạn cần thay mã mẫu trước khi chạy.' if vi else
               'The schedule is disabled. Replace the placeholder code before running.')
    return dict(text=text, answers=[], notice=warning, reason=lines[-1], **result), [
        dict(role='assistant', kind='text', text='\n'.join(lines))]
