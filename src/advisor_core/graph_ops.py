"""Deterministic graph operations over data/build/graph.json. No LLM, no randomness.

PREREQ rules (see kb-builder/graph.py for how edges are built):
  * `level` edges are global: they apply to every plan (Foundation < Intermediate < Advanced < Specialization).
  * `path:<role>` edges (adjacent programs in that role's ordered path) apply only when planning for that role.
  * learning_path steps for roles come from the portal's own paths/bundles, NOT from these edges (see learning_path).
  * `course-seq` edges: Course i requires Course i-1 inside its program.
"""
from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path

import networkx as nx
from networkx.readwrite import json_graph

from . import kbpaths

PROGRAM_TIERS = ("m3", "m6", "y1", "y2")
COURSE_TIERS = ("week", "month")
HOURS_PER_LESSON = 6


@lru_cache(maxsize=4)
def _load(path: str) -> nx.MultiDiGraph:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return json_graph.node_link_graph(data, edges="edges", multigraph=True, directed=True)


def load_graph(path: str | Path | None = None) -> nx.MultiDiGraph:
    """Load graph.json (cached). Treat the result as read-only."""
    p = Path(path) if path else kbpaths.kb_dir() / "graph.json"
    return _load(str(p))


# ---------- id helpers ----------
def _id(G, x: str, prefix: str) -> str:
    x = str(x).strip()
    cand = x if x.startswith(prefix + ":") else f"{prefix}:{x}"
    if cand not in G:
        raise KeyError(f"unknown {prefix}: {x}")
    return cand


def _prog(G, x):
    return _id(G, x, "program")


def _role(G, x):
    return _id(G, x, "role")


def _bg(G, x):
    return _id(G, x, "bg")


def _nodes(G, t):
    return sorted((n for n, d in G.nodes(data=True) if d["type"] == t), key=lambda n: (G.nodes[n].get("order", 0), n))


def list_roles(G=None):
    G = G or load_graph()
    return [(n, G.nodes[n]["name"]) for n in _nodes(G, "Role")]


def list_backgrounds(G=None):
    G = G or load_graph()
    return [(n, G.nodes[n]["name"]) for n in _nodes(G, "Background")]


def _role_key(G, role):
    return G.nodes[role]["key"]


def _prereq_digraph(G, role: str | None) -> nx.DiGraph:
    """Program-level prerequisite DiGraph: global `level` edges + (optionally) the role's `path:<role>` edges."""
    want = {"level"} | ({f"path:{_role_key(G, role)}"} if role else set())
    H = nx.DiGraph()
    H.add_nodes_from(_nodes(G, "Program"))
    for u, v, d in G.edges(data=True):
        if d["type"] == "PREREQ_OF" and d.get("origin") in want:
            H.add_edge(u, v)
    return H


def _role_path(G, role, tier="core"):
    items = [(d["order"], v) for _, v, k, d in G.out_edges(role, keys=True, data=True)
             if d["type"] == "PATH_THROUGH" and d["tier"] == tier]
    return [v for _, v in sorted(items)]


def _order_key(G, role):
    """Tie-break among programs whose prerequisites are satisfied: lower level first, then the role's own path order,
    then portal order. (Prerequisite edges always dominate; this only orders independent programs.)"""
    path = _role_path(G, role) if role else []
    pos = {p: i for i, p in enumerate(path)}

    def key(p):
        d = G.nodes[p]
        return (d["level_rank"], pos.get(p, 50), d["order"])
    return key


def _topo(G, H, nodes, role):
    sub = H.subgraph(nodes)
    return list(nx.lexicographical_topological_sort(sub, key=_order_key(G, role)))


# ---------- public API ----------
def prerequisites_closure(program: str, role: str | None = None, graph=None) -> list[str]:
    """All programs that must precede `program` (transitive), in a valid study order. Excludes `program`."""
    G = graph or load_graph()
    p = _prog(G, program)
    r = _role(G, role) if role else None
    H = _prereq_digraph(G, r)
    anc = nx.ancestors(H, p)
    return _topo(G, H, anc, r)


