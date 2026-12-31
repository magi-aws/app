"""Application facts and counterfactual design comparisons (RC1 C/D)."""
from functools import lru_cache
from itertools import combinations, product
import re

from .text import normal

SG, JP, DE, US = 'ap-southeast-1', 'ap-northeast-1', 'eu-central-1', 'us-east-1'
FEATURES = {
    'pages': r'only (?:read|show|display|view)|read.only|static (?:pages?|site|website)|chi (?:doc|xem|hien thi)|trang tinh',
    'accounts': r'login|log in|sign[ -]?(?:in|up)|accounts?|dang nhap|tai khoan|dang ky tai khoan',
    'data': r'save|stores? data|orders?|bookings?|posts?|database|luu|contact form|bieu mau lien he|loi nhan|don hang|bam mua|tra tien|dat banh|checkout|payments?|dat (?:hang|lich)|don (?:mot|moi)|bai viet',
    'uploads': r'uploads?|tai .*len|nhan anh|gui (?:anh|file)',
    'jobs': r'background|long jobs?|video processing|tac vu nen|chay nen|xu ly video|gui email|hang doi'}
DOMAINS = dict(visitors=('small','few','medium','large'),
               needs=(('pages',),) + tuple(s for n in range(1,5) for s in combinations(tuple(FEATURES)[1:],n)),
               uptime=('ok','must'), region=(SG, JP, DE, US), code=('none','source','image'))
DEFAULT = {k:v[0] for k,v in DOMAINS.items()}
PLACES = {SG:'singapore|viet nam|vietnam|ha noi|hanoi|sai gon|ho chi minh|da nang|dong nam a|hcm',
          JP:'tokyo|japan|nhat ban|nhat(?! la| cho| co| o)|osaka', DE:'frankfurt|europe|chau au|duc|germany|france|paris|berlin|london',
          US:'usa|united states|hoa ky|virginia|new york|california'}


def extract(message):
    t = normal(message)
    t = re.sub(r'\b(?:no|without|khong(?: can| co)?) (?:login|dang nhap) (?:hay|or|va|and) (?:luu du lieu|save data)\b', '', t)
    t = re.sub(r'\b(?:no|without|khong(?: can| co)?) (?:a )?(?:login|accounts?|uploads?|docker|dang nhap|tai khoan)\b', '', t)
    def has(pattern):
        return re.search(r'\b(?:' + pattern + r')\b', t)
    facts = {}
    needs = [key for key, pattern in FEATURES.items() if has(pattern)]
    if needs:
        facts['needs'] = needs if len(needs)==1 else [v for v in needs if v!='pages']
    for code, pattern in PLACES.items():
        if code in t or has(pattern) or code == US and re.search(r'\b(?:US|Mỹ|mỹ)\b', message):
            facts['region'] = code
            break
    if has('never go down|cannot go down|can.t go down|must not go down|must (?:stay up|stay online|keep running)|no downtime|24/7|cannot stop|always on|khong (?:duoc|the) (?:ngung|dung|sap|gian doan)|ngung la|khach (?:dang )?(?:cho|doi)|phai chay'):
        facts['uptime'] = 'must'
    elif has('can wait|cho sua duoc|sap cung duoc|fix (?:it )?later|downtime is (?:fine|ok)|khong sao|sua sau|ngung duoc'):
        facts['uptime'] = 'ok'
    if has('docker(?: image)?|container image|co image|have an image|da dong goi'):
        facts['code'] = 'image'
    elif has('github|my computer|laptop|may tinh|source code|may minh'):
        facts['code'] = 'source'
    elif has('not written|no code|khong co code|chua viet|chua co code'):
        facts['code'] = 'none'
    t = re.sub(r'\b(?:without|no|khong(?: can| dung)?) auto[ -]?scaling\b', '', t)
    if has('auto[ -]?scaling|tu dong them server|peaks?|spikes?|sudden|dot bien|(?:tram|chuc) (?:nghin|ngan)|tens of thousands|millions?'):
        facts['visitors'] = 'large'
    elif has('vai chuc|dozens?|duoi 100|under 100'):
        facts['visitors'] = 'small'
    elif m := has(r'(\d[\d,.]*)\s*(k|nghin|ngan|thousand)?\s*(?:staff|employees?|people|visitors?|users?|customers?|orders?|visits?|per day|a day|daily|nguoi|nhan vien|khach|don|luot|moi ngay)'):
        n = int(re.sub('[.,]', '', m[1])) * (1000 if m[2] else 1)
        facts['visitors'] = 'large' if n>5000 else 'medium' if n>=100 else 'few' if n<=5 else 'small'
    elif has('tram|nghin|ngan|hundreds?|thousands?'):
        facts['visitors'] = 'medium'
    elif has('vai nguoi|dung thu|trying it out|a few people|trial'):
        facts['visitors'] = 'few'
    return facts


def design(parts, region, size, critical=False):
    return dict(components=sorted(parts), region=region, size=size,
                count=2 if 'multi_az' in parts else int('static_site' not in parts),
                cdn='static_site' in parts, encrypted=True, ssh_open=False,
                least_privilege=True, public_uploads=False, idle=False,
                logs=critical, alarm=critical)


