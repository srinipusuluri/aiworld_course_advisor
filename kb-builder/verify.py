"""Build gate. Exits non-zero on: count mismatch vs raw portal data, empty fields, broken guide/book/repo URLs.
Broken *program resource* URLs (third-party docs/papers, ~117 links) are reported as warnings only (data/build/url_report.json)."""
import sys
from concurrent.futures import ThreadPoolExecutor
import httpx
from common import RAW, BUILD, EMBED_MODEL, load, dump
from advisor_core.kbpaths import chroma_path, COLLECTION

UA = {"User-Agent": "Mozilla/5.0 (compatible; AIVU-KB-verify/1.0)"}


def check(url):
    try:
        with httpx.Client(follow_redirects=True, timeout=20, headers=UA) as c:
            r = c.head(url)
            if r.status_code >= 400 or r.status_code == 405:
                r = c.get(url, headers={**UA, "Range": "bytes=0-1023"})
            return url, r.status_code, None
    except Exception as e:
        return url, None, repr(e)[:120]


def empties(obj, path, optional, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            empties(v, f"{path}.{k}", optional, out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            empties(v, f"{path}[{i}]", optional, out)
    elif obj is None or (isinstance(obj, str) and not obj.strip()):
        if not any(o in path for o in optional):
            out.append(path)


def main(skip_urls=False):
    errors, warnings = [], []
    cat = load(BUILD / "catalog.json")
    rawp = load(RAW / "programs.json")
    exp = {"programs": len(rawp), "courses": sum(len(p["courses"]) for p in rawp),
           "lessons": sum(len(c["s"]) for p in rawp for c in p["courses"])}
    for k, v in exp.items():
        if cat["meta"]["counts"][k] != v or len(cat[k]) != v:
            errors.append(f"count mismatch {k}: raw={v} catalog={cat['meta']['counts'][k]}/{len(cat[k])}")
    if cat["meta"]["counts"]["glossary"] != len(load(RAW / "glossary.json")):
        errors.append("glossary count mismatch")
    # Optional nulls: first course has no prerequisite; role fields absent for curated mlops
    optional = [".detail", "prerequisite_course_id", "next_role", "fast_for", "capstone", ".responsibilities", "weeks", "icon"]
    e = []
    for key in ("programs", "courses", "lessons", "roles", "backgrounds", "tiers", "guides", "books", "glossary", "agent_guides", "faq"):
        empties(cat[key], key, optional, e)
    if e:
        errors += [f"empty field: {x}" for x in e[:30]]
    for c in cat["courses"]:
        if c["lesson_count"] < 1:
            errors.append(f"course without lessons: {c['id']}")
    for p in cat["programs"]:
        if not p["course_ids"]:
            errors.append(f"program without courses: {p['id']}")
    # index
    import chromadb
    col = chromadb.PersistentClient(path=str(chroma_path())).get_collection(COLLECTION)
    expected_chunks = sum(len(cat[k]) for k in ("programs", "courses", "lessons", "roles", "guides", "books", "tiers", "glossary",
                                                  "agent_guides", "faq")) + 2  # +2 admissions chunks
    if col.count() != expected_chunks:
        errors.append(f"chroma chunks {col.count()} != {expected_chunks}")
    if (col.metadata or {}).get("embed_model") != EMBED_MODEL:
        errors.append(f"chroma embed_model {(col.metadata or {}).get('embed_model')} != configured {EMBED_MODEL}")
    longest = max(len(d) for d in col.get(include=["documents"])["documents"])
    if longest > 1500:
        errors.append(f"chunk too long: {longest} chars")
    types = {m["type"] for m in col.get(include=["metadatas"])["metadatas"]}
    for t in ("faq", "admissions", "agentguide", "lesson"):
        if t not in types:
            errors.append(f"no chunks of type {t}")
    # graph: no orphan nodes
    import networkx as nx
    from networkx.readwrite import json_graph
    G = json_graph.node_link_graph(load(BUILD / "graph.json"), edges="edges", multigraph=True, directed=True)
    orphans = [n for n in G if G.degree(n) == 0]
    if orphans:
        errors.append(f"orphan graph nodes: {orphans[:10]}")
    if not nx.is_directed_acyclic_graph(nx.DiGraph([(u, v) for u, v, d in G.edges(data=True) if d["type"] == "PREREQ_OF"])):
        errors.append("PREREQ_OF graph has a cycle")

    report = {"counts": cat["meta"]["counts"], "chroma_chunks": col.count()}
    if not skip_urls:
        must = {g["url"]: f"guide {g['id']}" for g in cat["guides"]}
        must.update({b["url"]: f"book {b['id']}" for b in cat["books"]})
        must.update({a["url"]: f"agent guide {a['id']}" for a in cat["agent_guides"]})
        must.update({v: f"repo {k}" for k, v in cat["repos"].items()})
        soft = {}
        for p in cat["programs"]:
            for r in p["resources"]:
                soft.setdefault(r["url"].split("#")[0], f"{p['id']} resource")
        soft = {u: w for u, w in soft.items() if u not in must}
        urls = sorted(set(must) | set(soft))
        with ThreadPoolExecutor(12) as ex:
            res = list(ex.map(check, [u.split("#")[0] for u in urls]))
        status = {}
        for (u, code, err), orig in zip(res, urls):
            status[orig] = {"status": code, "error": err, "required": orig in must, "what": must.get(orig) or soft.get(orig)}
            if code not in (200, 206):
                msg = f"{orig} -> {code or err} ({status[orig]['what']})"
                (errors if orig in must else warnings).append(("BROKEN REQUIRED URL: " if orig in must else "resource URL not 200: ") + msg)
        report["urls_checked"] = len(urls)
        report["urls_ok"] = sum(1 for s in status.values() if s["status"] in (200, 206))
        report["url_status"] = status
    report["errors"], report["warnings"] = errors, warnings
    dump(report, BUILD / "url_report.json")
    print(f"verify: counts={cat['meta']['counts']} chroma={col.count()} urls_checked={report.get('urls_checked')} ok={report.get('urls_ok')}")
    for w in warnings:
        print("WARN", w)
    for x in errors:
        print("ERROR", x)
    if errors:
        sys.exit(1)
    print("verify: OK")


if __name__ == "__main__":
    main(skip_urls="--skip-urls" in sys.argv)
