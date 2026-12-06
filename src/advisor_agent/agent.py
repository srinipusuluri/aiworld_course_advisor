"""Advisor: the public face of the agent (used by the CLI, the API and the tests)."""
from __future__ import annotations

import contextvars
import logging
import time
import uuid
from typing import Iterator

from advisor_core.retrieval import catalog
from langchain_core.messages import HumanMessage

from . import config, planning, rules
from .graph import build_graph
from .graphview import student_graph
from .llm import LLM, get_llm
from .memory import Memory, SqliteMemory
from .nodes import PASTE
from .sanitize import clean_text
from .state import StudentProfile

log = logging.getLogger("advisor.agent")


class ThreadOwnershipError(PermissionError):
    pass


def profile_summary(p: StudentProfile, intake_turns: int = 0) -> dict:
    cat = catalog()
    bg = {b["id"]: b["name"] for b in cat["backgrounds"]}
    role = {r["id"]: r["name"] for r in cat["roles"]}
    prog = {x["id"]: x["name"] for x in cat["programs"]}
    return {"background_id": p.background_id, "background": bg.get(p.background_id), "current_role": p.current_role,
            "years_experience": p.years_experience, "education": p.education, "goal_role_id": p.goal_role_id, "goal": role.get(p.goal_role_id) or p.goal_text,
            "goal_text": p.goal_text, "skills": p.skills, "known_programs": [{"id": k, "name": prog.get(k, k)} for k in p.known_programs],
            "hours_per_week": p.hours_per_week, "preferred_tier": p.preferred_tier, "linkedin_url": p.linkedin_url,
            "consent_stored": p.consent_stored, "missing": planning.missing(p)}


class Advisor:
    def __init__(self, llm: LLM | None = None, memory: Memory | None = None):
        self.llm = llm or get_llm()
        self.memory = memory or SqliteMemory()
        self.graph = build_graph(self.llm, self.memory)

    # ------------------------------------------------------------------ turns
    def _prepare(self, student_id: str, thread_id: str, message: str, consent: bool, force_paste: bool):
        owner = getattr(self.memory, "owner_of", lambda t: None)(thread_id)
        if owner and owner != student_id:
            raise ThreadOwnershipError("thread belongs to another student")
        cleaned = clean_text(message, config.MAX_PASTE_CHARS)
        paste = force_paste or rules.looks_like_paste(cleaned)
        if paste:
            token = PASTE.set(cleaned)
            content, user_text = f"[Pasted profile text, {len(cleaned)} characters: processed, raw text not stored]", ""
        else:
            token = None
            content = user_text = cleaned[:config.MAX_MESSAGE_CHARS]
        inp = {"messages": [HumanMessage(content=content, id=str(uuid.uuid4()))], "user_text": user_text, "is_paste": paste,
               "consent": consent, "student_id": student_id}
        return inp, {"configurable": {"thread_id": thread_id}}, token

    def stream_events(self, student_id: str, thread_id: str, message: str, consent: bool = True, force_paste: bool = False) -> Iterator[dict]:
        """Yields {"event": "status"|"final", ...}. The caller turns `final.message` into tokens (see api)."""
        t0 = time.perf_counter()
        # The pasted text lives in a ContextVar inside a private Context. Every step of the graph generator is driven
        # through ctx.run(): callers such as Starlette's StreamingResponse run each next() in a *fresh* copied context
        # (anyio.to_thread), so setting the var once in the caller's context would be lost after the first step.
        ctx = contextvars.copy_context()
        inp, cfg, _token = ctx.run(self._prepare, student_id, thread_id, message, consent, force_paste)
        it = ctx.run(self.graph.stream, inp, cfg, stream_mode="updates")
        try:
            while True:
                try:
                    upd = ctx.run(next, it)
                except StopIteration:
                    break
                for node, out in upd.items():
                    yield {"event": "status", "node": node}
                    if node == "plan_path" and out:   # deterministic cards are ready long before the LLM prose
                        yield {"event": "plan", "recommendations": out.get("recommendations", []),
                               "prerequisites": (out.get("plan") or {}).get("prerequisites", [])[:3], "path": out.get("path")}
        finally:
            ctx.run(it.close)   # client went away mid-turn: stop the graph at the next node boundary
        state = self.graph.get_state(cfg).values
        yield {"event": "final", **self._result(state, t0)}

    def turn(self, student_id: str, thread_id: str, message: str, consent: bool = True, force_paste: bool = False) -> dict:
        final = None
        for ev in self.stream_events(student_id, thread_id, message, consent, force_paste):
            final = ev
        return final

    def _result(self, state: dict, t0: float) -> dict:
        p = StudentProfile.model_validate(state.get("profile") or {})
        cards = state.get("recommendations", []) if state.get("intent") in ("recommend", "profile_paste", "intake", "followup", "faq") else []
        return {"message": state.get("answer", ""), "intent": state.get("intent"), "phase": state.get("phase"),
                "recommendations": state.get("recommendations", []) if state.get("phase") == "recommended" else [],
                "prerequisites": (state.get("plan") or {}).get("prerequisites", [])[:3] if state.get("intent") in ("recommend", "profile_paste", "intake") else [],
                "path": state.get("path") or None if state.get("phase") == "recommended" else None,
                "profile": profile_summary(p), "quick_replies": state.get("quick_replies", []), "guard": state.get("guard", {}),
                "returning": bool(state.get("returning")), "latency_ms": int((time.perf_counter() - t0) * 1000)}

    # ------------------------------------------------------------------ views / erase
    def state(self, thread_id: str) -> dict:
        return self.graph.get_state({"configurable": {"thread_id": thread_id}}).values or {}

    def graph_view(self, student_id: str, thread_id: str | None = None) -> dict:
        prof = self.memory.load_profile(student_id)
        recs = self.memory.load_recommendations(student_id)
        tids = [thread_id] if thread_id else self.memory.threads(student_id)
        for t in tids[:1]:
            if getattr(self.memory, "owner_of", lambda x: student_id)(t) not in (None, student_id):
                raise ThreadOwnershipError("thread belongs to another student")
            s = self.state(t)
            if s.get("profile"):
                prof = StudentProfile.model_validate(s["profile"])
                recs = s.get("recommendations") or recs
        return student_graph(student_id, prof, recs)

    def forget(self, student_id: str) -> dict:
        return self.memory.forget(student_id)
