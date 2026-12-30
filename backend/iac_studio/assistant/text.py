"""Language normalization shared by routing and durable conversation context."""

import re
import unicodedata


def normal(text):
    return "".join(
        c
        for c in unicodedata.normalize("NFKD", text.casefold()).replace("đ", "d")
        if not unicodedata.combining(c)
    )


def answer_key(text):
    """Compare saved and current option wording without changing the original message."""
    key = re.sub(r"\bmay chu\b", "server", normal(text).strip())
    key = re.sub(r"\bkhu vuc\b", "region", key)
    return key.replace("gui thu hoac lam viec ngam", "gui email hoac chay tac vu nen")


def language(text, previous="en"):
    # Literal values and pasted Terraform are data, not language instructions.
    text = re.sub(r"```.*?```|`[^`]*`", " ", text, flags=re.S)
    text = re.split(r'(?m)^\s*(?:resource|module|provider|terraform)\s+["{]', text)[0]
    text = re.sub(r"\b\w+(?:[./-]\w+)+\b", " ", text)
    clean = normal(text).strip()
    if re.search(r"\b(?:(?:reply|respond|answer|switch) (?:in |to )?english|tra loi (?:bang )?tieng anh)\b", clean):
        return "en"
    if re.search(r"\b(?:(?:reply|respond|answer|switch) (?:in |to )?vietnamese|tra loi (?:bang )?tieng viet)\b", clean):
        return "vi"
    if re.search(r"[à-ãè-êìíò-õùúýăđĩũơưạ-ỹ]", unicodedata.normalize("NFC", text.casefold())) or re.search(
        r"\b(?:cho|cong ty|du lieu|ha tang|huan luyen|cam bien|sao luu|tai lieu|moi ngay|co san|dien dan|ban hang|truong hoc|noi bo|phong kham|khach san|tieng viet|bai tap|gui mail|gui email|nhan tin|su kien|hoi vien|tiem banh|da nang|thang ton|giu nhu cu|kho luu|toi|tui|minh|muon|cua|tao|khong|xay dung|giup|nhe|nho|chay|trien khai|"
        r"xin chao|la gi|the nao|khac nhau|giai thich|tai sao|nen chon|chi phi|bao nhieu|"
        r"khu vuc|o dau|cho biet|rieng tu|cong khai|tiep tuc|thay doi|so sanh|chuan bi|su dung|sinh|bat versioning|mot bucket|chon|ung dung|trang web|"
        r"kho chua|dat lich|thanh toan|dang ky|nhan vien|gio mo cua|moi thang|chia se|may chu|lam|cai|dung|duoc|nha|voi|gium|vay|roi|nhung)\b", clean
    ):
        return "vi"
    if re.search(
        r"\b(?:show|our|private storage|my server|fine[ -]tune an|create|generate|build|deploy|host|publish|i want|i need|requirements|objective|"
        r"what|which|where|why|how|who|is|are|does|please|design|explain|compare|tell me|can you|could you|"
        r"i would|i choose|i prefer|use|change|continue|inspect|read this|run|execute|"
        r"collect|forget|remove|sharing|booking|turn that|estimate|monthly|cost|price|hello|thanks|my website|the server|it is|this is|we need|we want)\b", clean
    ):
        return "en"
    return previous


def reply_language(messages, fallback="en"):
    # Suggested values may be bilingual or fixed by an older engine.
    options = set()
    texts = []
    for message in messages:
        if message.get("kind") == "question":
            options = {answer_key(option.get("value", "")) for option in message.get("question", {}).get("options") or []}
        elif message["role"] == "user" and answer_key(message.get("text", "")) not in options:
            if normal(message.get("text", "")).strip(' .!') not in ('create the code', 'tao code'):
                texts.append(message.get("text", ""))
    for text in reversed(texts):
        if re.search(r"\b(?:(?:reply|respond|answer|switch) (?:in |to )?(?:english|vietnamese)|tra loi (?:bang )?tieng (?:anh|viet))\b", normal(text)):
            return language(text, fallback)
    for text in texts:
        if selected := language(text, None):
            return selected
    return fallback
