"""Semantic retrieval over the Chroma index plus catalog-backed link/name helpers.

The index location comes from kbpaths (AIVU_KB_DIR env, same as graph_ops). Queries get the bge instruction prefix;
documents were embedded without it. The collection records the embedding model it was built with; a mismatch with
the configured EMBED_MODEL raises RetrievalConfigError instead of silently returning garbage.
"""
from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import kbpaths


class RetrievalConfigError(RuntimeError):
    """Index missing or built with a different embedding model than configured."""


@dataclass(frozen=True)
class Hit:
    id: str
    type: str
    text: str
    score: float  # cosine similarity, higher is better (1 - chroma cosine distance)
    name: str | None = None
    program_id: str | None = None
    course_id: str | None = None
    level: str | None = None
    url: str | None = None
    breadcrumb: str | None = None


# ---------- catalog access ----------
@lru_cache(maxsize=4)
def _catalog(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def catalog() -> dict:
    p = kbpaths.kb_dir() / "catalog.json"
    if not p.exists():
        raise RetrievalConfigError(f"catalog not found at {p}; run `make kb` (or set AIVU_KB_DIR)")
    return _catalog(str(p))


# ---------- vector search ----------
@lru_cache(maxsize=2)
def _model(name: str):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(name, device="cpu")


@lru_cache(maxsize=4)
def _collection(path: str, model: str):
    import chromadb
    if not Path(path).exists():
        raise RetrievalConfigError(f"Chroma index not found at {path}; run `make kb` (or set AIVU_KB_DIR)")
    try:
        col = chromadb.PersistentClient(path=path).get_collection(kbpaths.COLLECTION)
    except Exception as e:  # chroma raises several types for a missing collection
        raise RetrievalConfigError(f"Chroma collection {kbpaths.COLLECTION!r} not found in {path}: {e}") from e
    built = (col.metadata or {}).get("embed_model")
    if built != model:
        raise RetrievalConfigError(
            f"embedding model mismatch: index was built with {built!r} but EMBED_MODEL is {model!r}. "
            "Rebuild with `make kb` or set EMBED_MODEL to match.")
    return col


def search(query: str, k: int = 6, types: list[str] | tuple[str, ...] | None = None, where: dict | None = None) -> list[Hit]:
    """Top-k chunks for `query`. `types` filters on chunk type (program, course, lesson, role, guide, book, agentguide,
    tier, glossary, faq, admissions); `where` is an extra raw Chroma metadata filter, AND-ed with `types`."""
    if not query or not query.strip():
        return []
    model = kbpaths.embed_model()
    col = _collection(str(kbpaths.chroma_path()), model)
    conds = []
    if types:
        conds.append({"type": types[0]} if len(types) == 1 else {"type": {"$in": list(types)}})
    if where:
        conds.append(where)
    flt = None if not conds else conds[0] if len(conds) == 1 else {"$and": conds}
    vec = _model(model).encode([kbpaths.query_prefix(model) + query.strip()], normalize_embeddings=True)[0].tolist()
    r = col.query(query_embeddings=[vec], n_results=max(1, k), where=flt, include=["documents", "metadatas", "distances"])
    hits = []
    for id_, doc, md, dist in zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0]):
        hits.append(Hit(id=id_, type=md.get("type"), text=doc, score=round(1.0 - dist, 4), name=md.get("name"),
                        program_id=md.get("program_id"), course_id=md.get("course_id"), level=md.get("level"),
                        url=md.get("url"), breadcrumb=md.get("breadcrumb")))
    return hits


# ---------- URL allowlist / links ----------
def valid_urls() -> set[str]:
    """Every URL the agent may show: portal root, program/course links, guides, books, agent playbooks, repos and
    program resources. Anything not in this set must not be presented as an AIVU link."""
    c = catalog()
    urls = {c["meta"]["portal_url"], c["meta"]["gh_base"]}
    for k in ("programs", "courses"):
        urls |= {x["link"]["url"] for x in c[k]}
    for k in ("guides", "books", "agent_guides"):
        urls |= {x["url"] for x in c[k]}
    urls |= set(c["repos"].values())
    for p in c["programs"]:
        urls |= {r["url"] for r in p["resources"]}
    return urls


