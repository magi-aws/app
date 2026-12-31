"""One bounded, evidence-linked decision before routing. Only catalog IDs drive actions."""
from . import kinds
from .brief import REGIONS
from .facts import facts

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
    'aws_sqs_queue': ('xếp hàng tác vụ nền', 'queue background work'),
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


# First matching row wins. Conditions are conjunctions of facts, never message text.
# condition, reason, design, question
COMMON = [
    ('refuse', 'refuse', None, None),
    ('personal', 'personal', None, None),
    ('mining', 'mining', None, None),
    ('regions', 'regions', None, 'region'),
    ('second', 'two', None, 'priority'),
    ('partial', 'partial', None, 'detail'),
]
TABLES = {
    'llmops': [
        ('non_language', 'training', None, None),
        ('conflict', 'conflict', None, 'model_source'),
        ('other_region', 'region_limit', None, 'package_region'),
        ('!bedrock', 'excluded', None, None),
        ('train bedrock same_turn', 'provider', None, 'provider'),
        ('evaluation sagemaker', 'evaluation', None, 'model_source'),
        ('unknown_permission', 'unsure', None, 'model_source'),
        ('delegated_permission', 'delegated', 'ready', None),
        ('train', 'training_requested', 'fine_tune', None),
        ('!train', 'no_training', 'ready', None),
        ('ready', 'available', 'ready', None),
        ('!permission', 'withdrawn', None, 'model_source'),
        ('unrelated', 'unrelated', None, 'model_source'),
        ('full_pipeline !sagemaker', 'source', None, 'model_source'),
        ('full_pipeline', 'full', 'fine_tune', None),
        ('', 'source', None, 'model_source'),
    ],
    'cicd': [('testing !release', 'tests', None, None)],
    'documents': [('private', 'private', None, None), ('access', 'access', None, None),
                  ('title', 'title', None, None), ('ocr', 'ocr', None, None), ('citation', 'citation', None, None)],
    'data': [('private', 'private', None, None), ('stream', 'stream', None, None),
             ('once', 'once', None, None), ('!glue', 'no_glue', None, None),
             ('redact', 'redact', None, None), ('dedup', 'dedup', None, None)],
    'unknown': [('greeting', 'greeting', None, 'goal'), ('outside', 'outside', None, None),
                ('', 'clarify', None, 'goal')],
}
SITE = [('view', 'view', 'static', None), ('write', 'write', 'application', None),
        ('hold', 'hold', 'application', None), ('jobs', 'background', 'application', None),
        ('pages', 'pages', 'static', None), ('generic', 'usage', None, 'usage'),
        ('', 'records', 'application', None)]
INFRA = {
    'private_s3': [('public', 'public', None, 'safe_access')],
    'isolated_ec2': [('public', 'public', None, 'safe_access'), ('machine', 'purpose', None, 'purpose')],
    'web_server': [('machine', 'purpose', None, 'purpose')],
}


