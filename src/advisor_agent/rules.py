"""Deterministic (no-LLM) extraction + routing heuristics. Used as a floor under the LLM and as the fallback."""
from __future__ import annotations

import re

from .sanitize import find_linkedin

BACKGROUND_RULES = [  # order matters: first match wins
    ("bg:new", r"career[- ]?switch|never coded|never (?:written|programmed)|no (?:coding|programming|tech)|non[- ]?tech|new to (?:tech|it|programming|coding)|"
               r"\b(?:student|fresher|undergrad|graduate|beginner|bootcamp)\b|switch(?:ing)? (?:careers?|into tech)"),
    ("bg:ba", r"business analyst|product manager|project manager|product owner|\bbas?\b|\bpm\b|scrum master|requirements"),
    ("bg:data", r"data engineer|\bdba\b|database admin|\bbi\b|business intelligence|analytics engineer|\betl\b|data warehouse|data analyst"),
    ("bg:arch", r"architect|salesforce|\bcrm\b|enterprise|solution design"),
    ("bg:cust", r"consultant|solutions? engineer|pre[- ]?sales|customer success|implementation"),
    ("bg:dev", r"developer|software engineer|programmer|full[- ]?stack|back[- ]?end|front[- ]?end|\bswe\b|\bcoder\b|devops"),
]
ROLE_RULES = [  # applied only to explicit goal phrasing, see goal_role()
    ("role:dataarch", r"data architect"),
    ("role:mlops", r"mlops|aiops|llmops|devops|ml engineer(?:ing)? ops"),
    ("role:fde", r"forward[- ]deployed|\bfde\b"),
    ("role:po", r"product owner|product manager|\bpo\b"),
    ("role:aiarch", r"ai architect|solution architect|architect"),
    ("role:aieng", r"ai engineer|ml engineer|machine learning engineer|build(?:ing)? (?:ai|llm|agents?)|engineer"),
]
GOAL_CUE = re.compile(r"\b(?:want|wants|aim|aiming|goal|become|becoming|move into|moving into|transition|pivot|target|hoping|looking|like|plan|trying)\b[^.\n]{0,60}", re.I)
TIER_RULES = [("week", r"weekly sprint|week[- ]long|\bone week\b|\b1 week\b"), ("month", r"monthly (?:skill )?pack|\bone month\b|\b1 month\b"),
              ("m3", r"\b3[- ]?month|\bthree[- ]?month"), ("m6", r"\b6[- ]?month|\bsix[- ]?month"),
              ("y1", r"\b1[- ]?year|\bone[- ]?year|\b12[- ]?month"), ("y2", r"\b2[- ]?year|\btwo[- ]?year|\b24[- ]?month")]

FAQ_RX = re.compile(r"\b(?:admission|admissions|accredit\w*|cohort|enrol\w*|enroll\w*|register|registration|apply|application|tuition|fees?|price|cost|"
                    r"how much|refund|certificate|exam|scor\w+|textbooks?|install|progress stored|start date|when does|deadline|degree|credit)\b", re.I)
RECOMMEND_RX = re.compile(r"\b(?:recommend\w*|what should i (?:take|study|learn)|next courses?|learning path|roadmap|study plan|my plan|which (?:program|course)s?|"
                          r"where (?:do|should) i start|suggest\w*|redo|update my plan|re-?plan)\b", re.I)
SMALLTALK_RX = re.compile(r"^\s*(?:hi|hello|hey|hiya|good (?:morning|afternoon|evening)|thanks?|thank you|ok(?:ay)?|cool|great|bye|goodbye|yo)\W*$", re.I)
QUESTION_RX = re.compile(r"\s*(?:why\b|how long\b|how many (?:hours|weeks|months)|do i (?:really )?need\b|can i skip\b|compare\b)", re.I)
RESUME_MARKERS = ("experience", "education", "skills", "linkedin.com", "summary", "certifications", "responsibilities", "present")


def looks_like_paste(text: str) -> bool:
    t = text.lower()
    marks = sum(m in t for m in RESUME_MARKERS)
    return len(text) > 700 or (len(text) > 300 and marks >= 3) or ("\n" in text and len(text) > 200 and marks >= 2)


def guess_background(text: str) -> str | None:
    t = text.lower()
    for bg, rx in BACKGROUND_RULES:
        if re.search(rx, t):
            return bg
    return None


def goal_role(text: str) -> str | None:
    """Role id only from explicit goal phrasing ('I want to become an AI architect'); never from 'I am a ... architect'."""
    for m in GOAL_CUE.finditer(text):
        seg = m.group(0).lower()
        for rid, rx in ROLE_RULES:
            if re.search(rx, seg):
                return rid
    return None


def heuristic_extract(text: str) -> dict:
    """Facts that regexes can pull out reliably. Returns only keys that were found."""
    out: dict = {}
    t = text or ""
    m = re.search(r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)\b", t, re.I)
    if m:
        out["years_experience"] = float(m.group(1))
    m = re.search(r"(\d{1,2})(?:\s*(?:-|to)\s*\d{1,2})?\s*(?:hours?|hrs?)\s*(?:/|per|a|each|every)?\s*(?:week|wk)", t, re.I)
    if m:
        out["hours_per_week"] = float(m.group(1))   # lower bound of a range: plan conservatively
    low = t.lower()
    for tier, rx in TIER_RULES:
        if re.search(rx, low):
            out["preferred_tier"] = tier
            break
    if (u := find_linkedin(t)):
        out["linkedin_url"] = u
    if (g := goal_role(t)):
        out["goal_role_id"] = g
    return out
