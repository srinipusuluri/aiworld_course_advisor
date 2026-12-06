import itertools
import networkx as nx
import pytest
from advisor_core import graph_ops as go, kbpaths


def test_no_orphans(G):
    iso = [n for n in G if G.degree(n) == 0]
    assert not iso, iso


def test_node_types_present(G):
    types = {d["type"] for _, d in G.nodes(data=True)}
    assert types == {"Program", "Course", "Lesson", "Skill", "Role", "Background", "Tier", "Guide", "Book", "AgentGuide"}


def test_every_lesson_and_course_has_parent(G):
    for n, d in G.nodes(data=True):
        if d["type"] in ("Lesson", "Course"):
            assert any(e["type"] == "PART_OF" for v in G.successors(n) for e in G.get_edge_data(n, v).values())


def test_prereq_acyclic_in_every_scope(G):
    for role in [None] + [k for k, _ in go.list_roles(G)]:
        H = go._prereq_digraph(G, role)
        assert nx.is_directed_acyclic_graph(H), role
    allp = nx.DiGraph([(u, v) for u, v, d in G.edges(data=True) if d["type"] == "PREREQ_OF"])
    assert nx.is_directed_acyclic_graph(allp)


def test_level_rule(G):
    for u, v, d in G.edges(data=True):
        if d["type"] == "PREREQ_OF" and G.nodes[u]["type"] == "Program":
            assert G.nodes[u]["level_rank"] <= G.nodes[v]["level_rank"], (u, v)


def test_nonfoundation_programs_have_prereq_or_documented_entry(G):
    entries = {"program:governance", "program:product"}  # documented entry points (overrides.yaml)
    H = go._prereq_digraph(G, None)
    for p in H:
        if G.nodes[p]["level_rank"] > 0 and p not in entries:
            assert H.in_degree(p) > 0, p


def test_fits_scores(G):
    scores = [d["score"] for _, _, d in G.edges(data=True) if d["type"] == "FITS"]
    assert len(scores) == 36 and set(scores) <= {0, 1, 2}


def test_prerequisites_closure(G):
    assert go.prerequisites_closure("math") == []
    c = go.prerequisites_closure("advai")
    assert c.index("program:ml") < c.index("program:genai") and "program:python" in c
    assert go.prerequisites_closure("agents", role="aieng") == go.prerequisites_closure("agents")  # nothing role-specific missing
    assert "program:typescript" in go.prerequisites_closure("genai", role="fde")
    assert "program:typescript" not in go.prerequisites_closure("genai", role="aieng")


def _pos(path):
    return {s["id"]: i for i, s in enumerate(path["steps"])}


ROLES = ["aieng", "dataarch", "po", "fde", "aiarch", "mlops"]
BG = ["dev", "data", "ba", "arch", "cust", "new"]


@pytest.mark.parametrize("bg,role", list(itertools.product(BG, ROLES)))
def test_every_background_role_path(G, bg, role):
    r = go.learning_path(bg, role, fast=False)
    assert r["steps"], r  # none of the 36 combos is empty when nothing is known
    # portal path is authoritative: steps are the portal path in portal order minus skipped (assumed) programs
    portal = go._role_path(G, f"role:{role}")
    skipped = {x["id"] for x in r["skipped"]}
    assert [s["id"] for s in r["steps"]] == [p for p in portal if p not in skipped]
    for x in r["recommended_first"]:
        assert x["reason"] == "advisor-curated prerequisite" and x["curated"] is True and x["id"] not in portal
    assert r["fit_score"] == G.edges[f"bg:{bg}", f"role:{role}", "FITS"]["score"]
    assert r["path_used"]["kind"] == "core"
    assert r["fit_curated"] == (role == "mlops")


def test_known_programs_skipped_with_implied(G):
    full = go.learning_path("new", "aieng", assume_background=False)
    assert "program:python" in _pos(full)
    r = go.learning_path("new", "aieng", known_programs=["genai"])
    ids = [s["id"] for s in r["steps"]]
    assert "program:genai" not in ids and "program:ml" not in ids and "program:python" not in ids  # implied by genai
    assert {"program:genai", "program:ml"} <= {x["id"] for x in r["skipped"]}
    assert "program:agents" in ids


def test_all_known_gives_documented_empty(G):
    r = go.learning_path("dev", "po", known_programs=["product", "ml", "genai", "governance"])
    assert r["steps"] == [] and r["empty_reason"]


def test_background_assumption(G):
    dev = go.learning_path("dev", "aieng")
    new = go.learning_path("new", "aieng")
    assert "program:python" not in _pos(dev) and any(x["id"] == "program:python" for x in dev["skipped"])
    assert "program:python" in _pos(new)
    assert "program:python" in _pos(go.learning_path("dev", "aieng", assume_background=False))


