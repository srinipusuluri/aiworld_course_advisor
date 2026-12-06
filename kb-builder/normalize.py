"""data/raw/*.json -> data/build/catalog.json (stable ids, no LLM)."""
import re, yaml
from common import RAW, BUILD, KB, load, dump, PORTAL_URL

LEVELS = ["Foundation", "Intermediate", "Advanced", "Specialization"]
HOURS_PER_LESSON = 6  # portal constant RP_HOURS_PER_LESSON: a nominal "~N study hours" label, NOT consistent with program durations (ML: 660 "h" in 16-22 weeks)
DETAIL_CAP = 700  # chars of LESSON_DETAILS long-form kept per lesson (chunk cap ~1200 incl. title/summary)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def trunc(text, cap):
    """Cut at a sentence boundary under `cap` chars (hard cut with ellipsis if there is none)."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= cap:
        return text
    cut = text[:cap]
    i = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[:i + 1] if i > cap * 0.5 else cut.rstrip() + "…"


def repo_base(gh, repo_url):
    """Pages base for a GitHub repo of the same owner, e.g. GH + 'ai_books/' (portal: GH+"ai_books/"+file)."""
    return gh.rstrip("/") + "/" + repo_url.rstrip("/").rsplit("/", 1)[1] + "/"


def main():
    r = {p.stem: load(p) for p in RAW.glob("*.json")}
    links = yaml.safe_load((KB / "links.yaml").read_text())
    ov = yaml.safe_load((KB / "overrides.yaml").read_text())
    mode = links["mode"]
    if mode not in ("root", "deep"):
        raise ValueError(f"links.yaml: unknown mode {mode!r}")

    # Breadcrumb is kept in both modes (useful as a human label); only the URL changes with `mode`.
    def plink(p):
        url = (links["deep"]["program"].format(portal_url=links["portal_url"], program_id=p["id"])
               if mode == "deep" else links["portal_url"])
        return {"url": url, "mode": mode, "breadcrumb": links["breadcrumb"]["program"].format(program=p["name"])}

    def clink(p, ci, c):
        url = (links["deep"]["course"].format(portal_url=links["portal_url"], program_id=p["id"], course_index=ci)
               if mode == "deep" else links["portal_url"])
        return {"url": url, "mode": mode,
                "breadcrumb": links["breadcrumb"]["course"].format(program=p["name"], n=ci + 1, course=c["n"])}

    guides = [{"id": f"guide:{k}", "key": k, "title": g["t"], "description": g["d"], "url": g["u"], "icon": g.get("i")}
              for k, g in r["guides"].items()]
    gid = {g["key"]: g["id"] for g in guides}
    base = repo_base(r["GH"], r["REPOS"]["books"])  # derived from the portal's GH + REPOS constants, not hardcoded
    agent_base = repo_base(r["GH"], r["REPOS"]["agents"])
    agent_guides = [{"id": f"agentguide:{a['n']}", "number": a["n"], "title": a["t"], "area": a["a"], "description": a["d"],
                     "file": a["f"], "url": agent_base + a["f"], "program_ids": [f"program:{x}" for x in a["p"]]}
                    for a in r["agentGuides"]]
    books = [{"id": f"book:{slug(b['t'])}", "title": b["t"], "description": b["d"], "file": b["f"],
              "url": base + b["f"], "program_ids": [f"program:{x}" for x in b["p"]], "icon": b.get("i")}
             for b in r["books"]]

    programs, courses, lessons = [], [], []
    for pi, p in enumerate(r["programs"]):
        pid = f"program:{p['id']}"
        cg = r["courseGuides"].get(p["id"], [])
        prog = {"id": pid, "key": p["id"], "order": pi, "name": p["name"], "icon": p.get("icon"), "level": p["level"],
                "level_rank": LEVELS.index(p["level"]), "duration": p["duration"], "weeks": [int(x) for x in (re.findall(r"\d+", p["duration"]) * 2)[:2]],  # portal progWeeks()
                "career_roles": p["roles"],
                "description": p["desc"], "capstone": p.get("project"), "course_ids": [], "link": plink(p),
                "resources": [{"kind": x[0], "title": x[1], "source": x[2], "url": x[3]} for x in p.get("res", [])],
                "exam_question_count": len(p.get("quiz", []))}
        for ci, c in enumerate(p["courses"]):
            cid = f"{pid}:c{ci + 1}"
            course = {"id": cid, "program_id": pid, "index": ci, "number": ci + 1, "name": c["n"],
                      "level": p["level"], "lesson_ids": [], "lesson_count": len(c["s"]),
                      "study_hours": len(c["s"]) * HOURS_PER_LESSON,
                      "prerequisite_course_id": f"{pid}:c{ci}" if ci > 0 else None,  # portal: "Prerequisite: Course i-1"
                      "guide_ids": [gid[k] for k in (cg[ci] if ci < len(cg) else [])],
                      "link": clink(p, ci, c)}
            for li, (t, s) in enumerate(c["s"]):
                lid = f"{cid}:l{li + 1}"
                try:
                    d = r["LESSON_DETAILS"][p["id"]][ci][li]
                    detail = trunc(f"{d['w']} Why it matters: {d['y']}", DETAIL_CAP)
                except (KeyError, IndexError, TypeError):
                    detail = None
                lessons.append({"id": lid, "course_id": cid, "program_id": pid, "index": li, "number": f"{ci + 1}.{li + 1}",
                                "title": t, "summary": s, "detail": detail})
                course["lesson_ids"].append(lid)
            courses.append(course)
            prog["course_ids"].append(cid)
        programs.append(prog)

    rp = {x["id"]: x for x in r["rolePrograms"]}
    pkey = lambda k: f"program:{k}"
    roles = []
    for jr in r["jobRoles"]:
        roles.append({"id": f"role:{jr['id']}", "key": jr["id"], "name": jr["t"], "icon": jr.get("icon"), "summary": jr["one"],
                      "responsibilities": jr["does"], "skills": jr["skills"], "fit": jr["fit"],
                      "path": [pkey(x) for x in jr["path"]], "fast_path": [pkey(x) for x in jr["fast"]],
                      "fast_for": jr["fastFor"], "next_role": jr["next"], "curated": False})
    for x in r["rolePrograms"]:
        if x["id"] in {j["id"] for j in r["jobRoles"]}:
            continue
        m = ov["mlops_overrides"]
        roles.append({"id": f"role:{x['id']}", "key": x["id"], "name": x["t"], "icon": x.get("icon"), "summary": x["one"],
                      "responsibilities": [], "skills": m["skills"], "fit": m["fit"],
                      "path": [pkey(k) for k in x["bundles"][m["path_from_bundle"]]], "fast_path": [pkey(k) for k in x["bundles"]["m3"]],
                      "fast_for": None, "next_role": None, "curated": True})
    for role in roles:
        b = rp[role["key"]]["bundles"]
        role["bundles"] = {t: [(f"{pkey(e[0])}:c{e[1] + 1}" if isinstance(e, list) else pkey(e)) for e in v] for t, v in b.items()}

    tiers = [{"id": f"tier:{t['id']}", "key": t["id"], "name": t["name"], "icon": t.get("icon"), "kind": t["kind"],
              "weeks": t.get("weeks"), "entry": t["entry"], "assessment": t["assess"], "credential": t["credential"],
              "who": t["who"], "rank": i} for i, t in enumerate(r["studyTiers"])]
    backgrounds = [{"id": f"bg:{b['id']}", "key": b["id"], "name": b["t"], "description": b["d"],
                    "assumed_program_ids": [pkey(x) for x in ov["background_assumed_programs"].get(b["id"], [])]}
                   for b in r["jobBackgrounds"]]
    glossary = [{"id": f"gloss:{i}", "category": g[0], "term": g[1], "definition": g[2]} for i, g in enumerate(r["glossary"])]

    adm = r["admissions"]
    faq = [{"id": f"faq:{i}", "question": q, "answer": a} for i, (q, a) in enumerate(adm["faq"])]
    admissions = {"id": "admissions", "heading": adm["heading"], "timeline": [{"date": d, "event": e} for d, e in adm["timeline"]],
                  "how_steps": adm["how_steps"], "who_for": adm["who_for"]}

    cat = {"meta": {"portal_url": PORTAL_URL, "gh_base": r["GH"], "books_base": base, "agent_guides_base": agent_base, "hours_per_lesson": HOURS_PER_LESSON, "portal_pace_hours_per_week": [3, 5], "study_hours_note": "lessons x 6 is the portal's nominal label (RP_HOURS_PER_LESSON); it contradicts program durations and is not shown to students", "link_mode": mode,
                    "counts": {"programs": len(programs), "courses": len(courses), "lessons": len(lessons), "roles": len(roles),
                               "backgrounds": len(backgrounds), "tiers": len(tiers), "guides": len(guides), "books": len(books), "agent_guides": len(agent_guides), "faq": len(faq),
                               "glossary": len(glossary)}},
           "programs": programs, "courses": courses, "lessons": lessons, "roles": roles, "backgrounds": backgrounds,
           "tiers": tiers, "guides": guides, "books": books, "glossary": glossary, "repos": r["REPOS"],
           "agent_guides": agent_guides, "faq": faq, "admissions": admissions}
    dump(cat, BUILD / "catalog.json")
    print("normalize:", cat["meta"]["counts"])


if __name__ == "__main__":
    main()
