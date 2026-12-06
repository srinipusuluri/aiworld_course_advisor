"""Fixture-free tests (no built KB needed)."""
import pytest
from advisor_core import graph_ops as go, kbpaths


def test_estimate_weeks():
    assert go.estimate_weeks(100, 5) == 20
    assert go.estimate_weeks(101, 5) == 21
    assert go.estimate_weeks(0, 5) == 0
    with pytest.raises(ValueError):
        go.estimate_weeks(10, 0)


def test_kb_dir_env(monkeypatch, tmp_path):
    monkeypatch.setenv("AIVU_KB_DIR", str(tmp_path))
    assert kbpaths.kb_dir() == tmp_path and kbpaths.chroma_path() == tmp_path / "chroma"


def test_query_prefix_only_for_bge(monkeypatch):
    assert kbpaths.query_prefix("BAAI/bge-small-en-v1.5").startswith("Represent this sentence")
    assert kbpaths.query_prefix("sentence-transformers/all-MiniLM-L6-v2") == ""