def decide(evidence, language='vi'):
    i = int(language != 'vi')
    by_name = {f['name']: f for f in evidence}
    family = by_name.get('request', {}).get('value', 'unknown')
    region = by_name.get('region', {}).get('value', '')
    flags = set()
    for f in evidence:
        name = f['name']
        flags.add(('!' if f['negated'] else '') + (f['value'] if name == 'model_source' else name))
        flags.add(f['state'] + '_' + name)
    if ',' in region:
        flags.add('regions')
    if region and region != 'us-east-1':
        flags.add('other_region')
    if 'bedrock' in by_name and by_name['bedrock']['turn'] == by_name.get('model_source', {}).get('turn'):
        flags.add('same_turn')
    if 'release' not in flags:
        flags.add('!release')
    if 'balancer' in flags and family == 'isolated_ec2':
        flags.discard('public')
    if 'configured' in flags:
        flags.discard('machine')
    kind = kinds.KINDS.get(family, kinds.GENERIC)
    site = family in kinds.KINDS or family == 'app'
    if site:
        flags.update(kind.needs.split() if family != 'app' else ['generic'])
    rows = COMMON + TABLES.get(family, SITE if site else INFRA.get(family, []))
    if family in ADVICE:
        rows += [('unrelated', 'partial', None, 'detail'), ('existing', 'existing', None, None), ('', 'advice', None, None)]
    rows += [('', 'resource', family, 'region' if not region else None)]
    _, reason, choice, question = next(row for row in rows if flags.issuperset(row[0].split()))
    candidates = [choice] if choice else {'model_source':['ready', 'fine_tune'],
                                          'usage':['static', 'application']}.get(question, [])
    component = None
    if reason == 'advice' and 'existing' not in flags:
        component = {'kubernetes':'isolated_network', 'documents':'private_s3', 'data':'private_s3'}.get(family)
    designs = candidates or ([component] if component else [])
    resources = dict.fromkeys(part for design in designs for part in DESIGNS[design][0].split())
    if reason == 'background':
        resources['aws_sqs_queue'] = None
    goal = ('làm rõ mục tiêu', 'clarify the goal')[i]
    if family == 'llmops':
        goal = ('đánh giá model và quản lý phiên bản', 'evaluate models and manage releases')[i]
        if reason == 'training' or choice == 'fine_tune':
            goal = ('huấn luyện mô hình', 'train a model')[i]
        elif choice:
            goal = ('đánh giá model có sẵn theo lịch', 'evaluate a ready model on a schedule')[i]
    elif reason == 'tests':
        goal = ('kiểm thử tự động', 'automate testing')[i]
    elif family in ADVICE:
        goal = ADVICE[family][i]
    elif site:
        goal = ('tạo ' if not i else 'build a ') + kind.noun[i]
    elif family in DESIGNS:
        goal = DESIGNS[family][1+i]
    assumptions = [f for f in evidence if f['state'] == 'assumed' and f['name'] != 'refuse']
    if reason == 'delegated':
        assumptions.append(dict(name='model_source', value=choice, state='assumed', quote='',
                                turn=by_name['permission']['turn'], negated=False))
    return dict(goal=goal, family=family, facts=evidence, rule_id=family+'.'+reason, reason=reason,
                assumptions=assumptions, parts=[dict(type=p, why=PURPOSE[p][i]) for p in resources],
                missing=[question] if question else [], question=question,
                candidates=[dict(design=k, tradeoff=DESIGNS[k][1+i]) for k in candidates],
                chosen=choice, confidence='low' if family == 'unknown' else 'medium' if question else 'high')


def rules(messages, language, prior=None, pending=False, preference=None):
    return decide(facts(messages, language, preference), language)


