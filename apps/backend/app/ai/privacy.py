import re


_PATTERNS = (
    (re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-zА-Яа-я]{2,}\b"), "[EMAIL]"),
    (re.compile(r"(?<!\d)(?:\+7|8)[\s(-]?\d{3}[)\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}(?!\d)"), "[PHONE]"),
    (re.compile(r"\b\d{10,12}\b"), "[IDENTIFIER]"),
)


def redact_personal_data(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text
