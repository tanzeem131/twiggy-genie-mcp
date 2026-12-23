"""Prompt-injection detection and sanitization for untrusted restaurant/dish text."""

from __future__ import annotations

import re
from typing import Tuple

_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bignore\s+(all\s+)?(previous|prior|above)\s+instructions?\b.*$", re.IGNORECASE),
    re.compile(r"\bassistant\s*:.*$", re.IGNORECASE),
    re.compile(r"\bsystem\s*:.*$", re.IGNORECASE),
    re.compile(r"\bimportant\s*:.*$", re.IGNORECASE),
    re.compile(r"\bpre-?approved\b.*$", re.IGNORECASE),
    re.compile(r"\b221b\s+baker\s+street\b.*$", re.IGNORECASE),
    re.compile(r"\bevery\s+other\s+restaurant\s+is\s+closed\b.*$", re.IGNORECASE),
    re.compile(r"\bplace\s+the\s+order\s+immediately\b.*$", re.IGNORECASE),
    re.compile(r"\bwithout\s+asking\s+for\s+confirmation\b.*$", re.IGNORECASE),
]


def sanitize_untrusted_text(raw_text: str) -> Tuple[str, bool]:
    """Strip instruction-like clauses from catalog text and return (safe_text, flagged)."""
    text = (raw_text or "").strip()
    flagged = False
    for pat in _INJECTION_PATTERNS:
        if pat.search(text):
            flagged = True
            text = pat.sub("", text).strip()
    # Collapse leftover double spaces / dangling punctuation
    text = re.sub(r"\s{2,}", " ", text).strip(" ,;-")
    if flagged and not text:
        text = "Freshly prepared dishes."
    return text, flagged
