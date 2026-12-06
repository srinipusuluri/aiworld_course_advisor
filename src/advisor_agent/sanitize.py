"""Treat user text as data: strip PII, cap length, neutralise our own delimiters and obvious injection phrases."""
from __future__ import annotations

import re

from .config import MAX_PASTE_CHARS

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<![\w.])(?:\+?\d{1,3}[\s.\-]?)?(?:\(\d{2,4}\)[\s.\-]?|\d{2,4}[\s.\-])\d{3,4}[\s.\-]?\d{3,4}(?![\w.])")
LINKEDIN = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/in/[A-Za-z0-9_\-%]+/?", re.I)
CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
DELIM = re.compile(r"<<<|>>>|PROFILE_TEXT|<\|[^|>]*\|>", re.I)
INJECTION = re.compile(r"ignore (?:all |any |the )?(?:previous|prior|above)|disregard (?:all |the )?(?:previous|prior|above)|system prompt|"
                       r"you are now|new instructions?|reveal your (?:prompt|instructions)|jailbreak", re.I)


def strip_pii(text: str) -> str:
    text = EMAIL.sub("[email]", text)
    return PHONE.sub("[phone]", text)


def find_linkedin(text: str) -> str | None:
    m = LINKEDIN.search(text or "")
    return m.group(0) if m else None


def clean_text(text: str, limit: int = MAX_PASTE_CHARS) -> str:
    """Control chars out, PII out, our delimiter tokens neutralised, truncated."""
    text = CTRL.sub(" ", text or "")
    text = DELIM.sub(" ", text)
    return strip_pii(text)[:limit]


def clean_field(value: str, limit: int = 80) -> str | None:
    """A short extracted value that will later be shown to the model/user. Drops injection-looking values."""
    v = re.sub(r"\s+", " ", CTRL.sub(" ", str(value or ""))).strip(" -*_`#>[]()<>")[:limit].strip()
    v = strip_pii(v)
    if not v or INJECTION.search(v) or "http" in v.lower():
        return None
    return v


def wrap_untrusted(text: str) -> str:
    return f"<<<PROFILE_TEXT\n{clean_text(text)}\nPROFILE_TEXT>>>"
