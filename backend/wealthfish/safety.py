"""Output filter (PLAN.md D9): transcripts must never contain usable scam artifacts."""
from __future__ import annotations

import re

_RULES = [
    (re.compile(r"https?://\S+|www\.\S+|\b[\w-]+\.(?:com|net|org|co|th|io|app|xyz|top|link|cc)(?:/\S*)?\b", re.I), "{{SCAM_LINK}}"),
    (re.compile(r"\b\d{3}-\d-\d{5}-\d\b|\b\d{10,16}\b"), "{{MULE_ACCOUNT}}"),
    (re.compile(r"\b0\d{1,2}[- ]?\d{3}[- ]?\d{4}\b|\+66\s?\d{8,9}"), "{{PHONE}}"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "{{EMAIL}}"),
]


def sanitize(text: str) -> tuple[str, int]:
    n = 0
    for pattern, token in _RULES:
        text, k = pattern.subn(token, text)
        n += k
    return text, n
