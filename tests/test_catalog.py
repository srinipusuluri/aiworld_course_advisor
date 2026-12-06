import json
from conftest import RAW, BUILD


def test_counts_match_raw_portal_source(catalog):
    progs = json.loads((RAW / "programs.json").read_text())
    assert len(catalog["programs"]) == len(progs) == 18
    assert len(catalog["courses"]) == sum(len(p["courses"]) for p in progs)  # 104 today (plan said 74; portal grew)
    assert len(catalog["lessons"]) == sum(len(c["s"]) for p in progs for c in p["courses"])
    assert len(catalog["backgrounds"]) == 6 and len(catalog["tiers"]) == 6


def test_ids_unique_and_stable_format(catalog):
    ids = [x["id"] for k in ("programs", "courses", "lessons", "roles", "guides", "books", "tiers", "glossary", "backgrounds") for x in catalog[k]]
    assert len(ids) == len(set(ids))
    assert catalog["courses"][0]["id"] == "program:math:c1"


def test_no_empty_fields(catalog):
    for l in catalog["lessons"]:
        assert l["title"].strip() and l["summary"].strip()
    for c in catalog["courses"]:
        assert c["name"].strip() and c["lesson_count"] > 0 and c["link"]["breadcrumb"].startswith("Programs")
    for p in catalog["programs"]:
        assert p["name"] and p["level"] and p["duration"] and p["description"] and p["course_ids"]


def test_course_prereq_is_previous_course(catalog):
    by = {c["id"]: c for c in catalog["courses"]}
    for c in catalog["courses"]:
        if c["index"] == 0:
            assert c["prerequisite_course_id"] is None
        else:
            assert by[c["prerequisite_course_id"]]["index"] == c["index"] - 1


def test_links(catalog):
    assert all(g["url"].startswith("https://") for g in catalog["guides"])
    assert all(b["url"].endswith(".pdf") for b in catalog["books"])
    assert all(p["link"]["url"].startswith("https://srinipusuluri.github.io/AIWorld") for p in catalog["programs"])


def test_chroma_index_matches_catalog(catalog):
    import chromadb
    col = chromadb.PersistentClient(path=str(BUILD / "chroma")).get_collection("aivu_kb")
    n = sum(len(catalog[k]) for k in ("programs", "courses", "lessons", "roles", "guides", "books", "tiers", "glossary",
                                      "agent_guides", "faq")) + 2
    assert col.count() == n
