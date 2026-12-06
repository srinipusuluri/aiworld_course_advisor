"""link_guard: every URL shown must be in the KB allowlist; every bolded/quoted course-like name must exist in the catalog."""
from __future__ import annotations

import re
from functools import lru_cache

from advisor_core.retrieval import catalog, valid_urls

_MD_LINK = re.compile(r"\[([^\]]*)\]\(\s*(<?)([^)\s>]+)>?[^)]*\)")
_URL = re.compile(r"https?://[^\s)\]>\"'<]+|www\.[^\s)\]>\"'<]+", re.I)
_BOLD = re.compile(r"\*\*([^*\n]{2,120})\*\*")
_QUOTED = re.compile(r"[\"“]([^\"”\n]{3,100})[\"”]")


def _canon(u: str) -> str:
    return u.rstrip(".,;:!?)\"'").rstrip("/").lower()


def allowed_url_set() -> set[str]:
    return {_canon(u) for u in valid_urls()}


def guard_links(text: str, allowed: set[str] | None = None) -> tuple[str, list[str]]:
    """Returns (clean_text, removed_urls). Markdown links with a bad target keep their label; bare bad URLs are dropped."""
    allowed = allowed if allowed is not None else allowed_url_set()
    removed: list[str] = []

    def md(m):
        label, _, url = m.groups()
        if _canon(url) in allowed:
            return m.group(0)
        removed.append(url)
        return label

    text = _MD_LINK.sub(md, text)

    def bare(m):
        url = m.group(0)
        if _canon(url) in allowed:
            return url
        removed.append(url)
        return ""

    # don't re-scan URLs that sit inside a (kept) markdown link target
    out, last = [], 0
    kept = [(m.start(3), m.end(3)) for m in _MD_LINK.finditer(text)]
    for m in _URL.finditer(text):
        if any(s <= m.start() < e for s, e in kept):
            continue
        out.append(text[last:m.start()])
        out.append(bare(m))
        last = m.end()
    out.append(text[last:])
    return re.sub(r"[ \t]+\n", "\n", "".join(out)), removed


# ---- name check ----
def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _norm(s: str) -> str:
    s = s.lower().replace("&", " and ")
    s = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+# ]+", " ", s)).strip()
    return " ".join(_stem(w) for w in s.split())


# words that may surround a real name without making it a different name ("the Machine Learning program")
_FILLER = frozenset(_norm("the a an aivu aiv portal portal's program programme course courses track path your our this that and of in on for "
                          "with to by at as is it its plus series module part").split())


@lru_cache(maxsize=2)
def _known(path_key: str) -> tuple[frozenset[str], tuple[frozenset[str], ...]]:
    c = catalog()
    names = [x["name"] for k in ("programs", "courses", "roles", "backgrounds", "tiers") for x in c[k]]
    names += [x["title"] for k in ("guides", "books", "agent_guides") for x in c[k]]
    names += [x["title"] for x in c.get("lessons", [])]
    names += [x["term"] for x in c["glossary"]]
    names += ["AI Virtual University", "AIVU", "AIVU Course Advisor", "Weekly Sprint", "Monthly Pack", "Three-Month Certificate", "Six-Month Diploma"]
    normed = frozenset(n for n in (_norm(x) for x in names) if n)
    return normed, tuple(frozenset(n.split()) - _FILLER for n in normed)


_LABEL = re.compile(r"^(?:why|first|next|then|finally|tip|note|heads up|timeline|total|time|study|estimated|start|step|free|tier|your|good|key|goal|"
                    r"course|program|level|hours?|weeks?|path|plan|recommended|open|where|how|what|quick|summary|bottom line)\b", re.I)
# un-bolded Title Case phrases that read like a course/program title ("Advanced Prompt Engineering Bootcamp")
_TITLE = re.compile(r"\b(?:[A-Z][\w+#'’.-]*|\d{3})(?:\s+(?:&|and|of|for|with|to|in|the|[A-Z][\w+#'’.-]*|\d{3}|[IVX]+)){1,8}")
_COURSEY = re.compile(r"\b(?:course|program(?:me)?|bootcamp|boot camp|masterclass|certificat\w*|certified|specializ\w*|specialis\w*|"
                      r"nanodegree|diploma|fundamentals|foundations?|essentials|mastery|academy|workshop|track|101|crash)\b", re.I)


