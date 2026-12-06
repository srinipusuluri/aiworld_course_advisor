"""Shared paths/helpers for the KB builder."""
import json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
RAW = ROOT / "data" / "raw"
from advisor_core import kbpaths  # noqa: E402
BUILD = kbpaths.kb_dir()  # honours AIVU_KB_DIR, same as the runtime
KB = ROOT / "kb-builder"
PORTAL_URL = os.environ.get("PORTAL_URL", "https://srinipusuluri.github.io/AIWorld/")
EMBED_MODEL = kbpaths.embed_model()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(obj, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
