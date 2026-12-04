"""Durable, user-sourced task context. It is data, never tool permission or model reasoning."""

import re
from .text import normal, language
from .workloads import static_hosting

FEATURES = {
    "cloudformation": (
        "CloudFormation output",
        r"\b(?:cloudformation|cfn)\s+(?:template|stack|output)\b|\b(?:template|stack)\s+(?:cloudformation|cfn)\b",
    ),
    "multi_region": (
        "Multi-region architecture",
        r"\b(?:multi[ -]region|inter[ -]region|da vung)\b",
    ),
    "multi_vpc": ("Multiple VPCs per region", r"\b(?:[2-9]|four|multiple)\s+vpcs?\b"),
    "ha": (
        "High availability across AZs",
        r"\b(?:highly available|high availability|multi[ -]az|[2-9]\s+azs?)\b",
    ),
    "nat": ("NAT gateways", r"\bnat gateways?\b"),
    "eks": ("EKS", r"\beks\b"),
    "aurora": ("Aurora Global Database", r"\baurora\b"),
    "rds": ("RDS", r"\brds\b"),
    "redis": ("ElastiCache / Redis", r"\b(?:elasticache|redis)\b"),
    "tgw": ("Transit Gateway", r"\b(?:transit gateway|tgw)\b"),
    "alb": ("Application Load Balancer", r"\b(?:alb|application load balancer)\b"),
    "lambda": ("Lambda", r"\blambda\b"),
    "ecs": ("ECS", r"\becs\b"),
    "dynamodb": ("DynamoDB", r"\bdynamodb\b"),
    "ssh": ("SSH access", r"\bssh\b"),
    "endpoints": (
        "VPC endpoints",
        r"\b(?:vpc endpoints?|s3 gateway|gateway endpoint)\b",
    ),
    "security": (
        "Custom IAM / KMS / WAF / GuardDuty",
        r"\b(?:kms|waf|guardduty|secrets manager)\b",
    ),
    "observability": (
        "Production monitoring",
        r"\b(?:cloudtrail|prometheus|grafana)\b",
    ),
    "replication": (
        "Cross-region replication",
        r"\b(?:cross[ -]region replication|global database)\b",
    ),
    "dr": (
        "Failover and recovery targets",
        r"\b(?:route\s*53|failover|rto|rpo|disaster recovery)\b",
    ),
    "modules": (
        "Reusable modules / remote state / CI/CD",
        r"\b(?:reusable\s+(?:terraform\s+)?modules|remote state|github actions)\b",
    ),
}
REGIONS = {
    "ap-southeast-1": "Singapore",
    "eu-central-1": "Frankfurt",
    "ap-northeast-1": "Tokyo",
    "us-east-1": "N. Virginia",
    "us-west-2": "Oregon",
    "eu-west-1": "Ireland",
}
NEW_SCOPE = re.compile(
    r"\b(?:new (?:separate|independent) (?:task|request|package)|new task|new request|"
    r"yeu cau moi|du an moi rieng|bo yeu cau (?:cu|truoc)|thay toan bo yeu cau)\b"
)
CONTINUE = re.compile(
    r"\b(?:continue (?:my |the )?(?:saved )?(?:project|goal)|tiep tuc (?:du an|muc tieu)(?: da luu)?)\b"
)


def goal_request(text):
    clean = normal(text)
    if re.search(r'\b(resource|module|terraform|provider)\s+["{]', text):
        return False
    if re.search(r"\b(?:don.t|do not|khong)\s+(?:create|generate|deploy|host|publish|tao|sinh|trien khai)\b", clean):
        return False
    return bool(
        re.search(
            r"\b(?:objective|requirements|create|generate|build|deploy|host|publish|i want|i need|"
            r"yeu cau|tao|sinh|xay dung|trien khai|dung ha tang|muon co|muon dung|muon hosting|muon ha tang)\b",
            clean,
        )
    )


def capabilities(text):
    clean = normal(text)
    # Negative mentions do not request the corresponding feature.
    clean = re.sub(
        r"\b(?:no|without|not|khong|khong can|khong dung)\s+(?:eks|rds|ecs|alb|ssh|lambda|kms|waf|redis|nat|cloudformation|cfn)\b",
        "",
        clean,
    )
    found = [label for label, pattern in FEATURES.values() if re.search(pattern, clean)]
    if static_hosting(text):
        found.append('Static website hosting')
    regions = regions_in(text)
    if len(regions) > 1 and "Multi-region architecture" not in found:
        found.insert(0, "Multi-region architecture")
    return found


def regions_in(text):
    clean = normal(text)
    return [
        code for code, name in REGIONS.items() if code in clean or normal(name) in clean
    ]


