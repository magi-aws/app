"""Recognize explicit static hosting requirements before selecting a server template."""
import re
from .text import normal


def static_hosting(text):
    value = normal(text)
    alternatives = r'\b(?:whether|between|giua|chua ro|chua biet)\b[^.?!\n]{0,160}\b(?:static|tinh)\b[^.?!\n]{0,160}\b(?:or|hay|and)\b[^.?!\n]{0,100}\b(?:server|may chu|runtime|ung dung)\b'
    if re.search(alternatives, value):
        return False
    value = re.sub(r'\b(?:no|not|without|khong|khong can|khong dung)\s+ec2\b', '', value)
    # A size answer alone is not consent to replace a static architecture.
    if re.search(r'\bec2\b', value):
        return False
    value = re.sub(r'\b(?:no|not|without|khong)\s+(?:static|tinh)\b', '', value)
    site = bool(re.search(
        r'\b(?:static\s+(?:web\s?site|site|hosting|landing\s+page)|'
        r'(?:web\s?site|trang\s+web|landing\s+page|trang\s+gioi\s+thieu)\s+(?:toan\s+)?(?:file\s+)?tinh|'
        r'toan\s+file\s+tinh|all\s+static\s+files)\b', value))
    files = re.search(r'\bstatic\s+files\b', value) and re.search(r'\b(?:host|hosting|serve|publish|deploy)\b', value)
    if site or files:
        return True

    # A novice often describes what visitors do instead of naming the hosting
    # pattern. Only infer static hosting when the request is explicit about a
    # read-only page and rules out interactive or saved state.
    informational_page = re.search(r'\b(?:website|web\s?site|site|trang\s+web|trang\s+gioi\s+thieu)\b', value)
    view_only = re.search(r'\b(?:chi\s+(?:xem|doc|hien\s+thi)|only\s+(?:read|view|show|display)|'
                          r'just\s+(?:read|view|show|display))\b', value)
    negative_interaction = re.search(
        r'\b(?:khong|no|without)\b[^.?!\n]{0,140}\b(?:dang\s+nhap|sign\s*in|login|'
        r'tai\s+khoan|accounts?|forms?|bieu\s+mau|orders?|don\s+hang|uploads?|tai\s+len|'
        r'luu(?:\s+du\s+lieu)?|save|store|database|co\s+so\s+du\s+lieu)\b', value)
    affirmative_interaction = re.sub(r'\b(?:khong|no|without)\b[^.?!\n]{0,140}', '', value)
    affirmative_interaction = re.search(
        r'\b(?:sign\s*in|login|dang\s+nhap|form|bieu\s+mau|order|don\s+hang|'
        r'upload|tai\s+len|save|luu\s+du\s+lieu|database)\b', affirmative_interaction)
    return bool(informational_page and view_only and negative_interaction and not affirmative_interaction)
