"""Deterministic text. Everything here is built from catalog/graph facts only, so it can never hallucinate."""
from __future__ import annotations

from advisor_core import list_backgrounds
from advisor_core.retrieval import catalog

from .state import StudentProfile

PORTAL_NOTE = "For anything I can't answer here, the portal's FAQ and admissions sections are the source of truth"


def background_options() -> list[tuple[str, str]]:
    return list_backgrounds()


def role_options() -> list[tuple[str, str]]:
    return [(r["id"], r["name"]) for r in catalog()["roles"]]


def _names(profile: StudentProfile) -> tuple[str | None, str | None]:
    bg = dict(background_options()).get(profile.background_id)
    role = dict(role_options()).get(profile.goal_role_id)
    return bg, role


def intake_question(profile: StudentProfile, missing: list[str], first: bool, returning: bool = False) -> tuple[str, list[dict], str]:
    """-> (text, quick_replies, asked_slot). Asks at most two things, and only what is missing."""
    bg, role = _names(profile)
    got = []
    if bg:
        got.append(f"you come from a **{bg}** background")
    if role:
        got.append(f"you are aiming for **{role}**")
    ack = ("Got it: " + " and ".join(got) + ". ") if got else ""
    if first and not got:
        ack = ("Welcome back! " if returning else "Hi! I'm the AIVU Course Advisor. ") + \
              "I'll suggest your next courses from the AI Virtual University catalog. "
    if "background" in missing:
        opts = "\n".join(f"{i}. {n}" for i, (_, n) in enumerate(background_options(), 1))
        q = f"{ack}Which of these best describes your background? (reply with a number or in your own words)\n\n{opts}"
        if "goal" in missing:
            q += "\n\nAlso, what would you like to become or build with AI? (for example a role, or \"design AI agents\")"
        return q, [{"label": n, "value": n} for _, n in background_options()], "background"
    opts = "\n".join(f"- {n}" for _, n in role_options())
    q = (f"{ack}What are you aiming for? You can pick one of the portal's career roles, or just tell me in your own words "
         f"what you want to do with AI.\n\n{opts}")
    return q, [{"label": n, "value": n} for _, n in role_options()], "goal"


def offtopic_text() -> str:
    return ("I can only help with choosing AI Virtual University courses and learning paths, so I'll leave that one. "
            "If you tell me your background and what you want to do with AI, I'll suggest what to study next.")


def smalltalk_text(profile: StudentProfile, returning: bool, has_recs: bool) -> tuple[str, list[dict]]:
    bg, role = _names(profile)
    if returning and (bg or role):
        who = " and ".join(x for x in [f"a **{bg}**" if bg else None, f"aiming for **{role}**" if role else None] if x)
        return (f"Welcome back! Last time I had you down as {who}. Want me to refresh your plan, or has anything changed?",
                [{"label": "Refresh my plan", "value": "Please refresh my learning plan"}])
    if has_recs:
        return "Happy to help. Ask me why I picked a course, how long it takes, or about admissions.", []
    return "Hello! Tell me a bit about your background and what you want to do with AI, and I'll suggest your next courses.", \
        [{"label": n, "value": n} for _, n in background_options()]


def faq_unknown() -> str:
    root = catalog()["meta"]["portal_url"]
    return ("I don't have a reliable answer to that in my knowledge base, and I don't want to guess about admissions, fees or dates. "
            f"Please check the Admissions and FAQ sections of the portal: {root}")


def faq_text(facts: dict) -> str:
    # verbatim best chunk(s): no paraphrase, so nothing can be invented
    chunks = facts.get("faq", [])[:2]
    return "\n\n".join(c["text"].strip() for c in chunks) + f"\n\n(Source: AIVU portal FAQ / admissions.)"


def _wk(r) -> str:
    return f"{r[0]}" if r[0] == r[1] else f"{r[0]}–{r[1]}"


def _hrs(c: dict) -> str:
    pw, ew = c.get("portal_weeks"), c.get("estimated_weeks")
    if pw:
        s = f"portal duration {_wk(pw)} weeks"
        if ew and list(ew) != list(pw):
            s += f", roughly {_wk(ew)} weeks at your pace"
        return s
    return "see the portal for the duration"


def recommend_text(facts: dict) -> str:
    cards = facts["cards"]
    out = []
    role = facts.get("goal_name")
    out.append(f"Here is a path toward **{role}**:" if role else "Here are your next steps:")
    for c in cards:
        out.append(f"{c['order']}. **{c['name']}** ({c['level']}): {_hrs(c)}. {c['why']}")
    if facts.get("prerequisites"):
        out.append("\nSuggested before you start (advisor advice, not a portal rule): " + ", ".join(f"**{p}**" for p in facts["prerequisites"]) + ".")
    for w in facts.get("warnings", []):
        out.append(f"\nNote: {w}")
    if facts.get("timeline"):
        out.append(f"\nAt {facts['hours_per_week']:g} hours a week the main path is roughly {_wk(facts['timeline']['main_path_weeks'])} weeks "
                   f"(a rough estimate: the portal plans its durations for 3–5 hours a week; closest portal option: {facts['timeline']['closest_portal_tier']}).")
    else:
        out.append("\nTell me how many hours a week you can study and I'll estimate the timeline.")
    return "\n".join(out)


def followup_text(facts: dict) -> str:
    hits = facts.get("hits", [])[:3]
    if not hits:
        return ("I couldn't find that in the catalog. Could you rephrase, or name the program or course you're curious about? "
                + PORTAL_NOTE + ".")
    lines = ["Here is what the AIVU catalog says that is relevant:"]
    for h in hits:
        lines.append(f"- **{h['name']}**: {h['text'][:260].strip()}")
    return "\n".join(lines)


def links_block(cards: list[dict], prerequisites: list[dict]) -> str:
    """Deterministic 'Open in portal' + free resources. Portal links are root-mode, so we always give the breadcrumb too."""
    if not cards:
        return ""
    root = catalog()["meta"]["portal_url"]
    lines = ["", f"**Open in portal:** [AIVU portal]({root}). Deep links aren't available yet, so look under:"]
    for c in cards + prerequisites:
        lines.append(f"- {c['name']}: {c['breadcrumb']}")
    free = {}
    for c in cards + prerequisites:
        for g in c.get("guides", []):
            free[g["url"]] = ("Free guide", g["name"])
        for b in c.get("books", [])[:1]:
            free[b["url"]] = ("Free book", b["name"])
    if free:
        lines.append("\n**Free reading:**")
        lines += [f"- {kind}: [{name}]({url})" for url, (kind, name) in list(free.items())[:4]]
    return "\n".join(lines)
