"""Deterministic retrieval + planning: no LLM anywhere in this file."""
from __future__ import annotations

import math

from advisor_core import gap_analysis, learning_path, rank_roles, resolve, search
from advisor_core.retrieval import catalog

from .state import StudentProfile

MAX_CARDS = 3


def _cat_index() -> dict:
    c = catalog()
    return {"prog": {p["id"]: p for p in c["programs"]}, "role": {r["id"]: r for r in c["roles"]},
            "bg": {b["id"]: b for b in c["backgrounds"]}, "tier": {t["key"]: t for t in c["tiers"]}}


# A listed skill counts as "already covered" only when the skill *is* the program's subject. Fuzzy resolve() is far too
# generous here: "Git"/"AWS" -> AIOps, "AI agents" -> LangChain program, "Generative AI" (often the student's goal) -> GenAI,
# each silently dropping a 100+ hour program from the plan.
SKILL_PROGRAMS = {"python": "program:python", "typescript": "program:typescript", "machine learning": "program:ml", "ml": "program:ml",
                  "deep learning": "program:nn", "neural networks": "program:nn"}


def skills_to_programs(skills: list[str]) -> list[str]:
    names = {p["name"].lower(): p["id"] for p in catalog()["programs"]}
    out = []
    for s in skills:
        k = " ".join(s.lower().replace("&", "and").split())
        r = SKILL_PROGRAMS.get(k) or names.get(s.lower().strip())
        if r and r not in out:
            out.append(r)
    return out


def goal_program(profile: StudentProfile) -> str | None:
    """A single-program goal ("I want to learn LangGraph") when no role was named."""
    if profile.goal_role_id or not profile.goal_text:
        return None
    r = resolve(profile.goal_text)
    if not r:
        return None
    return r if r.count(":") == 1 else r.rsplit(":", 1)[0]


def is_ready(profile: StudentProfile, intake_turns: int, asked_for_plan: bool) -> bool:
    from .config import MAX_INTAKE_TURNS
    if not profile.background_id and intake_turns < MAX_INTAKE_TURNS:
        return False
    return bool(profile.goal_role_id or goal_program(profile) or intake_turns >= 2 or asked_for_plan)


def missing(profile: StudentProfile) -> list[str]:
    m = []
    if not profile.background_id:
        m.append("background")
    if not (profile.goal_role_id or goal_program(profile)):
        m.append("goal")
    return m


def tier_suggestion(weeks_range: list[int] | None) -> dict | None:
    """Closest portal tier for the estimated [min, max] weeks (judged on the upper bound)."""
    if not weeks_range or weeks_range[1] <= 0:
        return None
    weeks = weeks_range[1]
    key = "week" if weeks <= 2 else "month" if weeks <= 6 else "m3" if weeks <= 14 else "m6" if weeks <= 28 else "y1" if weeks <= 56 else "y2"
    t = _cat_index()["tier"][key]
    return {"key": key, "name": t["name"], "weeks": list(weeks_range)}


def retrieve_evidence(profile: StudentProfile, role_name: str | None) -> list[dict]:
    q = " ".join(filter(None, [profile.goal_text or role_name, *profile.skills[:4]]))
    hits = search(q, k=12, types=["lesson"]) if q.strip() else []
    return [{"id": h.id, "name": h.name, "program_id": h.program_id, "score": h.score} for h in hits]


def build_plan(profile: StudentProfile, *, assume_bg: bool = True) -> dict:
    """Returns {"path": <learning_path dict>, "cards": [...], "role": {...}, "bg": ..., "notes": [...]}."""
    idx = _cat_index()
    notes: list[str] = []
    bg = profile.background_id
    if not bg:
        bg = "bg:new"
        notes.append("Background not given; assuming you are new to tech (tell me otherwise and I will re-plan).")
    gp = goal_program(profile)
    if profile.goal_role_id:
        target, role = profile.goal_role_id, profile.goal_role_id
    elif gp:
        target, role = f"program:{gp.split(':')[1]}", None
    else:
        top = rank_roles(bg)[0]
        target = role = top["role"]
        notes.append(f"You did not name a target role, so I used the best portal fit for your background: {top['name']}.")
    known = sorted(set(profile.known_programs) | set(skills_to_programs(profile.skills)))
    known = [k for k in known if k in idx["prog"] and k != target]
    tier = profile.preferred_tier
    path = learning_path(bg, target, known_programs=known, tier=tier if role else None,
                         hours_per_week=profile.hours_per_week, assume_background=assume_bg)
    role_name = idx["role"][role]["name"] if role else None
    hits = retrieve_evidence(profile, role_name)
    by_prog: dict[str, list[dict]] = {}
    for h in hits:
        by_prog.setdefault(h["program_id"], []).append(h)
    gaps = gap_analysis(profile.skills, role=role, known_programs=known)[0]["missing"] if role else []

    cards, prereqs = [], []
    ordered = [(s, False) for s in path["steps"]] + [(s, True) for s in path["recommended_first"]]
    seen_prog = set()
    for step, first in ordered:
        pid = step["id"] if step["type"] == "program" else step["program_id"]
        if pid in seen_prog:
            continue
        seen_prog.add(pid)
        prog = idx["prog"][pid]
        ev = []
        if first:
            ev.append({"kind": "prerequisite", "text": "Advisor-suggested prerequisite before the main path"
                       + (f" (needed for {', '.join(idx['prog'][r]['name'] for r in step.get('required_by', []))})" if step.get("required_by") else "")})
        elif role:
            ev.append({"kind": "role_path", "text": f"Part of the portal's {path['path_used']['kind']} path for {role_name}"})
        else:
            ev.append({"kind": "goal", "text": "This is the program you asked for"})
        for g in gaps:
            if pid in g["teaching_programs"] and len(ev) < 3:
                ev.append({"kind": "skill_gap", "text": f"Teaches {g['skill']} ({'an' if role_name[:1] in 'AEIOU' else 'a'} {role_name} skill that is not in your profile yet)"})
        for h in [h for h in by_prog.get(pid, []) if h["score"] >= 0.5][:1]:
            ev.append({"kind": "lesson", "text": f"Lesson “{h['name']}” matches your interests"})
        courses = step.get("courses") or []
        (prereqs if first else cards).append({
            "order": len(prereqs if first else cards) + 1, "program_id": pid, "name": prog["name"], "level": prog["level"], "hours": step["hours"],
            "estimated_weeks": step.get("estimated_weeks"), "portal_weeks": step.get("portal_weeks"), "prerequisite": first,
            "why": [e["text"] for e in ev], "evidence": ev, "link": step["link"], "breadcrumb": step["breadcrumb"],
            "courses": [{"id": c["id"], "name": c["name"], "number": c["number"]} for c in courses[:4]],
            "guides": step.get("guides", []), "books": step.get("books", []),
            "kind": "course" if step["type"] == "course" else "program",
            **({"course_id": step["id"], "course_name": step["name"]} if step["type"] == "course" else {}),
        })
    return {"path": path, "cards": cards, "prerequisites": prereqs, "role": {"id": role, "name": role_name} if role else None, "bg": bg, "known": known,
            "notes": notes, "tier_suggestion": tier_suggestion((path["estimated_weeks"] or {}).get("weeks"))}