@lru_cache(maxsize=4)
def _link_index(path: str) -> dict[str, str]:
    c = _catalog(path)
    idx = {}
    for k in ("programs", "courses"):
        idx.update({x["id"]: x["link"]["url"] for x in c[k]})
    course_url = {x["id"]: x["link"]["url"] for x in c["courses"]}
    idx.update({x["id"]: course_url[x["course_id"]] for x in c["lessons"]})
    for k in ("guides", "books", "agent_guides"):
        idx.update({x["id"]: x["url"] for x in c[k]})
    root = c["meta"]["portal_url"]
    idx.update({x["id"]: root for k in ("roles", "tiers", "faq", "glossary") for x in c[k]})
    idx["admissions:calendar"] = idx["admissions:how"] = root
    return idx


def link_for(id: str) -> str | None:
    """URL for a catalog id (program/course/lesson/guide/book/agentguide/role/tier/faq...), or None if unknown."""
    catalog()
    return _link_index(str(kbpaths.kb_dir() / "catalog.json")).get(id)


# ---------- name -> id ----------
_ALIASES = [(r"\bgen ?ai\b", "generative ai"), (r"\bllms?\b", "llms"), (r"\bml\b", "machine learning"),
            (r"\bdl\b", "deep learning"), (r"\bjs\b", "javascript"), (r"\bts\b", "typescript"),
            (r"\bmlops\b", "mlops"), (r"\bpo\b", "product owner"), (r"&", " and "), (r"\bprogramming\b", "programming")]
_STOP = {"and", "the", "a", "of", "for", "to", "in", "with", "program", "course", "programs", "courses"}


def _norm(s: str) -> str:
    s = s.lower()
    for rx, rep in _ALIASES:
        s = re.sub(rx, rep, s)
    return re.sub(r"[^a-z0-9 ]+", " ", s)


def _tok(s: str) -> set[str]:
    return {t for t in _norm(s).split() if t not in _STOP}


def resolve(name: str) -> str | None:
    """Fuzzy name -> program or course id: "Generative AI", "genai", "gen ai and llms" -> program:genai.
    Exact key/name wins; otherwise best token-overlap + string-similarity score above a threshold; programs beat courses
    on ties. Returns None when nothing is convincingly close (never guesses)."""
    q = (name or "").strip()
    if not q:
        return None
    c = catalog()
    ql = q.lower()
    for p in c["programs"]:
        if ql in (p["key"], p["id"], p["name"].lower()):
            return p["id"]
    for x in c["courses"]:
        if ql in (x["id"], x["name"].lower()):
            return x["id"]
    qt, qn = _tok(q), " ".join(sorted(_tok(q)))
    if not qt:
        return None
    best = {"p": (None, 0.0), "c": (None, 0.0)}
    for kind, items in (("p", c["programs"]), ("c", c["courses"])):
        for x in items:
            t = _tok(x["name"])
            if kind == "p":
                t |= {x["key"]}
            if not t:
                continue
            inter = len(qt & t)
            if not inter:
                continue
            cover = inter / len(qt)  # how much of the query is explained by the name
            jacc = inter / len(qt | t)
            sim = difflib.SequenceMatcher(None, qn, " ".join(sorted(t))).ratio()
            s = 0.5 * cover + 0.3 * jacc + 0.2 * sim
            if s > best[kind][1]:
                best[kind] = (x["id"], s)
    (pid, ps), (cid, cs) = best["p"], best["c"]
    # a program wins unless a course is clearly closer (course names often start with the program's topic)
    pick, sc = (pid, ps) if ps >= cs - 0.1 else (cid, cs)
    return pick if sc >= 0.55 else None