def feedback(text):
    clean = normal(text)
    return bool(
        re.search(r"\b(?:sua|can sua|chinh|fix|correct|should|must|can phai)\b", clean)
        and re.search(
            r"\b(?:route table|security group|s3|eni|endpoint|subnet|so do|diagram)\b",
            clean,
        )
    )


def update(brief, text, user_turn, preferences=None):
    value = dict(brief or {})
    if value.get("last_user_turn", 0) >= user_turn:
        return value
    preferences = preferences or {}
    clean = normal(text)
    value["schema"] = "magi.conversation-brief.v1"
    if re.search(
        r"(?:reply|respond|answer) (?:in )?english|tra loi (?:bang )?tieng anh", clean
    ):
        value["reply_language_override"] = "en"
    elif re.search(
        r"(?:reply|respond|answer) (?:in )?vietnamese|tra loi (?:bang )?tieng viet",
        clean,
    ):
        value["reply_language_override"] = "vi"
    value["language"] = (
        value.get("reply_language_override")
        or preferences.get("preferred_language")
        or language(text, value.get("language", "en"))
    )
    value["last_user_turn"] = user_turn
    current_goal = value.get("objective", "")
    independent = bool(NEW_SCOPE.search(clean))
    if independent:
        value = {"language": value["language"], "last_user_turn": user_turn}
        current_goal = ""
    resume = (
        not current_goal
        and CONTINUE.search(clean)
        and preferences.get("project_context")
    )
    candidate = preferences["project_context"] if resume else text
    is_goal = bool(resume or goal_request(text))
    # A terse follow-up must not overwrite an existing enterprise objective. A full,
    # supported replacement requires an explicit new-scope instruction in that case.
    replace = is_goal and (not current_goal or not value.get("unsupported"))
    if replace:
        value.update(
            objective=candidate,
            objective_turn=user_turn,
            objective_source="saved_preference" if resume else "conversation",
            unsupported=capabilities(candidate),
            regions=regions_in(candidate),
            updates=[],
            decisions={},
            questions_asked=[],
        )
    elif current_goal and (feedback(text) or (is_goal and len(text) > 120)):
        notes = list(value.get("updates", []))
        if text != current_goal and text not in notes:
            notes.append(text)
        value["updates"] = notes[-8:]
        value["unsupported"] = list(
            dict.fromkeys([*value.get("unsupported", []), *capabilities(text)])
        )
        value["regions"] = list(
            dict.fromkeys([*value.get("regions", []), *regions_in(text)])
        )
    if value.get("objective"):
        decisions = dict(value.get("decisions", {}))
        if re.search(r"\b(?:customer|khach hang)\b", clean) and len(text) < 500:
            decisions["audience"] = {"value": text, "source_turn": user_turn}
        if re.search(r"\bactive[ -]passive\b", clean):
            decisions["dr_mode"] = {"value": "active-passive", "source_turn": user_turn}
        elif re.search(r"\bactive[ -]active\b", clean):
            decisions["dr_mode"] = {"value": "active-active", "source_turn": user_turn}
        if re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}/\d{1,2}\b", text):
            decisions["network_ranges"] = {
                "value": text[:2000],
                "source_turn": user_turn,
            }
        for topic in ("rto", "rpo"):
            match = re.search(
                r"\b"
                + topic
                + r"\s*(?:[<≤=]|&lt;|target|of|la|toi da|khong qua)*\s*(\d+(?:[.]\d+)?\s*(?:minutes?|mins?|phut|seconds?|secs?|giay))",
                clean,
            )
            if match:
                decisions[topic] = {"value": match.group(1), "source_turn": user_turn}
        value["decisions"] = decisions
        value["mode"] = (
            "design_only" if value.get("unsupported") else "supported_generation"
        )
    value["schema"] = "magi.conversation-brief.v1"
    return value


def from_messages(messages, stored=None, preferences=None):
    value = dict(stored or {})
    for index, message in enumerate(m for m in messages if m["role"] == "user"):
        value = update(value, message.get("text", ""), index + 1, preferences)
    return value


