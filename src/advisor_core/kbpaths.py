"""Single source of truth for where the built knowledge base lives (shared by kb-builder and runtime).

AIVU_KB_DIR (env) overrides the default <repo>/data/build. Read at call time, so tests/deployments can repoint it.
"""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
COLLECTION = "aivu_kb"
DEFAULT_EMBED_MODEL = "BAAI/bge-small-en-v1.5"
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def kb_dir() -> Path:
    return Path(os.environ.get("AIVU_KB_DIR") or REPO_ROOT / "data" / "build")


def chroma_path() -> Path:
    return kb_dir() / "chroma"


def embed_model() -> str:
    return os.environ.get("EMBED_MODEL") or DEFAULT_EMBED_MODEL


def query_prefix(model: str | None = None) -> str:
    """bge models want an instruction on queries only (never on documents)."""
    return BGE_QUERY_PREFIX if "bge" in (model or embed_model()).lower() else ""
