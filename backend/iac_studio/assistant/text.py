"""Language normalization shared by routing and durable conversation context."""

import re
import unicodedata


def normal(text):
    return "".join(
        c
        for c in unicodedata.normalize("NFKD", text.casefold()).replace("đ", "d")
        if not unicodedata.combining(c)
    )


def language(text, previous="en"):
    clean = normal(text)
    if re.search(r"[àáảãạăâđêôơưỳỹ]", text.casefold()) or re.search(
        r"\b(?:toi|tui|cua|chung toi|tao|khong|xay dung|giup|nhe|nho)\b", clean
    ):
        return "vi"
    if re.search(
        r"\b(?:create|build|deploy|host|publish|i want|i need|requirements|objective|what|please|design|explain)\b", clean
    ):
        return "en"
    return previous
