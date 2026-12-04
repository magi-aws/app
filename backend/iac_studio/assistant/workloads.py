"""Recognize explicit static hosting requirements before selecting a server template."""
import re
from .text import normal


def static_hosting(text):
    value = normal(text)
    alternatives = r'\b(?:whether|between|giua|chua ro|chua biet)\b[^.?!\n]{0,160}\b(?:static|tinh)\b[^.?!\n]{0,160}\b(?:or|hay|and)\b[^.?!\n]{0,100}\b(?:server|runtime|ung dung)\b'
    if re.search(alternatives, value):
        return False
    value = re.sub(r'\b(?:no|not|without|khong|khong can|khong dung)\s+ec2\b', '', value)
    # A size answer alone is not consent to replace a static architecture.
    if re.search(r'\bec2\b', value):
        return False
    value = re.sub(r'\b(?:no|not|without|khong)\s+(?:static|tinh)\b', '', value)
    site = bool(re.search(
        r'\b(?:static\s+(?:web\s?site|site|hosting|landing\s+page)|'
        r'(?:web\s?site|trang\s+web|landing\s+page)\s+(?:toan\s+)?(?:file\s+)?tinh|'
        r'toan\s+file\s+tinh|all\s+static\s+files)\b', value))
    files = re.search(r'\bstatic\s+files\b', value) and re.search(r'\b(?:host|hosting|serve|publish|deploy)\b', value)
    return bool(site or files)
