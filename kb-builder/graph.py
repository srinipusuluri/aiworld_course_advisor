"""catalog.json (+ overrides.yaml) -> data/build/graph.json (NetworkX node-link, MultiDiGraph).

Edge types
  PART_OF      Lesson->Course, Course->Program
  TEACHES      Program->Skill (overrides.yaml), Course->Skill (keyword match inside a teaching program)
  PREREQ_OF    A->B means A must precede B. attr `origin`:
                 "course-seq"   Course i -> Course i+1 inside a program (portal: "Prerequisite: Course i")
                 "level"        Program->Program from overrides.level_prereqs (encodes Foundation<Intermediate<Advanced<Specialization; rank(A)<=rank(B) enforced)
                 "path:<role>"  adjacent programs in a role's ordered `path` (mlops: the y1 bundle). Role-scoped: only applied when planning for
                                that role. Added only if rank(A)<=rank(B) and it creates no cycle.
  FITS         Background->Role, attr score 0..2 (score 0 kept so "no fit" is explicit)
  REQUIRES_SKILL Role->Skill
  PATH_THROUGH Role->Program|Course, attr tier ("core" = role.path with `order`, or week/month/m3/m6/y1/y2 bundles with `order`)
  FITS_TIME    Tier->Program|Course (member of some role's bundle for that tier), attr roles
  EXPLAINS     Guide->Course (courseGuides) and Guide->Program (union)
  COMPANION_OF Book->Program and AgentGuide->Program (agent playbooks)
  PATH_THROUGH tier "fast": the portal role.fast path (curated for mlops = its m3 bundle)
  ASSUMES      Background->Program (overrides.background_assumed_programs; skipped in learning_path)
"""
import re, yaml
import networkx as nx
from networkx.readwrite import json_graph
from common import BUILD, KB, load, dump


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def build(cat, ov):
    G = nx.MultiDiGraph()
    N = lambda id_, type_, **a: G.add_node(id_, type=type_, **a)
    E = lambda u, v, t, key=None, **a: G.add_edge(u, v, key=key or t, type=t, **a)
    P = {p["id"]: p for p in cat["programs"]}
    for p in cat["programs"]:
        N(p["id"], "Program", name=p["name"], level=p["level"], level_rank=p["level_rank"], order=p["order"],
          weeks=p["weeks"], url=p["link"]["url"], breadcrumb=p["link"]["breadcrumb"])
    for c in cat["courses"]:
        N(c["id"], "Course", name=c["name"], program_id=c["program_id"], index=c["index"], hours=c["study_hours"],
          url=c["link"]["url"], breadcrumb=c["link"]["breadcrumb"])
        E(c["id"], c["program_id"], "PART_OF")
        if c["prerequisite_course_id"]:
            E(c["prerequisite_course_id"], c["id"], "PREREQ_OF", key="PREREQ_OF:course-seq", origin="course-seq")
    for l in cat["lessons"]:
        N(l["id"], "Lesson", name=l["title"], course_id=l["course_id"])
        E(l["id"], l["course_id"], "PART_OF")
    for t in cat["tiers"]:
        N(t["id"], "Tier", name=t["name"], kind=t["kind"], rank=t["rank"], weeks=t["weeks"])
    for b in cat["backgrounds"]:
        N(b["id"], "Background", name=b["name"])
        for pid in b["assumed_program_ids"]:
            E(b["id"], pid, "ASSUMES", key=f"ASSUMES:{pid}")
    for g in cat["guides"]:
        N(g["id"], "Guide", name=g["title"], url=g["url"])
    for b in cat["books"]:
        N(b["id"], "Book", name=b["title"], url=b["url"])
        for pid in b["program_ids"]:
            E(b["id"], pid, "COMPANION_OF")
    for a in cat["agent_guides"]:
        N(a["id"], "AgentGuide", name=a["title"], url=a["url"])
        for pid in a["program_ids"]:
            E(a["id"], pid, "COMPANION_OF", key=f"COMPANION_OF:{pid}")
    cg = {}
    for c in cat["courses"]:
        for gid in c["guide_ids"]:
            E(gid, c["id"], "EXPLAINS")
            cg.setdefault((gid, c["program_id"]), 0)
    for gid, pid in cg:
        E(gid, pid, "EXPLAINS")

    # roles, skills
    skills_cfg = ov["skills"]
    for r in cat["roles"]:
        N(r["id"], "Role", name=r["name"], key=r["key"], curated=r["curated"], fast_for=r["fast_for"],
          fast_backgrounds=[f"bg:{b}" for b in ov["fast_backgrounds"].get(r["key"], [])])
        for s in r["skills"]:
            sid = f"skill:{slug(s)}"
            if sid not in G:
                cfg = skills_cfg.get(s)
                if cfg is None:
                    raise KeyError(f"skill without mapping in overrides.yaml: {s}")
                N(sid, "Skill", name=s, teachable=bool(cfg["programs"]))
                for pk in cfg["programs"]:
                    E(f"program:{pk}", sid, "TEACHES", key=f"TEACHES:{pk}")
                    if cfg.get("kw"):
                        rx = re.compile(r"\b(?:" + cfg["kw"] + ")", re.I)  # word-start: "eval" must not hit "Retrieval"
                        for cid in P[f"program:{pk}"]["course_ids"]:
                            c = next(x for x in cat["courses"] if x["id"] == cid)
                            text = c["name"] + " " + " ".join(l["title"] for l in cat["lessons"] if l["course_id"] == cid)
                            if rx.search(text):
                                E(cid, sid, "TEACHES", key="TEACHES")
            E(r["id"], sid, "REQUIRES_SKILL")
        for b in cat["backgrounds"]:
            E(b["id"], r["id"], "FITS", score=int(r["fit"].get(b["key"], 0)), curated=r["curated"])
        for i, pid in enumerate(r["path"]):
            E(r["id"], pid, "PATH_THROUGH", key="PATH_THROUGH:core", tier="core", order=i)
        for i, pid in enumerate(r["fast_path"]):
            E(r["id"], pid, "PATH_THROUGH", key="PATH_THROUGH:fast", tier="fast", order=i)
        for tier, items in r["bundles"].items():
            for i, it in enumerate(items):
                E(r["id"], it, "PATH_THROUGH", key=f"PATH_THROUGH:{tier}", tier=tier, order=i)
                tid = f"tier:{tier}"
                if G.has_edge(tid, it, "FITS_TIME"):
                    G.edges[tid, it, "FITS_TIME"]["roles"].append(r["key"])
                else:
                    E(tid, it, "FITS_TIME", roles=[r["key"]])

    # program prerequisites
    for pk, pre in ov["level_prereqs"].items():
        for a in pre:
            A, B = f"program:{a}", f"program:{pk}"
            assert P[A]["level_rank"] <= P[B]["level_rank"], f"level rule violated {a}->{pk}"
            E(A, B, "PREREQ_OF", key="PREREQ_OF:level", origin="level")
    for r in cat["roles"]:
        for a, b in zip(r["path"], r["path"][1:]):
            if P[a]["level_rank"] > P[b]["level_rank"] or a == b:
                continue
            # cycle check only against the edge sets that can coexist in one plan: global level + course-seq + THIS role's path edges
            # (other roles' path edges never apply together with this role's, so they must not veto it)
            scope = {"PREREQ_OF:level", "PREREQ_OF:course-seq", f"PREREQ_OF:path:{r['key']}"}
            H = nx.DiGraph([(u, v) for u, v, k in G.edges(keys=True) if k in scope])
            if H.has_node(b) and H.has_node(a) and nx.has_path(H, b, a):
                continue
            E(a, b, "PREREQ_OF", key=f"PREREQ_OF:path:{r['key']}", origin=f"path:{r['key']}")
    return G


def main():
    cat = load(BUILD / "catalog.json")
    ov = yaml.safe_load((KB / "overrides.yaml").read_text())
    G = build(cat, ov)
    data = json_graph.node_link_data(G, edges="edges")
    dump(data, BUILD / "graph.json")
    from collections import Counter
    print("graph:", G.number_of_nodes(), "nodes", G.number_of_edges(), "edges",
          dict(Counter(d["type"] for _, d in G.nodes(data=True))), dict(Counter(d["type"] for *_, d in G.edges(data=True))))


if __name__ == "__main__":
    main()
