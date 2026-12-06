import json
from pathlib import Path
import pytest
from advisor_core import graph_ops as go, kbpaths

ROOT = Path(__file__).resolve().parents[1]
BUILD = kbpaths.kb_dir()
RAW = ROOT / "data" / "raw"
FIXTURE_FREE = {"test_unit.py"}  # tests that need no built artifacts (run in CI)
MISSING = [p for p in (BUILD / "catalog.json", BUILD / "graph.json", BUILD / "chroma", RAW / "programs.json") if not p.exists()]


def pytest_collection_modifyitems(config, items):
    if not MISSING:
        return
    skip = pytest.mark.skip(reason=f"KB artifacts missing ({', '.join(str(m) for m in MISSING)}); run `make kb` first")
    for it in items:
        if Path(str(it.fspath)).name not in FIXTURE_FREE:
            it.add_marker(skip)


@pytest.fixture(scope="session")
def catalog():
    return json.loads((BUILD / "catalog.json").read_text())


@pytest.fixture(scope="session")
def G():
    return go.load_graph()