def _is_known(n: str, known: frozenset[str], toksets: tuple[frozenset[str], ...], extra: list[str]) -> bool:
    if n in known:
        return True
    if len(n) >= 6 and any(n in k for k in known):                      # a shortened real name: "Generative AI"
        return True
    words = set(n.split())
    core = words - _FILLER
    if core and any(core <= t for t in toksets):                          # same words as a real name, reordered / trimmed
        return True
    if any(len(k) >= 4 and k in n and not (words - set(k.split()) - _FILLER) for k in known):   # real name + filler only
        return True
    return any(len(e) >= 4 and (n in e or e in n) for e in extra)         # the student's own words (current role, skills...)


def unknown_names(text: str, extra_known: list[str] | None = None) -> list[str]:
    """Course/program-like names that are not in the catalog or the student's own words:
    every bolded / quoted multi-word phrase, plus un-bolded Title Case phrases containing a course word (Bootcamp, Fundamentals, 101...)."""
    known, toksets = _known("kb")
    extra = [_norm(x) for x in (extra_known or []) if x]
    bad = []
    for m in list(_BOLD.finditer(text)) + list(_QUOTED.finditer(text)):
        raw = m.group(1).strip()
        raw = re.sub(r"^(?:course|program|module)\s*\d*\s*[:\-–]\s*", "", raw, flags=re.I)
        if raw.endswith(":") or _LABEL.match(raw) or re.search(r"\d+\s*(?:hours?|hrs?|weeks?|months?|%)", raw, re.I):
            continue
        n = _norm(raw)
        if len(n.split()) < 2 or _is_known(n, known, toksets, extra):
            continue
        bad.append(raw)
    plain = _BOLD.sub(" ", _QUOTED.sub(" ", text))
    for m in _TITLE.finditer(plain):
        raw = m.group(0).strip()
        if not _COURSEY.search(raw):
            continue
        ws = _norm(raw).split()
        # ok if some tail of the phrase is a known name ("Then Python Fundamentals"), or the phrase is only filler + course words
        if any(_is_known(" ".join(ws[i:]), known, toksets, extra) for i in range(0, max(1, len(ws) - 1))):
            continue
        if not (set(ws) - _FILLER - {_norm(w) for w in ("course", "program", "track", "certificate", "foundation", "fundamentals")}):
            continue
        bad.append(raw)
    return bad


def check(text: str, extra_known: list[str] | None = None) -> dict:
    clean, removed = guard_links(text)
    return {"text": clean, "removed_urls": removed, "unknown_names": unknown_names(clean, extra_known)}


# ---- number check ----
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_UNIT_NUM = re.compile(rf"(?:[$€£]\s?({_NUM}))|(?:\b({_NUM})(?:\s*(?:-|–|to)\s*({_NUM}))?\s*\+?\s*(?:study\s+)?(?:hours?|hrs?|weeks?|months?|years?|%))", re.I)
_PER_WEEK = re.compile(rf"\b({_NUM})(?:\s*(?:-|–|to)\s*{_NUM})?\s*(?:hours?|hrs?)\s*(?:per|a|each|every|/)\s*week", re.I)


def _f(s: str) -> float:
    return float(s.replace(",", ""))


def unsupported_numbers(text: str, facts_text: str, hours_per_week: float | None = None) -> list[str]:
    """Durations / amounts in LLM prose that are not in the facts the model was given (e.g. '16 weeks at 660 hours per week').
    `facts_text` is everything the model was allowed to use (FACTS_JSON + the student's own message)."""
    allowed = {_f(x) for x in re.findall(_NUM, facts_text or "")} | ({float(hours_per_week)} if hours_per_week else set())
    bad = []
    for m in _UNIT_NUM.finditer(text):
        vals = [_f(v) for v in m.groups() if v]
        if any(v not in allowed for v in vals):
            bad.append(m.group(0).strip())
    norm = lambda x: re.sub(r"\s*(?:-|–|to)\s*", "-", re.sub(r"\b(?:a|per|each|every|/)\s*week", "week", x.lower()))
    facts_norm = norm(facts_text or "")
    for m in _PER_WEEK.finditer(text):   # "N hours a week" is a claim about the student: must be what they said
        if re.search(r"(?:-|–|to)", m.group(0)) and norm(m.group(0)).replace("hours", "hour") in facts_norm.replace("hours", "hour"):
            continue    # a range quoted from the facts (e.g. the portal's own "3-5 hours a week" planning pace), not a claim about the student
        v = _f(m.group(1))
        if (v != float(hours_per_week)) if hours_per_week else (v > 40 or v not in allowed):
            bad.append(m.group(0).strip())
    return list(dict.fromkeys(bad))