def test_tiers(G):
    w = go.learning_path("dev", "aieng", tier="week")
    assert [s["id"] for s in w["steps"]] == ["program:genai:c2"] and w["steps"][0]["type"] == "course"
    assert any(s["id"] == "program:ml" for s in w["recommended_first"])
    assert all(x["reason"] == "advisor-curated prerequisite" for x in w["recommended_first"])
    m = go.learning_path("dev", "aieng", tier="m6")
    ids = [s["id"] for s in m["steps"]]
    assert ids.index("program:genai") < ids.index("program:langchain")
    y1 = go.learning_path("new", "mlops", tier="y1")
    assert [s["id"] for s in y1["steps"]][-1] == "program:aiops"
    with pytest.raises(ValueError):
        go.learning_path("dev", "aieng", tier="bogus")


def test_program_goal(G):
    r = go.learning_path("new", "program:advai")
    ids = [s["id"] for s in r["steps"]]
    assert ids[-1] == "program:advai" and ids.index("program:python") < ids.index("program:genai")


def test_low_fit_warning(G):
    assert go.learning_path("ba", "aieng")["warnings"]


def test_role_ranking(G):
    top = go.rank_roles("ba")[0]
    assert top["role"] == "role:po" and top["score"] == 2 and top["curated"] is False
    assert any(x["role"] == "role:mlops" and x["curated"] for x in go.rank_roles("dev"))


def test_gap_analysis(G):
    g = go.gap_analysis(["Python", "machine learning fundamentals"], role="aieng")[0]
    assert "Python (and/or TypeScript)" in g["covered"] and "ML fundamentals" in g["covered"]
    assert any(m["skill"] == "Evals & observability" for m in g["missing"])
    assert all(m["teaching_programs"] for m in g["missing"])
    d = go.gap_analysis([], role="dataarch")[0]
    assert any(m["note"] for m in d["missing"])  # SQL is not taught by the portal -> honest gap
    assert go.gap_analysis([], role="aieng", known_programs=["ml"])[0]["covered"] == ["ML fundamentals"]
    assert len(go.gap_analysis([])) == 6


def test_skill_matching_is_whole_word(G):
    # "data" is a substring of "databases" but must not mark the vector-database skill as covered
    d = go.gap_analysis(["data"], role="dataarch")[0]
    assert "Embeddings & vector databases" not in d["covered"]
    # course-level keyword links use word starts: "eval" must not tag "Retrieval with LangChain"
    assert not G.has_edge("program:langchain:c2", "skill:evals-observability")


def test_deterministic(G):
    a = go.learning_path("data", "dataarch", known_programs=["python"])
    b = go.learning_path("data", "dataarch", known_programs=["python"])
    assert a == b


TIERS = ["week", "month", "m3", "m6", "y1", "y2"]


@pytest.mark.parametrize("role,tier", list(itertools.product(ROLES, TIERS)))
def test_tier_steps_equal_portal_bundle(G, catalog, role, tier):
    bundle = next(r for r in catalog["roles"] if r["key"] == role)["bundles"][tier]
    for bg in BG:  # background must never change a bundle plan
        r = go.learning_path(bg, role, tier=tier)
        assert [s["id"] for s in r["steps"]] == bundle, (bg, role, tier)
        assert r["path_used"]["kind"] == f"tier:{tier}"
        for x in r["recommended_first"]:
            assert x["reason"] == "advisor-curated prerequisite" and x["curated"]
            assert x["id"] not in {G.nodes[b]["program_id"] if b.count(":") > 1 else b for b in bundle}


def test_portal_bundle_equals_raw_source(catalog):
    import json
    from conftest import RAW
    raw = {x["id"]: x["bundles"] for x in json.loads((RAW / "rolePrograms.json").read_text())}
    for r in catalog["roles"]:
        for t, items in raw[r["key"]].items():
            want = [f"program:{e[0]}:c{e[1] + 1}" if isinstance(e, list) else f"program:{e}" for e in items]
            assert r["bundles"][t] == want


def test_ba_to_po_is_portal_order_not_python_first(G):
    r = go.learning_path("ba", "po")
    assert [s["id"] for s in r["steps"]] == ["program:product", "program:ml", "program:genai", "program:governance"]
    assert r["path_used"]["kind"] == "core"
    assert "program:python" not in [s["id"] for s in r["steps"]]
    assert "program:python" in [s["id"] for s in r["recommended_first"]]  # soft, curated advice only
    y1 = go.learning_path("ba", "po", tier="y1")
    assert y1["steps"][0]["id"] == "program:product"