def course_prerequisites(course: str, graph=None) -> list[str]:
    """Earlier courses of the same program that precede `course` (portal: Course i requires Course i-1)."""
    G = graph or load_graph()
    H = nx.DiGraph([(u, v) for u, v, d in G.edges(data=True) if d["type"] == "PREREQ_OF" and d.get("origin") == "course-seq"])
    return sorted(nx.ancestors(H, course), key=lambda c: G.nodes[c]["index"]) if course in H else []


CURATED_PREREQ = "advisor-curated prerequisite"


def _links(G, node):
    """Guides that EXPLAIN a program/course, plus companion books / agent playbooks of its program."""
    prog = node if G.nodes[node]["type"] == "Program" else G.nodes[node]["program_id"]
    pick = lambda n, t: [{"id": u, "name": G.nodes[u]["name"], "url": G.nodes[u]["url"]}
                         for u, _, d in sorted(G.in_edges(n, data=True), key=lambda e: e[0]) if d["type"] == t]
    explains = pick(node, "EXPLAINS")
    comp = [x for x in pick(prog, "COMPANION_OF")]
    return {"guides": explains,
            "books": [x for x in comp if G.nodes[x["id"]]["type"] == "Book"],
            "agent_guides": [x for x in comp if G.nodes[x["id"]]["type"] == "AgentGuide"]}


# The portal's own planning pace: "Study 3-5 hrs/week" (admissions) and the Roles tab's "3-5 hours" option (value 4).
# Program durations (`duration`, progWeeks) are planned at that pace; the portal says "more weekly hours shorten the path".
PORTAL_PACE_HPW = 4.0


def estimate_weeks(portal_weeks, hours_per_week: float) -> list[int]:
    """Rough [min, max] calendar weeks at the student's pace: the portal's planned weeks (which assume ~3-5 h/week, midpoint
    PORTAL_PACE_HPW) scaled by PORTAL_PACE_HPW / hours_per_week. NOT lessons x 6: the portal's '~N study hours' (RP_HOURS_PER_LESSON)
    is a nominal label that contradicts its own durations (Machine Learning: 660 'hours' in 16-22 weeks)."""
    if hours_per_week is None or hours_per_week <= 0:
        raise ValueError("hours_per_week must be > 0")
    lo, hi = portal_weeks
    f = PORTAL_PACE_HPW / hours_per_week
    a = max(1, math.ceil(lo * f)) if lo > 0 else 0
    return [a, max(a, math.ceil(hi * f)) if hi > 0 else 0]


def _program_step(G, p, reason, **extra):
    courses = sorted((n for n in G.predecessors(p) if G.nodes[n]["type"] == "Course" and G.nodes[n]["program_id"] == p),
                     key=lambda n: G.nodes[n]["index"])
    d = G.nodes[p]
    return {"type": "program", "id": p, "name": d["name"], "level": d["level"], "reason": reason,
            "hours": sum(G.nodes[c]["hours"] for c in courses), "portal_weeks": list(d["weeks"]),
            "link": d["url"], "breadcrumb": d["breadcrumb"],
            "courses": [{"id": c, "name": G.nodes[c]["name"], "number": G.nodes[c]["index"] + 1, "link": G.nodes[c]["url"]}
                        for c in courses],
            **_links(G, p), **extra}


def _course_step(G, c, reason, **extra):
    d = G.nodes[c]
    return {"type": "course", "id": c, "name": d["name"], "program_id": d["program_id"],
            "program_name": G.nodes[d["program_id"]]["name"], "number": d["index"] + 1, "hours": d["hours"], "reason": reason,
            "link": d["url"], "breadcrumb": d["breadcrumb"], **_links(G, c), **extra}