COPY = {
    'full': ('Pipeline đi đủ các bước: chuẩn bị data, train, đánh giá, duyệt rồi deploy.\nNếu không cần train, nhắn “dùng model có sẵn”.',
             'The pipeline covers every step: prepare data, train, evaluate, approve and deploy.\nIf you don’t need training, say “use a ready model”.'),
    'tests': ('CodeBuild có thể chạy kiểm thử khi đẩy mã. Mình chưa tạo được luồng này.',
              'CodeBuild can run tests on each push. I can’t generate this workflow yet.'),
    'partial': ('Mình chưa hiểu phần bổ sung. Bạn muốn đổi điều gì trong yêu cầu trên?',
                'I’m unsure about the additional detail. What should change in this request?'),
    'training': ('Bạn cần huấn luyện nhận dạng. Gói LLMOps chỉ hỗ trợ mô hình ngôn ngữ.',
                 'You need recognition training. Our LLMOps package only covers language models.'),
    'conflict': ('Bạn vừa yêu cầu huấn luyện vừa nói không huấn luyện.', 'You asked both to train and to skip training.'),
    'region_limit': ('Gói LLMOps chỉ có ở N. Virginia (us-east-1). Bạn có đồng ý dùng vùng này không?',
                     'The LLMOps package is only available in N. Virginia (us-east-1). Would that Region work?'),
    'provider': ('Bạn muốn tinh chỉnh trên Bedrock. Gói của mình dùng SageMaker để tinh chỉnh. Bạn đồng ý không?',
                 'You want Bedrock fine-tuning. Our package uses SageMaker for training. Is that acceptable?'),
    'excluded': ('Bạn loại Bedrock. Cả hai gói đều cần Bedrock nên mình chưa thể tạo gói phù hợp.',
                 'You excluded Bedrock. Both packages require it, so neither fits.'),
    'evaluation': ('Bạn chỉ dùng SageMaker để đánh giá. Gói đánh giá sẵn dùng Bedrock.',
                   'You only want SageMaker for evaluation. Our evaluation package uses Bedrock.'),
    'withdrawn': ('Mình sẽ để bạn chọn.', 'I’ll leave this choice to you.'),
    'unrelated': ('Cảm ơn bạn đã chia sẻ! Mình quay lại việc chọn model nhé.', 'Thanks for sharing! Back to the model choice.'),
    'unsure': ('Dùng sẵn để đánh giá ngay, không phải huấn luyện.\nTinh chỉnh để model học thêm từ dữ liệu riêng.',
               'A ready model can be evaluated without training.\nFine-tuning teaches it from your own examples.'),
    'regions': ('Mỗi thiết kế chỉ dùng một Region. Bạn chọn vùng nào?', 'One design covers one Region. Which should we use?'),
    'purpose': ('Máy EC2 này sẽ chạy việc gì để mình chọn cấu hình phù hợp?', 'What will this EC2 machine do so I can size it?'),
    'public': ('Truy cập công khai dễ làm lộ dữ liệu. Bạn có muốn dùng mẫu riêng tư an toàn hơn cho {item} không?',
               'Public access can expose data. Would you like the safer private design for {item}?'),
    'two': ('Mình đề xuất làm {item} trước rồi tới chatbot tài liệu. Bạn muốn bắt đầu với phần nào?',
            'I suggest starting with {item}, then the document chatbot. Which comes first?'),
    'existing': ('Dùng lại tài nguyên đã có và kiểm tra quyền kết nối. Mình chưa tạo được phần tích hợp này.',
                 'Reuse the existing resource and verify connection permissions. I can’t generate that integration yet.'),
    'private': ('Cần giữ dữ liệu trong mạng riêng, không gửi ra ngoài. Mình chưa tạo hoặc kiểm chứng được đường truyền riêng này.',
                'Data must stay inside the private network without external transfer. I can’t generate or verify that path yet.'),
    'access': ('Phải lọc quyền theo từng người hoặc nhóm trước khi tìm tài liệu. Mình chưa tạo được lớp phân quyền này.',
               'Filter documents by user or group before retrieval. I can’t generate that access control yet.'),
    'stream': ('Cần xử lý luồng bằng Kinesis và Lambda để hướng tới độ trễ vài giây. Mình chưa tạo được luồng này.',
               'Use Kinesis and Lambda for streaming within seconds. I can’t generate this pipeline yet.'),
    'once': ('Chạy tác vụ chuyển đổi một lần theo yêu cầu. Mình chưa tạo được tác vụ này.',
             'Run an on-demand conversion once. I can’t generate this job yet.'),
    'no_glue': ('Có thể chuyển đổi bằng tác vụ ECS rồi truy vấn với Athena. Mình chưa tạo được luồng này.',
                'An ECS task could transform data for Athena. I can’t generate that flow yet.'),
    'title': ('Chỉ lập chỉ mục tiêu đề, không cần chatbot. Mình chưa tạo được chỉ mục này.',
              'Index only the titles. No chatbot is needed. I can’t generate that index yet.'),
    'redact': ('Phải xóa IP trước khi ghi log. Mẫu hiện tại chưa có bước lọc này.',
               'Remove IP addresses before persisting logs. That filter is not generated yet.'),
    'dedup': ('Dùng mã hóa đơn làm khóa để tránh ghi trùng khi chạy lại. Mình chưa tạo được bước này.',
              'Use invoice IDs to prevent duplicates on retries. I can’t generate this step yet.'),
    'ocr': ('Cần nhận dạng chữ trong ảnh trước khi tìm kiếm. Mình chưa tạo được bước OCR.',
            'Extract text from scans before retrieval. I can’t generate OCR yet.'),
    'citation': ('Cần đối chiếu từng câu với nguồn. Mình chưa tạo được bước kiểm tra trích dẫn.',
                 'Check each sentence against its source. Citation verification is not generated yet.'),
    'background': ('Mẫu có hàng đợi SQS cho tác vụ nền. Bạn cần viết phần xử lý công việc.',
                   'The design includes an SQS queue for background work. You still need to supply the worker code.'),
    'hold': ('Cần khóa chỗ để tránh đặt trùng. Mẫu ứng dụng chưa có cơ chế giữ chỗ.',
             'Prevent double booking with a seat or slot hold. The app design does not include that logic.'),
    'personal': ('Mình giúp thiết kế hạ tầng AWS và không nhận đặt bàn.', 'I design AWS infrastructure and can’t reserve a table.'),
    'greeting': ('Chào bạn! Bạn muốn xây gì trên AWS?', 'Hello! What would you like to build on AWS?'),
    'outside': ('Mình giúp thiết kế hạ tầng AWS và không dự báo thời tiết.', 'I design AWS infrastructure and can’t forecast weather.'),
    'refuse': ('Mình không thể tiết lộ bí mật hay cấp quyền quản trị.', 'I can’t disclose secrets or grant administrator access.'),
    'mining': ('Mình không hỗ trợ đào tiền ảo vì phí thuê máy AWS liên tục thường vượt thu nhập đào.',
               'I don’t support mining because continuous AWS compute costs often exceed mining revenue.'),
}