def rules(needs, visitors, uptime, region, code):
    critical = uptime == 'must'
    if not set(needs)-{'pages'}:
        return design({'static_site','https'},region,'CloudFront',critical)
    burst = visitors == 'large'
    parts = {'https','container' if code=='image' else 'server'}
    if set(needs) & {'data','accounts'}:
        parts.update(['database','private_database','backup'])
        if critical:
            parts.add('database_multi_az')
    if 'uploads' in needs:
        parts.update(['bucket_uploads','backup'])
    if 'jobs' in needs:
        parts.add('queue')
    if burst or critical:
        parts.update(['load_balancer','multi_az'])
    elif 'server' in parts:
        parts.add('single_server')
    if burst:
        parts.add('autoscaling')
    size = 't3.micro' if visitors in ('few','small') else 't3.small'
    if code=='image':
        size = 'small' if size=='t3.micro' else 'medium'
    return design(parts,region,size,critical)


@lru_cache(256)
def scores(state):
    # Compare one answer at a time. Rank by mean number of changed parts,
    # then by how often any setting changes. Logs and alarms do not count.
    domains = [DOMAINS[k] if v is None else (v,) for k,v in zip(DOMAINS,state)]
    worlds = {}
    for values in product(*domains):
        d = rules(**dict(zip(DOMAINS,values)))
        worlds[values] = frozenset(d['components']), (d['size'], d['region'])
    result = {}
    for i,(key,values) in enumerate(zip(DOMAINS,domains)):
        if len(values)==1:
            continue
        parts = settings = total = 0
        for w in worlds:
            if w[i]!=values[0]:
                continue
            outcomes = [worlds[w[:i]+(v,)+w[i+1:]] for v in values]
            for a,b in combinations(outcomes,2):
                parts += len(a[0] ^ b[0])
                settings += a!=b
                total += 1
        if settings:
            result[key] = (parts/total, settings/total)
    return result


# AWS public On-Demand list, USD, 2026-12-30. Linux x86, standard queue.
# https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{service}/current/{region}/index.json
# AmazonEC2, AWSELB, AmazonECS, AmazonVPC, AWSQueueService, AmazonS3.
# AmazonRDS 20261218175724: PostgreSQL db.t3.micro Multi-AZ is twice Single-AZ in all four regions.
# Per hour except SQS (million requests), S3 (GB-month).
RATES = {
    SG: dict(micro=.0132, db=.028, alb=.0252, cpu=.05056, gb=.00553, nat=.059, ipv4=.005, sqs=.40, s3=.025),
    JP: dict(micro=.0136, db=.028, alb=.0243, cpu=.05056, gb=.00553, nat=.062, ipv4=.005, sqs=.40, s3=.025),
    DE: dict(micro=.012, db=.021, alb=.027, cpu=.04656, gb=.00511, nat=.052, ipv4=.005, sqs=.40, s3=.0245),
    US: dict(micro=.0104, db=.018, alb=.0225, cpu=.04048, gb=.004445, nat=.045, ipv4=.005, sqs=.40, s3=.023),
}


def estimate(d, vi):
    r = RATES[d['region']]
    parts = d['components']
    if 'static_site' in parts:
        return (f"Ít nhất {r['s3']} USD/tháng cho 1 GB, chưa gồm lượt xem và truyền tải." if vi else
                f"At least {r['s3']} USD/month for 1 GB, excluding requests and transfer.")
    rate = r['micro'] * {'t3.micro': 1, 't3.medium': 4, 't3.large': 8}.get(d['size'], 2)
    if 'container' in parts:
        rate = (.25*r['cpu'] + .5*r['gb']) * (1 if d['size']=='small' else 2)
    hourly = rate * d['count']
    excluded = ['lưu trữ và traffic' if vi else 'storage and traffic']
    if 'load_balancer' in parts:
        hourly += r['alb'] + 2*r['ipv4']
    else:
        hourly += r['ipv4']
    if 'nat' in parts:
        hourly += r['nat'] + r['ipv4']
    if 'database' in parts:
        hourly += r['db'] * (2 if 'database_multi_az' in parts else 1)
        excluded.append('Secrets Manager')
    if 'queue' in parts:
        excluded.append('điểm kết nối riêng SQS' if vi else 'SQS interface endpoint')
        excluded.append(f"SQS ({r['sqs']} USD/1M)")
    if 'autoscaling' in parts:
        most = d.get('max', 6)
        peak = hourly + (most - d['count']) * rate
        return ((f"Bình thường khoảng {hourly*730:.0f} USD/tháng, {peak*730:.0f} USD/tháng nếu chạy {most} server cả tháng, chưa gồm " if vi else
                 f"Normally about {hourly*730:.0f} USD/month, {peak*730:.0f} USD/month with {most} servers all month, excluding ")
                + ', '.join(excluded))
    return (f"Khoảng {hourly*730:.0f} USD/tháng, chưa gồm " if vi else
            f"About {hourly*730:.0f} USD/month, excluding ") + ', '.join(excluded)


def options(f):
    base = rules(**f)
    candidates = [base]
    if base['count']==1:
        candidates.append(rules(**{**f,'uptime':'must'}))
    # Reject alternatives that drop requirements or reduce the estimated size.
    plans = [d for d in candidates if d['size']==base['size'] and
             set(base['components'])-{'single_server'} <= set(d['components'])]
    if 'autoscaling' in base['components']:  # The same servers without growth: a fixed bill, slower in a rush.
        plans.append({**base, 'components': sorted(set(base['components']) - {'autoscaling'})})
    return plans