def learning_path(background: str, role: str, known_programs=(), tier: str | None = None, assume_background: bool = True,
                  fast: bool | None = None, hours_per_week: float | None = None, graph=None) -> dict:
    """Plan for `background` aiming at `role` (a role id such as "aieng") or at one program (role="program:<id>").

    The PORTAL is authoritative for role plans:
      tier None  -> `steps` = the role's portal path, in the portal's order (or its portal fast path, see below)
      tier m3/m6/y1/y2 -> `steps` = EXACTLY the portal's rolePrograms bundle for the role
      tier week/month  -> `steps` = EXACTLY the bundle's courses
    Advisor-curated level prerequisites (overrides.yaml) never reorder or replace steps. Missing ones are listed in
    `recommended_first` (each reason "advisor-curated prerequisite", curated=True) as soft advice, and out-of-order bundles
    produce `order_notes`. Only for a single-program goal are the level prerequisites real steps.

    fast: None = auto (portal fast path only when the role's `fastFor` says \"experienced\" and the background matches it, fit >= 1), True = force, False = never.
    Only applies to tier=None. `path_used` states which path was used and why.
    Known programs (and what they imply) are removed from steps and reported in `skipped`. Background-assumed programs are
    skipped too (assume_background) except inside tier bundles, where they stay in steps but are flagged
    `assumed_for_background` so that steps == bundle. hours_per_week adds `estimated_weeks` (ceil(hours / pace)).
    An empty `steps` always comes with `empty_reason`.
    """
    G = graph or load_graph()
    bg = _bg(G, background)
    try:
        r = _role(G, role)
        goal_program = None
    except KeyError:
        r, goal_program = None, _prog(G, role)
    if tier is not None and tier not in PROGRAM_TIERS + COURSE_TIERS:
        raise ValueError(f"unknown tier {tier}")
    if goal_program and (tier or fast):
        raise ValueError("tier/fast require a role goal")
    if tier and fast:
        raise ValueError("fast applies to the role's own path only (tier=None)")
    if hours_per_week is not None and hours_per_week <= 0:
        raise ValueError("hours_per_week must be > 0")

    Hg = _prereq_digraph(G, None)  # global level prerequisites only; never role path edges
    known = {_prog(G, k) for k in known_programs}
    known_closure = set(known)
    for k in known:
        known_closure |= nx.ancestors(Hg, k)
    assumed = _assumed(G, bg) if assume_background else set()
    out = {"background": bg, "goal": r or goal_program, "tier": tier, "fit_score": None, "fit_curated": False, "steps": [],
           "skipped": [], "warnings": [], "recommended_first": [], "order_notes": [], "empty_reason": None,
           "path_used": None, "total_hours": 0, "recommended_first_hours": 0, "estimated_weeks": None, "portal_weeks": None}
    if r:
        fe = G.edges[bg, r, "FITS"]
        out["fit_score"], out["fit_curated"] = fe["score"], bool(fe.get("curated"))
        if out["fit_curated"]:
            out["warnings"].append("This fit score is advisor-curated (the portal has no fit data for this role); treat it as a soft guess.")
        if out["fit_score"] == 0:
            out["warnings"].append("The portal rates this background as a low fit for this role; expect extra study.")
        if bg == "bg:new" and tier in ("m3", "m6", "y2"):
            out["warnings"].append("New to tech? Check prerequisites first or consider the One-Year Undergrad Track (y1).")

    # ---- choose the plan source ----
    if goal_program:
        kind, plan = "program", [goal_program]
        reason = "single-program goal: advisor-curated level prerequisites are included as steps"
    elif tier:
        kind, plan = f"tier:{tier}", _role_path(G, r, tier)
        reason = f"portal rolePrograms bundle '{tier}' for this role (steps == bundle)"
    else:
        rd = G.nodes[r]
        fast_path = _role_path(G, r, "fast")
        # auto only for "experienced" audiences (data: fastFor text); other fast paths need fast=True so that e.g. a business
        # analyst asking for the Product Owner role gets the full portal path by default
        matches = (bg in rd.get("fast_backgrounds", []) and out["fit_score"] >= 1
                   and "experienced" in (rd.get("fast_for") or "").lower())
        if fast is True and not fast_path:
            raise ValueError(f"role {r} has no fast path")
        use_fast = bool(fast_path) and (fast is True or (fast is None and matches))
        if use_fast:
            kind, plan = "fast", fast_path
            reason = (f"portal fast path (fastFor: '{rd['fast_for']}'); " if rd["fast_for"] else "curated fast path (m3 bundle); ") + \
                ("requested explicitly" if fast else f"auto-selected because background {G.nodes[bg]['name']!r} matches")
        else:
            kind, plan = "core", _role_path(G, r, "core")
            reason = "full portal role path" + ("; fast path disabled by request" if fast is False else
                      f"; fast path not selected (fastFor: '{rd['fast_for']}')" if rd["fast_for"] else "")
    cur = bool(r and G.nodes[r].get("curated"))
    out["path_used"] = {"kind": kind, "reason": reason, "curated": cur or None, "ids": list(plan),
                        "fast_available": bool(r and _role_path(G, r, "fast")), "fast_for": G.nodes[r].get("fast_for") if r else None}

    is_course = tier in COURSE_TIERS
    progs_of = (lambda items: sorted({G.nodes[c]["program_id"] for c in items})) if is_course else (lambda items: list(items))
    plan_progs = progs_of(plan)

    def skip_reason(p):
        if p in known_closure:
            return "known" if p in known else "implied by a known program"
        if p in assumed and not tier:
            return "assumed for this background"
        return None

    # ---- steps ----
    if goal_program:
        need = {goal_program} | nx.ancestors(Hg, goal_program)
        for p in _topo(G, Hg, need, None):
            sr = skip_reason(p) or ("assumed for this background" if p in assumed else None)
            if sr:
                out["skipped"].append({"id": p, "reason": sr})
            else:
                out["steps"].append(_program_step(G, p, "target" if p == goal_program else CURATED_PREREQ,
                                                  **({} if p == goal_program else {"curated": True})))
    else:
        for it in plan:
            pid = G.nodes[it]["program_id"] if is_course else it
            sr = skip_reason(pid)
            if sr:
                out["skipped"].append({"id": it, "reason": sr})
                continue
            extra = {"assumed_for_background": True} if (tier and pid in assumed) else {}
            out["steps"].append(_course_step(G, it, "target", **extra) if is_course else _program_step(G, it, "target", **extra))
        # soft advice: curated prerequisites not part of the portal plan
        in_plan = set(plan_progs)
        pre = set()
        for p in plan_progs:
            pre |= nx.ancestors(Hg, p)
        pre = {p for p in pre if p not in in_plan}
        for p in _topo(G, Hg, pre, r):
            sr = skip_reason(p) or ("assumed for this background" if p in assumed else None)
            if sr:
                out["skipped"].append({"id": p, "reason": sr})
                continue
            req = sorted(q for q in nx.descendants(Hg, p) if q in in_plan)
            out["recommended_first"].append(_program_step(G, p, CURATED_PREREQ, curated=True, required_by=req))
        # order notes: portal lists a program before its curated prerequisite that is also in the plan
        pos = {p: i for i, p in enumerate(plan_progs)}
        for p in plan_progs:
            for q in sorted(nx.ancestors(Hg, p) & in_plan):
                if pos[q] > pos[p]:
                    out["order_notes"].append(f"Advisor note (curated, not a portal rule): {G.nodes[q]['name']} is usually studied "
                                              f"before {G.nodes[p]['name']}, but the portal lists it later.")

    out["total_hours"] = sum(x["hours"] for x in out["steps"])
    out["recommended_first_hours"] = sum(x["hours"] for x in out["recommended_first"])
    if is_course:
        tw = G.nodes[f"tier:{tier}"]["weeks"]
        out["portal_weeks"] = list(tw) if tw else None
    else:
        out["portal_weeks"] = [sum(x["portal_weeks"][i] for x in out["steps"]) for i in (0, 1)] if out["steps"] else [0, 0]
    if hours_per_week and out["portal_weeks"] and out["portal_weeks"][1] > 0:
        out["estimated_weeks"] = {"hours_per_week": hours_per_week, "weeks": estimate_weeks(out["portal_weeks"], hours_per_week),
                                  "formula": f"portal planned weeks x {PORTAL_PACE_HPW:g} / hours_per_week (portal plans for 3-5 h/week); rough estimate"}
        for x in out["steps"] + out["recommended_first"]:
            if x.get("portal_weeks"):
                x["estimated_weeks"] = estimate_weeks(x["portal_weeks"], hours_per_week)
    if not out["steps"]:
        out["empty_reason"] = "all_target_programs_already_known_or_assumed" if plan else "role_has_no_path_for_tier"
    return out