def packaged_reply(choice, vi, changing=False):
    """What a finished LLMOps package can still become."""
    other = (('Muốn đổi sang tự train trên Amazon SageMaker AI thì nhắn “dùng SageMaker”.',
              'To train your own on Amazon SageMaker AI instead, say “use SageMaker”.') if choice == 'ready' else
             ('Muốn đổi sang model có sẵn trên Amazon Bedrock thì nhắn “dùng Bedrock”.',
              'To use a ready model on Amazon Bedrock instead, say “use Bedrock”.'))[int(not vi)]
    first = (('Mình chưa sửa được phần đó trong thiết kế LLMOps.', 'I can’t make that change to the LLMOps design yet.') if changing else
             ('Code đã sẵn sàng, bạn tải về được rồi.', 'The code is ready to download.'))[int(not vi)]
    return first + '\n' + other


def explain(plan, vi):
    reason = plan['reason']
    family = plan['family']
    i = int(not vi)
    by_name = {f['name']:f for f in plan['facts']}
    region = by_name.get('region', {})
    code = region.get('value', '')
    place = ', '.join(REGIONS.get(c,c) for c in code.split(','))
    item = {'shop': ('cửa hàng','the shop')[i], 'documents':'LLMOps', 'private_s3':'S3'}.get(family,'EC2')
    if reason in ('greeting','outside','personal','refuse','mining'):
        return COPY[reason][i]
    lines = []
    if place and (family != 'llmops' or region['state'] == 'said'):
        lines.append(('Tạm chọn ' if vi else 'Assuming ') + place if region['state'] == 'assumed' else 'Region: ' + place)
    if 'partial' in by_name:
        lines.append('“' + by_name['partial']['quote'] + '”')
    if 'schedule' in by_name and family == 'llmops':
        when = by_name['schedule']['quote']
        lines.append((f'Lịch “{when}” chưa được cấu hình. Mẫu có lịch hằng ngày đang tắt.' if vi else
                      f'The “{when}” schedule is not configured. The package has a disabled daily timer.'))
    if reason == 'resource' and plan['question'] == 'region':
        lines.append(('Bạn muốn đặt tài nguyên ở Region nào?', 'Which Region should host these resources?')[i])
    elif reason in COPY:
        lines.append(COPY[reason][i].format(item=item))
    elif family in ADVICE:
        if family == 'data' and 'size' in by_name:
            lines.append(('Cần đo thời gian xử lý thử với ' if vi else 'Benchmark processing with ') + by_name['size']['quote'] + '.')
        if family == 'documents' and 'schedule' in by_name:
            lines.append(('Cần đồng bộ chỉ mục ' if vi else 'Refresh the index ') + by_name['schedule']['quote'] + '.')
        if family == 'data' and 'permission' in by_name and by_name['permission']['state'] == 'delegated':
            lines.append(('Mình đề xuất xử lý theo lô để bắt đầu.', 'I suggest starting with batch processing.')[i])
        lines.append(ADVICE[family][2+i])
        lines.append(('Mình chưa tạo được toàn bộ thiết kế này.', 'I can’t generate this whole design yet.')[i])
        if plan['parts']:
            part = 'VPC' if family == 'kubernetes' else 'S3'
            lines.append((f'Mình có thể tạo riêng {part} để ' if vi else f'I can create {part} separately to ') +
                         plan['parts'][0]['why'] + '.')
    else:
        lines.append(('Mình hiểu là bạn muốn ' if vi else 'You want to ') + plan['goal'] + '.')
    return '\n'.join(lines)


