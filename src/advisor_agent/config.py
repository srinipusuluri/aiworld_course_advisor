"""Runtime configuration, read from the environment at call time."""
from __future__ import annotations

import os
from pathlib import Path

from advisor_core.kbpaths import REPO_ROOT

MAX_PASTE_CHARS = 12_000          # pasted profile / resume text is truncated to this
MAX_MESSAGE_CHARS = 4_000         # an ordinary chat message
SUMMARIZE_AFTER = int(os.environ.get("SUMMARIZE_AFTER", "16"))   # messages in a thread before older ones are compacted
KEEP_RECENT = 6
MAX_INTAKE_TURNS = 4              # never interrogate longer than this


def runtime_dir() -> Path:
    p = Path(os.environ.get("AIVU_RUNTIME_DIR") or REPO_ROOT / "data" / "runtime")
    p.mkdir(parents=True, exist_ok=True)
    return p


def checkpoint_path() -> Path:
    return Path(os.environ.get("CHECKPOINT_DB") or runtime_dir() / "checkpoints.sqlite")


def profile_path() -> Path:
    return Path(os.environ.get("PROFILE_DB") or runtime_dir() / "profiles.sqlite")
