"""Chunk catalog -> embed (bge-small, CPU) -> persistent Chroma at data/build/chroma."""
import shutil
import chromadb
from sentence_transformers import SentenceTransformer
from common import BUILD, EMBED_MODEL, load
from normalize import trunc
from advisor_core.kbpaths import COLLECTION

CHUNK_CAP = 1200  # chars per chunk (bge-small has a 512-token window)


def chunks(cat):
    P = {p["id"]: p for p in cat["programs"]}
    C = {c["id"]: c for c in cat["courses"]}
    G = {g["id"]: g for g in cat["guides"]}
    out = []

    def add(id_, type_, text, **meta):
        out.append((id_, text, {"type": type_, **{k: v for k, v in meta.items() if v is not None}}))

    for p in cat["programs"]:
        add(p["id"], "program", f"{p['name']} ({p['level']}, {p['duration']}). {p['description']} Career outcomes: {p['career_roles']}. "
            f"Courses: " + "; ".join(C[c]["name"] for c in p["course_ids"]) + f". Capstone: {p['capstone']}",
            program_id=p["id"], level=p["level"], name=p["name"], url=p["link"]["url"], breadcrumb=p["link"]["breadcrumb"])
    for c in cat["courses"]:
        p = P[c["program_id"]]
        add(c["id"], "course", f"Course {c['number']}: {c['name']} in {p['name']} ({p['level']}). {c['lesson_count']} lessons, ~{c['study_hours']} study hours. "
            "Lessons: " + "; ".join(l["title"] for l in cat["lessons"] if l["course_id"] == c["id"]),
            program_id=p["id"], course_id=c["id"], level=p["level"], name=c["name"], url=c["link"]["url"], breadcrumb=c["link"]["breadcrumb"])
    for l in cat["lessons"]:
        c = C[l["course_id"]]
        p = P[l["program_id"]]
        detail = f" {l['detail']}" if l.get("detail") else ""
        text = f"{l['title']}. {l['summary']}{detail}"
        add(l["id"], "lesson", trunc(text, CHUNK_CAP - 80) + f" (Lesson {l['number']} of {c['name']}, {p['name']})",
            program_id=p["id"], course_id=c["id"], level=p["level"], name=l["title"], url=c["link"]["url"], breadcrumb=c["link"]["breadcrumb"])
    for r in cat["roles"]:
        add(r["id"], "role", f"{r['name']}: {r['summary']} " + " ".join(r["responsibilities"]) + " Skills: " + "; ".join(r["skills"]),
            role_id=r["id"], name=r["name"])
    for g in cat["guides"]:
        add(g["id"], "guide", f"Free field guide: {g['title']}. {g['description']}", name=g["title"], url=g["url"])
    for b in cat["books"]:
        add(b["id"], "book", f"Free PDF book: {b['title']}. {b['description']}", name=b["title"], url=b["url"])
    for a in cat["agent_guides"]:
        add(a["id"], "agentguide", f"Agent playbook {a['number']}: {a['title']} ({a['area']}). {a['description']}. "
            "Reference blueprint from the Agents Simplified series for capstones.", name=a["title"], url=a["url"])
    for f in cat["faq"]:
        add(f["id"], "faq", f"FAQ: {f['question']} {f['answer']}", name=f["question"], url=cat["meta"]["portal_url"],
            breadcrumb="Admissions & FAQ")
    adm = cat["admissions"]
    add("admissions:calendar", "admissions", f"Admissions and academic calendar. {adm['heading']} Next cohort timeline: "
        + "; ".join(f"{t['date']}: {t['event']}" for t in adm["timeline"]), name="Admissions & academic calendar",
        url=cat["meta"]["portal_url"], breadcrumb="Admissions & FAQ")
    add("admissions:how", "admissions", "How admission works: " + " ".join(f"{i + 1}. {x}" for i, x in enumerate(adm["how_steps"]))
        + f" Who it is for: {adm['who_for']}", name="How admission works", url=cat["meta"]["portal_url"], breadcrumb="Admissions & FAQ")
    for t in cat["tiers"]:
        add(t["id"], "tier", f"{t['name']}: {t['who']} Entry: {t['entry']}. Assessment: {t['assessment']}. Credential: {t['credential']}", name=t["name"])
    for g in cat["glossary"]:
        add(g["id"], "glossary", f"{g['term']}: {g['definition']}", name=g["term"], category=g["category"])
    return out


def main():
    cat = load(BUILD / "catalog.json")
    ch = chunks(cat)
    ids = [c[0] for c in ch]
    assert len(ids) == len(set(ids)), "duplicate chunk ids"
    model = SentenceTransformer(EMBED_MODEL, device="cpu")
    emb = model.encode([c[1] for c in ch], batch_size=32, normalize_embeddings=True, show_progress_bar=False)
    path = BUILD / "chroma"  # == advisor_core.kbpaths.chroma_path()
    shutil.rmtree(path, ignore_errors=True)
    col = chromadb.PersistentClient(path=str(path)).create_collection(COLLECTION, metadata={"hnsw:space": "cosine", "embed_model": EMBED_MODEL})
    for i in range(0, len(ch), 256):
        s = slice(i, i + 256)
        col.add(ids=ids[s], documents=[c[1] for c in ch[s]], metadatas=[c[2] for c in ch[s]], embeddings=emb[s].tolist())
    print(f"index: {col.count()} chunks ->", path)


if __name__ == "__main__":
    main()