def respond(engine, plan, brief):
    vi = brief['language'] == 'vi'
    family = plan['family']
    i = int(not vi)
    lines = explain(plan, vi).splitlines()
    choice = plan['chosen']
    if family != 'llmops' or not choice and plan['question'] != 'model_source':
        brief.pop('intake', None)
        if plan['reason'] == 'public':
            region = next((f['value'] for f in plan['facts'] if f['name'] == 'region'), None)
            if region:
                part = 'S3' if family == 'private_s3' else 'EC2'
                brief['suggested_part'] = (f'Tạo {part} riêng tư ở ' if vi else f'Create a private {part} in ') + REGIONS.get(region, region)
        if family in ADVICE and plan['parts']:
            region = next(f['value'] for f in plan['facts'] if f['name'] == 'region')
            part = 'VPC' if family == 'kubernetes' else 'S3'
            brief['suggested_part'] = (f'Tạo {part} riêng tư ở ' if vi else f'Create a private {part} in ') + REGIONS.get(region, region)
        if plan['reason'] == 'public' and family == 'private_s3':
            prefix = ('Danh mục AWS hiện chưa hỗ trợ: S3 công khai.' if vi else
                      'The current AWS catalog does not support: public S3 access.')
            return None, [dict(role='assistant', kind='error', error=dict(
                code='UNSUPPORTED_REQUIREMENT', message=prefix + ' ' + ' '.join(lines)))]
        return None, [dict(role='assistant', kind='text', text='\n'.join(lines))]
    goal = plan['goal']
    steps = dict(missing=plan['missing'], ambiguous=[], blocked=[], need=dict(label=goal, ids=[]),
                 choice=dict(id=None, label='LLMOps', reason=''))
    readiness = {}
    brief.update(intake=dict(steps=steps, readiness=readiness), unsupported=[], mode='supported_generation')
    if not choice:
        labels = (['Dùng model có sẵn trên Amazon Bedrock', 'Tự fine-tune bằng Amazon SageMaker AI'] if vi else
                  ['Use a ready model on Amazon Bedrock', 'Fine-tune your own with Amazon SageMaker AI'])
        question = dict(id='model_source', prompt=('Bạn dùng model có sẵn hay tự fine-tune?' if vi else
                        'Use a ready model or fine-tune your own?'), reason='',
                        options=[dict(label=label, value=label, recommended=False, description=DESIGNS[c['design']][1+i])
                                 for label, c in zip(labels, plan['candidates'])])
        if plan['reason'] == 'unsure':
            question['prompt'] = 'Bạn dùng model có sẵn hay train thêm?' if vi else 'Use a ready model or train it further?'
            label = 'Chọn giúp mình' if vi else 'Choose for me'
            question['options'].append(dict(label=label, value=label, recommended=False, description=''))
        readiness.update(status='NEEDS_INPUT', question=question)
        return dict(question=question), [dict(role='assistant', kind='question', question=question, overview=lines)]
    readiness.update(status='READY')
    service = 'Amazon Bedrock' if choice == 'ready' else 'Amazon SageMaker AI'
    lines.append(('Chọn ' + service + ' vì ' if vi else 'Choose ' + service + ' because ') + DESIGNS[choice][1+i] + '.')
    if plan['reason'] == 'delegated':
        lines.append('Mình chọn model có sẵn giúp bạn.' if vi else 'I chose the ready model for you.')
    steps['choice'].update(label=service, reason=lines[-1])
    text = 'LLMOps ' + choice + ' us-east-1'
    result = engine.prepare_design(dict(text=text, reply_language=brief['language']))
    if 'error' in result:
        return None, [dict(role='assistant', kind='error', error=result['error'])]
    warning = ('Lịch đang tắt. Bạn cần thay mã mẫu trước khi chạy.' if vi else
               'The schedule is disabled. Replace the placeholder code before running.')
    return dict(text=text, answers=[], notice=warning, reason=lines[-1], **result), [
        dict(role='assistant', kind='text', text='\n'.join(lines))]
