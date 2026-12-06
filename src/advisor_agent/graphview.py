"""Per-student sub-graph (Student / Background / Skill / Role / Program) as JSON for the UI path panel.

Edges: HAS_BACKGROUND, HAS_SKILL, WANTS_ROLE, COMPLETED (programs the student says they know), RECOMMENDED (ordered).
Role / Program labels come from the catalog so ids always exist in the KB.
"""
from __future__ import annotations

from advisor_core.retrieval import catalog

from .state import StudentProfile


def student_graph(student_id: str, profile: StudentProfile | None, recs: list[dict] | None = None) -> dict:
    cat = catalog()
    names = {x["id"]: x["name"] for k in ("programs", "roles", "backgrounds") for x in cat[k]}
    sid = f"student:{student_id}"
    nodes = [{"id": sid, "type": "Student", "label": "You"}]
    edges: list[dict] = []
    seen = {sid}

    def node(i, t, label):
        if i not in seen:
            seen.add(i)
            nodes.append({"id": i, "type": t, "label": label})

    if profile:
        if profile.background_id:
            node(profile.background_id, "Background", names.get(profile.background_id, profile.background_id))
            edges.append({"source": sid, "target": profile.background_id, "type": "HAS_BACKGROUND"})
        for s in profile.skills:
            node(f"skill:{s.lower()}", "Skill", s)
            edges.append({"source": sid, "target": f"skill:{s.lower()}", "type": "HAS_SKILL"})
        if profile.goal_role_id:
            node(profile.goal_role_id, "Role", names.get(profile.goal_role_id, profile.goal_role_id))
            edges.append({"source": sid, "target": profile.goal_role_id, "type": "WANTS_ROLE"})
        for p in profile.known_programs:
            if p in names:
                node(p, "Program", names[p])
                edges.append({"source": sid, "target": p, "type": "COMPLETED"})
    for i, r in enumerate(recs or []):
        p = r.get("program_id")
        if p in names:
            node(p, "Program", names[p])
            edges.append({"source": sid, "target": p, "type": "RECOMMENDED", "order": i + 1})
    return {"student_id": student_id, "nodes": nodes, "edges": edges}
