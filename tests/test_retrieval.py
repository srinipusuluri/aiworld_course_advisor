import pytest
from advisor_core import retrieval as rt, kbpaths


def test_search_basic_and_types():
    hits = rt.search("how do I build a RAG pipeline", k=5)
    assert len(hits) == 5 and hits[0].score >= hits[-1].score
    only = rt.search("neural networks", k=4, types=["program", "course"])
    assert only and {h.type for h in only} <= {"program", "course"}
    one = rt.search("neural networks", k=3, types=["glossary"])
    assert {h.type for h in one} == {"glossary"}
    w = rt.search("agents", k=3, where={"program_id": "program:agents"})
    assert w and all(h.program_id == "program:agents" for h in w)
    assert rt.search("   ") == []


def test_hit_fields():
    h = rt.search("Generative AI", k=1, types=["program"])[0]
    assert h.id.startswith("program:") and h.url and h.breadcrumb and h.name and h.level


def test_salesforce_architect_surfaces_architect_agents():
    hits = rt.search("I am a Salesforce architect, what should I learn to build agents", k=8)
    blob = " ".join((h.id + " " + (h.program_id or "") + " " + h.text).lower() for h in hits)
    assert "architect" in blob and "agent" in blob
    assert any("architect" in (h.program_id or h.id) or "agent" in (h.program_id or h.id) for h in hits)


def test_faq_and_admissions_retrievable():
    assert rt.search("is this an accredited degree", k=3)[0].id == "faq:0"
    assert rt.search("when is the next cohort start date", k=3)[0].type == "admissions"
    assert any(h.type == "agentguide" for h in rt.search("customer help desk agent playbook", k=5))


def test_lesson_detail_indexed_and_capped():
    h = rt.search("zero-shot vs few-shot prompting", k=6, types=["lesson"])
    assert h and all(len(x.text) <= 1300 for x in h)
    assert any(len(x.text) > 400 for x in h)  # long-form detail present


def test_query_prefix_applied(monkeypatch):
    seen = {}
    class M:
        def encode(self, texts, **kw):
            seen["t"] = texts
            import numpy as np
            return np.zeros((1, 384))
    monkeypatch.setattr(rt, "_model", lambda name: M())
    rt.search("hello", k=1)
    assert seen["t"] == [kbpaths.BGE_QUERY_PREFIX + "hello"]


def test_model_mismatch_raises(monkeypatch):
    monkeypatch.setenv("EMBED_MODEL", "some/other-model")
    with pytest.raises(rt.RetrievalConfigError, match="mismatch"):
        rt.search("x")


def test_missing_index_clear_error(monkeypatch, tmp_path):
    monkeypatch.setenv("AIVU_KB_DIR", str(tmp_path))
    with pytest.raises(rt.RetrievalConfigError, match="make kb"):
        rt.search("x")


def test_valid_urls_and_link_for(catalog):
    u = rt.valid_urls()
    assert catalog["meta"]["portal_url"] in u
    assert all(g["url"] in u for g in catalog["guides"]) and all(b["url"] in u for b in catalog["books"])
    assert all(a["url"] in u for a in catalog["agent_guides"]) and set(catalog["repos"].values()) <= u
    assert "https://example.com/made-up" not in u
    assert rt.link_for("guide:python") in u
    assert rt.link_for("book:ml-simplified") in u
    assert rt.link_for("program:genai") in u and rt.link_for("program:genai:c2:l1") in u
    assert rt.link_for("nope:1") is None


def test_books_base_derived_from_portal_data(catalog):
    assert catalog["meta"]["books_base"] == catalog["meta"]["gh_base"] + "ai_books/"
    assert all(b["url"].startswith(catalog["meta"]["books_base"]) for b in catalog["books"])


@pytest.mark.parametrize("q,want", [("Generative AI", "program:genai"), ("genai", "program:genai"),
                                    ("gen ai and llms", "program:genai"), ("Generative AI & LLMs", "program:genai"),
                                    ("claude", "program:claude"), ("langchain", "program:langchain"),
                                    ("machine learning", "program:ml"), ("Prompt engineering", "program:genai:c2"),
                                    ("banana smoothies", None), ("", None)])
def test_resolve(q, want):
    assert rt.resolve(q) == want
