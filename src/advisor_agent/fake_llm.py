"""Deterministic stand-in for an LLM: no network. Records every call so tests can assert on prompts."""
from __future__ import annotations

import json
import re
from typing import Callable


class FakeLLM:
    name = "fake"

    def __init__(self, extract_fn: Callable | None = None, complete_fn: Callable | None = None, intent: str | None = None, fail: bool = False):
        self.extract_fn, self.complete_fn, self.intent, self.fail = extract_fn, complete_fn, intent, fail
        self.calls: list[dict] = []

    # --- LLM interface ---
    def complete(self, system: str, user: str, *, max_tokens: int | None = None) -> str:
        self.calls.append({"kind": "complete", "system": system, "user": user})
        if self.fail:
            return ""
        if self.complete_fn:
            return self.complete_fn(system, user)
        return self._default_answer(user)

    def extract(self, schema, system: str, user: str):
        self.calls.append({"kind": "extract", "schema": schema.__name__, "system": system, "user": user})
        if self.fail:
            return None
        if schema.__name__ == "IntentOut":
            return schema(intent=self.intent or "intake")
        if self.extract_fn:
            r = self.extract_fn(schema, system, user)
            if r is not None:
                return r if isinstance(r, schema) else schema.model_validate(r)
        return schema()

    # --- helpers ---
    @staticmethod
    def _default_answer(user: str) -> str:
        m = re.search(r"FACTS_JSON:\n(.*?)\nEND_FACTS", user, re.S)
        if not m:
            return "Happy to help with your AIVU learning plan."
        f = json.loads(m.group(1))
        cards = f.get("cards") or []
        if cards:
            lines = [f"Based on what you told me, here is a sensible order for you:"]
            for i, c in enumerate(cards, 1):
                lines.append(f"{i}. **{c['name']}** ({c['level']}, about {c['hours']} hours): {c.get('why', '')}")
            return "\n".join(lines)
        if f.get("faq"):
            return f["faq"][0]["text"][:400]
        return "Here is what I found in the AIVU catalog: " + "; ".join(h["name"] for h in f.get("hits", [])[:3] if h.get("name"))
