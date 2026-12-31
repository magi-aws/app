"""What the person may see of a decision. Every line comes from the stored planning record, nothing is written for show."""
from . import kinds
from .brief import REGIONS
from .request_plan import DESIGNS

SERVICES = {
    'aws_s3_bucket': 'Amazon S3', 'aws_scheduler_schedule': 'EventBridge Scheduler', 'aws_lambda_function': 'AWS Lambda',
    'aws_ecr_repository': 'Amazon ECR', 'aws_sagemaker_pipeline': 'SageMaker Pipelines',
    'aws_sagemaker_model_package_group': 'SageMaker Model Registry', 'aws_cloudwatch_log_group': 'CloudWatch Logs',
    'aws_vpc': 'Amazon VPC', 'aws_instance': 'Amazon EC2', 'aws_db_instance': 'Amazon RDS',
    'aws_cloudfront_distribution': 'Amazon CloudFront', 'aws_lb': 'Load balancer', 'aws_sqs_queue': 'Amazon SQS',
}
OPTIONS = {
    'ready': ('Model có sẵn trên Amazon Bedrock', 'Ready model on Amazon Bedrock'),
    'fine_tune': ('Tự fine-tune bằng Amazon SageMaker AI', 'Fine-tune with Amazon SageMaker AI'),
    'static': ('Trang tĩnh', 'Static site'), 'application': ('Ứng dụng có database', 'Application with a database'),
}
MISSING = {
    'model_source': ('Nguồn model', 'Where the model comes from'), 'region': ('Region', 'Region'),
    'usage': ('Khách chỉ xem hay còn nhập thông tin', 'Whether visitors only read or also save data'),
    'purpose': ('Máy dùng để làm gì', 'What the machine is for'), 'priority': ('Làm phần nào trước', 'Which part comes first'),
}


def view(plan, vi):
    i = int(not vi)
    family = plan['family']
    if family == 'unknown':
        return None
    known = []
    for fact in plan['facts']:
        assumed = fact['state'] == 'assumed'
        if fact['name'] == 'region':
            place = ', '.join(REGIONS.get(code, code) for code in fact['value'].split(','))
            known.append(dict(text='Region: ' + place, assumed=assumed))
        elif not assumed and fact['name'] not in ('request', 'refuse', 'unrelated') and fact['quote']:
            row = dict(text='“' + fact['quote'].strip() + '”', assumed=False)
            if row not in known:
                known.append(row)
    # A site is sized later, so its generic parts would not be the ones in the design.
    site = family in kinds.KINDS or family == 'app'
    # Before a choice is made, only what every option shares is certain.
    shared = set.intersection(*(set(DESIGNS[c['design']][0].split()) for c in plan['candidates'])) if len(plan['candidates']) > 1 else None
    needs = [] if site else [dict(name=SERVICES[p['type']], why=p['why']) for p in plan['parts']
                             if p['type'] in SERVICES and (shared is None or p['type'] in shared)]
    options = [dict(name=OPTIONS[c['design']][i], why=c['tradeoff'], chosen=c['design'] == plan['chosen'])
               for c in plan['candidates'] if c['design'] in OPTIONS]
    missing = [MISSING[key][i] for key in plan['missing'] if key in MISSING]
    if not (known or needs or options or missing):
        return None
    goal = plan['goal']
    return dict(goal=goal[:1].upper() + goal[1:], known=known, needs=needs,
                missing=missing, options=options)