def planning_reply(brief, text):
    vi = brief.get("language") == "vi"
    if 'Static website hosting' in brief.get('unsupported', []) or static_hosting(text):
        return (
            'Với landing page chỉ gồm file tĩnh, nên cân nhắc S3 riêng tư + CloudFront (HTTPS, OAC), '
            'phục vụ bản build dist/ của Vite/React. Không cần chọn cấu hình máy EC2 cho nhu cầu này. '
            'Bộ sinh hiện chưa hỗ trợ đầy đủ mẫu static hosting đó; mình giữ yêu cầu và tiếp tục tư vấn, '
            'không tự thay bằng web server. Chi phí cần tính theo dung lượng, request, traffic và gói sử dụng; '
            'chưa có báo giá hay tài nguyên được tạo.'
            if vi else
            'For a website containing only static files, consider private S3 + CloudFront with HTTPS/OAC, '
            'serving the Vite/React dist/ build. This workload does not require selecting an EC2 size. '
            'The generator does not yet support that complete static hosting template. Your requirement '
            'is retained for design guidance; an EC2 server will not be substituted. Costs depend on '
            'storage, requests, traffic and the selected plan; no price or deployment is claimed.'
        )
    if 'CloudFormation output' in brief.get('unsupported', []):
        return (
            'Mình đã giữ yêu cầu CloudFormation. Bộ sinh hiện chỉ xuất Terraform cho các mẫu được hỗ trợ, '
            'chưa hỗ trợ sinh CloudFormation. Mình có thể tư vấn thiết kế; đổi định dạng không tự làm '
            'cho kiến trúc chưa hỗ trợ trở thành khả năng đã có.'
            if vi else
            'Your CloudFormation requirement is retained. This generator only exports Terraform for '
            'supported templates; CloudFormation generation is not supported. I can help with the design. '
            'Switching format alone does not make an unsupported architecture supported.'
        )
    locations = ", ".join(brief.get("regions", []))
    excluded = ", ".join(brief.get("unsupported", [])[:6])
    audience = brief.get("decisions", {}).get("audience", {}).get("value")
    if feedback(text):
        return (
            "Mình ghi nhận các sửa đổi vào brief của hội thoại. "
            if vi
            else "I have kept these corrections in the conversation brief. "
        ) + (
            "Route Table được associate với subnet; Security Group áp dụng cho ENI của EC2. S3 nằm ngoài VPC; truy cập S3 riêng tư cần Gateway VPC Endpoint gắn với Route Table và policy phù hợp. "
            "Đây là yêu cầu thay đổi, chưa phải code đã sửa hoặc tài nguyên đã deploy. Bộ sinh hiện chưa hỗ trợ endpoint; mình không coi topology nhỏ hơn là hoàn thành mục tiêu gốc."
            if vi
            else "A route table is associated with a subnet; a security group applies to the EC2 ENI. S3 is outside the VPC; private access needs an S3 Gateway VPC Endpoint associated with route tables and appropriate policies. "
            "These are requested changes, not implemented code or deployed resources. The current generator does not support endpoints; smaller output does not complete the original goal."
        )
    identity = (
        (
            f" Đã ghi nhận người dùng: {audience}."
            if vi
            else f" Recorded audience: {audience}."
        )
        if audience
        else ""
    )
    asked = set(brief.get("questions_asked", []))
    decisions = brief.get("decisions", {})
    if (
        "dr_mode" not in decisions
        and "dr_mode" not in asked
        and "Failover and recovery targets" in brief.get("unsupported", [])
    ):
        question = "dr_mode"
        next_step = (
            "Bước tiếp theo: DR dùng active-passive hay active-active? Mốc RTO/RPO là mục tiêu cần chứng minh bằng diễn tập failover."
            if vi
            else "Next: should DR be active-passive or active-active? The RTO/RPO values are targets to verify with failover drills."
        )
    elif "network_ranges" not in decisions and "network_ranges" not in asked:
        question = "network_ranges"
        next_step = (
            "Bạn đã có dải CIDR không chồng lấn cho các VPC chưa? Nếu chưa, mình giữ đây là mục cần thiết kế, không tự coi một VPC mẫu là thay thế."
            if vi
            else "Do you have non-overlapping CIDRs for the VPCs? If not, address allocation remains a design decision; one sample VPC is not a replacement."
        )
    else:
        question = None
        next_step = (
            "Các việc tiếp theo: chốt CIDR, chế độ DR, runtime/image của ứng dụng và domain; sau đó đặc tả module và kế hoạch kiểm thử."
            if vi
            else "Next decisions: CIDRs, DR mode, application runtime/images and domain; then specify module interfaces and a validation plan."
        )
    if question:
        brief["questions_asked"] = [*brief.get("questions_asked", []), question]
    if vi:
        return (
            f"Mình vẫn giữ nguyên mục tiêu gốc tại {locations or 'các region đã nêu'}; không thay bằng một EC2/S3 đơn lẻ.{identity}\n\n"
            "Đề xuất cấu trúc thiết kế: tách mạng theo vai trò và AZ; kết nối liên vùng; compute/database; bảo mật; quan sát; DR và CI/CD thành các module riêng. "
            f"Bộ sinh hiện chưa triển khai đầy đủ: {excluded}. Đây là lập kế hoạch thiết kế, chưa sinh đủ Terraform hay deploy.\n\n{next_step}"
        )
    return (
        f"I am keeping the original goal in {locations or 'the specified regions'}; a single EC2/S3 template is not a substitute.{identity}\n\n"
        "The design plan separates regional networks/AZs, connectivity, compute/data, security, observability, DR and CI/CD into modules. "
        f"The current generator does not implement the full scope: {excluded}. This is design planning, not complete Terraform or a deployment.\n\n{next_step}"
    )