def _assumed(G, bg):
    return {v for _, v, d in G.out_edges(bg, data=True) if d["type"] == "ASSUMES"}


# ---------- gap analysis ----------
_STOP = {"and", "or", "the", "a", "of", "to", "in", "for", "with", "e", "g", "eg"}


_SYN = {r"\bml\b": "machine learning", r"\bgenai\b": "generative ai", r"\bjs\b": "javascript", r"\bts\b": "typescript"}


def _toks(s):
    s = s.lower()
    for k, v in _SYN.items():
        s = re.sub(k, v, s)
    return {t for t in re.findall(r"[a-z0-9+#/]+", s) if t not in _STOP and len(t) > 1}


def _matches(student, skill_name):
    a, b = student.lower().strip(), skill_name.lower()
    # whole-word containment only: "data" must not match "vector databases"
    if a == b or (len(a) >= 4 and (re.search(rf"\b{re.escape(a)}\b", b) or re.search(rf"\b{re.escape(b)}\b", a))):
        return True
    ta, tb = _toks(a), _toks(b)
    return bool(ta and tb) and len(ta & tb) / len(ta | tb) >= 0.34


def gap_analysis(skills, role: str | None = None, known_programs=(), graph=None) -> list[dict]:
    """For each role (or just `role`): which required skills the student covers, which are missing and which
    programs teach each missing skill (closest first). A skill also counts as covered if the student knows a
    program that teaches it."""
    G = graph or load_graph()
    roles = [_role(G, role)] if role else _nodes(G, "Role")
    known = {_prog(G, k) for k in known_programs}
    res = []
    for r in roles:
        req = sorted((v for _, v, d in G.out_edges(r, data=True) if d["type"] == "REQUIRES_SKILL"), key=lambda s: G.nodes[s]["name"])
        covered, missing = [], []
        for s in req:
            name = G.nodes[s]["name"]
            teachers = sorted({u for u, _, k, d in G.in_edges(s, keys=True, data=True)
                               if d["type"] == "TEACHES" and G.nodes[u]["type"] == "Program"},
                              key=lambda p: (G.nodes[p]["level_rank"], G.nodes[p]["order"]))
            if any(_matches(x, name) for x in skills) or (known & set(teachers)):
                covered.append(name)
            else:
                missing.append({"skill": name, "teaching_programs": teachers,
                                "note": None if teachers else "not covered by any AIVU program"})
        res.append({"role": r, "curated": bool(G.nodes[r].get("curated")), "required": len(req), "covered": covered, "missing": missing,
                    "coverage": round(len(covered) / len(req), 3) if req else 0.0})
    return res


def rank_roles(background: str, graph=None) -> list[dict]:
    """Roles for a background by FITS score desc (score 0 included last), then role order.
    Each item: {"role", "name", "score", "curated"}; curated=True means the score is advisor-made, not from the portal."""
    G = graph or load_graph()
    bg = _bg(G, background)
    items = [(v, d["score"], bool(d.get("curated"))) for _, v, d in G.out_edges(bg, data=True) if d["type"] == "FITS"]
    order = {r: i for i, r in enumerate(_nodes(G, "Role"))}
    return [{"role": v, "name": G.nodes[v]["name"], "score": sc, "curated": cu}
            for v, sc, cu in sorted(items, key=lambda x: (-x[1], order[x[0]]))]
