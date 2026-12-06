"""Fixture-free tests (no built KB needed)."""
import pytest
from advisor_core import graph_ops as go, kbpaths


def test_estimate_weeks():
    assert go.estimate_weeks([16, 22], 4) == [16, 22]     # the portal's own planning pace (3-5 h/week, midpoint 4)
    assert go.estimate_weeks([16, 22], 8) == [8, 11]
    assert go.estimate_weeks([8, 12], 5) == [7, 10]
    assert go.estimate_weeks([1, 2], 40) == [1, 1]
    assert go.estimate_weeks([0, 0], 5) == [0, 0]
    with pytest.raises(ValueError):
        go.estimate_weeks([10, 12], 0)


def test_kb_dir_env(monkeypatch, tmp_path):
    monkeypatch.setenv("AIVU_KB_DIR", str(tmp_path))
    assert kbpaths.kb_dir() == tmp_path and kbpaths.chroma_path() == tmp_path / "chroma"


def test_query_prefix_only_for_bge(monkeypatch):
    assert kbpaths.query_prefix("BAAI/bge-small-en-v1.5").startswith("Represent this sentence")
    assert kbpaths.query_prefix("sentence-transformers/all-MiniLM-L6-v2") == ""