def test_fast_path_auto_for_experienced_architect(G):
    r = go.learning_path("arch", "aiarch")
    assert [s["id"] for s in r["steps"]] == ["program:genai", "program:architect", "program:claude"]
    assert r["path_used"]["kind"] == "fast" and "experienced" in r["path_used"]["reason"]
    full = go.learning_path("arch", "aiarch", fast=False)
    assert r["path_used"]["kind"] == "fast" and full["path_used"]["kind"] == "core" and len(full["steps"]) == 6
    assert [s["id"] for s in full["steps"]] == go._role_path(G, "role:aiarch")


def test_fast_explicit_and_not_auto_elsewhere(G):
    assert go.learning_path("dev", "aieng")["path_used"]["kind"] == "core"
    f = go.learning_path("dev", "aieng", fast=True)
    assert [s["id"] for s in f["steps"]] == ["program:genai", "program:langchain", "program:cloud"]
    assert f["path_used"]["fast_for"] == "working developers"
    with pytest.raises(ValueError):
        go.learning_path("dev", "aieng", tier="m3", fast=True)
    assert go.learning_path("new", "aiarch")["path_used"]["kind"] == "core"


def test_level_prereqs_are_steps_only_for_program_goal(G):
    r = go.learning_path("new", "program:genai")
    assert [s["id"] for s in r["steps"]][-1] == "program:genai" and "program:python" in [s["id"] for s in r["steps"]]
    assert r["path_used"]["kind"] == "program"


def test_curated_fit_flag(G):
    r = go.learning_path("dev", "mlops")
    assert r["fit_curated"] and any("advisor-curated" in w for w in r["warnings"])
    assert go.learning_path("dev", "aieng")["fit_curated"] is False
    assert all(g["curated"] for g in go.gap_analysis([], role="mlops"))


def test_cycle_scope_ignores_other_roles(G):
    import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "kb-builder"))
    src = open(__import__("pathlib").Path(__file__).resolve().parents[1] / "kb-builder" / "graph.py").read()
    assert 'f"PREREQ_OF:path:{r[\'key\']}"' in src and 'k.startswith("PREREQ_OF")' not in src


def test_links_and_resources_in_steps(G, catalog):
    from advisor_core import retrieval as rt
    valid = rt.valid_urls()
    r = go.learning_path("dev", "aieng", hours_per_week=6)
    for s in r["steps"] + r["recommended_first"]:
        assert s["link"] in valid and all(c["link"] in valid for c in s["courses"])
        for k in ("guides", "books", "agent_guides"):
            assert all(x["url"] in valid for x in s[k])
    gen = next(s for s in r["steps"] if s["id"] == "program:genai")
    assert gen["guides"] and gen["books"] and gen["agent_guides"]
    assert "estimated_weeks" in gen
    c = go.learning_path("dev", "aieng", tier="week")["steps"][0]
    assert c["link"] in valid and c["guides"] and c["books"]


def test_estimated_weeks_and_portal_weeks(G):
    r = go.learning_path("dev", "aieng", tier="m3", hours_per_week=10)
    lo, hi = r["portal_weeks"]
    assert r["estimated_weeks"]["weeks"] == go.estimate_weeks([lo, hi], 10)
    assert r["portal_weeks"] == G.nodes["program:genai"]["weeks"]
    assert go.learning_path("dev", "aieng", tier="week")["portal_weeks"] == [1, 2]
    assert go.learning_path("dev", "aieng")["estimated_weeks"] is None
    with pytest.raises(ValueError):
        go.learning_path("dev", "aieng", hours_per_week=0)


def test_displayed_weeks_are_consistent_with_portal_duration(G):
    """Sanity: no program's displayed weeks may blow past what the portal tells students (regression: ML showed 110 'weeks' at 10 h/week)."""
    import re
    import json
    cat = json.loads((kbpaths.kb_dir() / "catalog.json").read_text())
    dur = {p["id"]: p["duration"] for p in cat["programs"]}
    for pid, d in [(n, d) for n, d in G.nodes(data=True) if d["type"] == "Program"]:
        ub = max(int(x) for x in re.findall(r"\d+", dur[pid]))
        a, b = go.estimate_weeks(d["weeks"], 10)
        assert b <= 2 * ub, (pid, dur[pid], (a, b))
        step = go.learning_path("new", pid, hours_per_week=10)
        assert step["steps"], pid
        assert step["estimated_weeks"]["weeks"][1] <= 2 * step["portal_weeks"][1]
        assert step["portal_weeks"][1] <= sum(int(max(re.findall(r"\d+", dur[s["id"]]), key=int)) for s in step["steps"])


def test_ml_and_career_switcher_timelines_are_portal_scale(G):
    ml = go.learning_path("new", "program:ml", hours_per_week=5)
    assert ml["portal_weeks"][1] < 200 and ml["estimated_weeks"]["weeks"][1] < 200
    sw = go.learning_path("new", "aieng", hours_per_week=5)
    assert sw["estimated_weeks"]["weeks"][1] <= 2 * sw["portal_weeks"][1]
