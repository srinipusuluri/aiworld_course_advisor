"""FastAPI app: SSE chat, résumé upload, student graph, forget-me, health.  Run: `make api`."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
import uuid
import weakref
from typing import Annotated

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from .limits import SlidingWindow, ThreadBudget
from .settings import Settings
from .upload import UploadError, extract_text

log = logging.getLogger("advisor.api")
UUID_RX = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", re.I)


def _uuid(v: str) -> str:
    if not isinstance(v, str) or not UUID_RX.match(v):
        raise ValueError("must be a UUID")
    return v.lower()


class ChatRequest(BaseModel):
    student_id: str
    thread_id: str
    message: str = Field(min_length=1)
    consent_stored: bool = False   # student agreed to keep their profile between visits

    _s = field_validator("student_id", "thread_id")(lambda cls, v: _uuid(v))


def err(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def chunk_tokens(text: str, n: int = 3):
    """Re-chunk the guard-approved answer into small pieces (word groups, whitespace preserved)."""
    parts = re.findall(r"\S+\s*|\s+", text)
    for i in range(0, len(parts), n):
        yield "".join(parts[i:i + n])


class BodyLimit:
    """ASGI middleware: reject oversized request bodies (by Content-Length and by bytes actually received)."""

    def __init__(self, app, limit_for):
        self.app, self.limit_for = app, limit_for

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = self.limit_for(scope["path"])
        headers = dict(scope["headers"])
        cl = headers.get(b"content-length")
        if cl and cl.isdigit() and int(cl) > limit:
            return await err(413, "too_large", "request body too large")(scope, receive, send)
        seen = 0
        sent = False

        async def guarded():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    raise _TooLarge()
            return msg

        async def tracking_send(m):
            nonlocal sent
            sent = True
            await send(m)

        try:
            await self.app(scope, guarded, tracking_send)
        except _TooLarge:
            if not sent:
                await err(413, "too_large", "request body too large")(scope, receive, send)


class _TooLarge(Exception):
    pass


class _SSEResponse(StreamingResponse):
    """StreamingResponse that always closes its generator. Starlette (ASGI spec >= 2.4) turns a send to a vanished client into
    ClientDisconnect and leaves the body iterator suspended; it is then freed only by the cyclic GC, which on an idle server can
    be minutes or never, so the thread's busy lock (and the half-run graph) would leak. Closing it runs the generator's finally."""

    def __init__(self, gen, **kw):
        super().__init__(gen, **kw)
        self._gen = gen

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            try:
                self._gen.close()
            except ValueError:   # still executing in a worker thread: its own finally / the weakref finalizer release later
                pass


class _RedactIds(logging.Filter):
    """uvicorn's access log prints request paths, and /student/{id} carries the student UUID (the capability): redact it."""

    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(UUID_ANY.sub("<id>", a) if isinstance(a, str) else a for a in record.args)
        return True


UUID_ANY = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def create_app(advisor=None, settings: Settings | None = None, advisor_factory=None) -> FastAPI:
    st = settings or Settings()
    app = FastAPI(title="AIVU Course Advisor API", version="0.1.0", docs_url="/docs", redoc_url=None)
    holder = {"advisor": advisor}
    init_lock = threading.Lock()
    ip_limiter = SlidingWindow(st.rate_ip_per_min)
    student_limiter = SlidingWindow(st.rate_student_per_min)
    budget = ThreadBudget(st.max_turns_per_thread, st.max_tokens_per_thread)
    busy: dict[str, tuple[float, object, str]] = {}   # thread_id -> (start, owner token, student_id); entries >240 s are stale
    busy_lock = threading.Lock()

    class _Busy:
        def __init__(self, tid, sid):
            self.tid, self.sid, self.token = tid, sid, object()

        def acquire(self) -> bool:
            with busy_lock:
                cur = busy.get(self.tid)
                if cur and time.monotonic() - cur[0] < 240:
                    return False
                busy[self.tid] = (time.monotonic(), self.token, self.sid)
                return True

        def release(self):   # idempotent, and never releases a lock that a later request now holds
            with busy_lock:
                if (cur := busy.get(self.tid)) and cur[1] is self.token:
                    busy.pop(self.tid, None)

    def student_busy(sid: str) -> bool:
        now = time.monotonic()
        with busy_lock:
            return any(v[2] == sid and now - v[0] < 240 for v in busy.values())
    app.state.settings, app.state.budget = st, budget
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, _RedactIds) for f in access.filters):
        access.addFilter(_RedactIds())

    def get_advisor():
        with init_lock:
            if holder["advisor"] is None:
                from advisor_agent.agent import Advisor
                holder["advisor"] = advisor_factory() if advisor_factory else Advisor()
            return holder["advisor"]

    # --- middleware (added last = outermost) ---
    app.add_middleware(BodyLimit, limit_for=lambda p: st.max_upload_bytes + 65_536 if p == "/profile/upload" else st.max_body_bytes)
    app.add_middleware(CORSMiddleware, allow_origins=st.allowed_origins, allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
                       allow_headers=["Content-Type"], expose_headers=["Retry-After"], allow_credentials=False, max_age=600)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):   # never echo the input back (may hold PII)
        fields = sorted({".".join(str(x) for x in e["loc"][1:]) or str(e["loc"][0]) for e in exc.errors()})
        return err(422, "validation_error", "invalid request fields: " + ", ".join(fields))

    @app.exception_handler(StarletteHTTPException)   # also routing 404/405, so every error has the documented shape
    async def _http(request: Request, exc: StarletteHTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return err(exc.status_code, code, str(exc.detail), getattr(exc, "headers", None))

    def client_ip(request: Request) -> str:
        """Socket peer, unless TRUSTED_PROXY_HOPS=n: then the n-th X-Forwarded-For entry from the right (the address our own
        trusted proxy chain saw). Entries further left are client-controlled and never used. Run uvicorn with
        --no-proxy-headers so it does not rewrite the peer from X-Forwarded-For itself (its default trusts 127.0.0.1)."""
        peer = request.client.host if request.client else "unknown"
        if st.trusted_proxy_hops <= 0:
            return peer
        xff = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
        return xff[-st.trusted_proxy_hops] if len(xff) >= st.trusted_proxy_hops else peer

    def gate(request: Request, student_id: str | None = None):
        ok, retry = ip_limiter.allow(client_ip(request))
        if not ok:
            raise _Limited("rate_limited_ip", retry)
        if student_id:
            ok, retry = student_limiter.allow(student_id)
            if not ok:
                raise _Limited("rate_limited_student", retry)

    class _Limited(Exception):
        def __init__(self, code, retry):
            self.code, self.retry = code, retry

    @app.exception_handler(_Limited)
    async def _limited(request: Request, exc: _Limited):
        return err(429, exc.code, "too many requests, slow down", {"Retry-After": str(exc.retry)})

    class _Invalid(Exception):
        pass

    @app.exception_handler(_Invalid)
    async def _invalid(request: Request, exc: _Invalid):
        return err(422, "validation_error", str(exc))

    def check_student_id(student_id: str) -> str:
        try:
            return _uuid(student_id)
        except ValueError:
            raise _Invalid("student_id must be a UUID") from None

    # --- endpoints ---
    @app.get("/healthz")
    def healthz():
        kb, llm_ok, detail = False, False, {}
        try:
            from advisor_core import load_graph
            from advisor_core.retrieval import catalog, _collection
            from advisor_core import kbpaths
            c = catalog()
            load_graph()
            col = _collection(str(kbpaths.chroma_path()), kbpaths.embed_model())
            kb = True
            detail["kb"] = {"programs": c["meta"]["counts"]["programs"], "courses": c["meta"]["counts"]["courses"], "chunks": col.count()}
        except Exception as e:
            detail["kb_error"] = type(e).__name__
        try:
            a = holder["advisor"]
            name = a.llm.name if a else None
            if a is None:
                import os
                prov = (os.environ.get("LLM_PROVIDER") or "ollama").lower()
                name = prov
            if name and name.startswith("ollama") or name == "ollama":
                from advisor_agent.llm import ollama_reachable
                llm_ok = ollama_reachable()
            else:
                llm_ok = bool(name)   # bedrock / fake: constructible, not probed (no spend on health checks)
            detail["llm"] = name
        except Exception as e:
            detail["llm_error"] = type(e).__name__
        body = {"status": "ok" if kb and llm_ok else "degraded", "kb_loaded": kb, "llm_reachable": llm_ok, **detail}
        return JSONResponse(body, status_code=200 if kb else 503)

    def stream_turn(advisor, student_id, thread_id, message, consent, force_paste, lock):
        def gen():
            sent_status: set[str] = set()
            events = advisor.stream_events(student_id, thread_id, message, consent, force_paste)
            try:
                final = None
                for ev in events:
                    if ev["event"] == "status":
                        if ev["node"] not in sent_status:
                            sent_status.add(ev["node"])
                            yield sse("status", {"node": ev["node"]})
                    elif ev["event"] == "plan":    # deterministic cards, available before the LLM writes the prose
                        yield sse("plan", {k: v for k, v in ev.items() if k != "event"})
                    else:
                        final = ev
                if final is None:
                    raise RuntimeError("no result")
                text = final["message"]
                for piece in chunk_tokens(text):
                    yield sse("token", {"text": piece})
                budget.add(thread_id, len(message), len(text))
                payload = {k: v for k, v in final.items() if k != "event"}
                yield sse("final", payload)
                log.info("chat ok student=%s intent=%s ms=%s", hashlib.sha1(student_id.encode()).hexdigest()[:8], final.get("intent"), final.get("latency_ms"))
            except GeneratorExit:   # client disconnected: stop the graph, release the thread, send nothing more
                raise
            except Exception as e:
                log.error("chat failed: %s", type(e).__name__)   # exception text may echo user input: log type only
                yield sse("error", {"code": "internal_error", "message": "The advisor hit a problem. Please try again."})
            finally:
                events.close()
                lock.release()
            yield sse("done", {})
        g = gen()
        weakref.finalize(g, lock.release)   # also covers a stream that never started (client gone before the first chunk)
        return g

    @app.post("/chat")
    def chat(req: ChatRequest, request: Request):
        gate(request, req.student_id)
        if len(req.message) > st.max_message_chars:
            return err(413, "message_too_long", f"message is limited to {st.max_message_chars} characters")
        why = budget.check(req.thread_id)
        if why:
            return err(429, why, "this conversation reached its limit; start a new thread")
        advisor_ = get_advisor()
        owner = getattr(advisor_.memory, "owner_of", lambda t: None)(req.thread_id)
        if owner and owner != req.student_id:
            return err(403, "forbidden", "thread does not belong to this student")
        lock = _Busy(req.thread_id, req.student_id)
        if not lock.acquire():
            return err(409, "busy", "previous message is still being answered")
        return _SSEResponse(stream_turn(advisor_, req.student_id, req.thread_id, req.message, req.consent_stored, False, lock),
                                 media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/profile/upload")
    async def upload(request: Request, file: Annotated[UploadFile, File()], student_id: Annotated[str, Form()], thread_id: Annotated[str, Form()],
                     consent_stored: Annotated[bool, Form()] = False):
        try:
            student_id, thread_id = _uuid(student_id), _uuid(thread_id)
        except ValueError:
            return err(422, "validation_error", "student_id and thread_id must be UUIDs")
        gate(request, student_id)
        data = await file.read(st.max_upload_bytes + 1)
        from starlette.concurrency import run_in_threadpool
        try:   # pypdf is CPU-bound and can be slow on hostile files: keep it off the event loop
            text = await run_in_threadpool(extract_text, data, file.filename, st.max_upload_bytes)
        except UploadError as e:
            return err(e.status, e.code, str(e))
        why = budget.check(thread_id)
        if why:
            return err(429, why, "this conversation reached its limit; start a new thread")
        advisor_ = get_advisor()
        owner = getattr(advisor_.memory, "owner_of", lambda t: None)(thread_id)
        if owner and owner != student_id:
            return err(403, "forbidden", "thread does not belong to this student")
        lock = _Busy(thread_id, student_id)
        if not lock.acquire():
            return err(409, "busy", "previous message is still being answered")
        try:
            res = await run_in_threadpool(advisor_.turn, student_id, thread_id, text, consent_stored, True)
            budget.add(thread_id, 200, len(res["message"]))
        except Exception as e:
            log.error("upload failed: %s", type(e).__name__)
            return err(500, "internal_error", "could not process the file")
        finally:
            lock.release()
        return res

    @app.get("/student/{student_id}/graph")
    def student_graph(student_id: str, request: Request, thread_id: Annotated[str | None, Query()] = None):
        student_id = check_student_id(student_id)
        gate(request, student_id)
        if thread_id is not None:
            try:
                thread_id = _uuid(thread_id)
            except ValueError:
                raise _Invalid("thread_id must be a UUID") from None
        try:
            return get_advisor().graph_view(student_id, thread_id)
        except PermissionError:
            return err(403, "forbidden", "thread does not belong to this student")

    @app.delete("/student/{student_id}")
    def forget(student_id: str, request: Request):
        student_id = check_student_id(student_id)
        gate(request, student_id)
        if student_busy(student_id):   # an in-flight turn would re-write the profile/checkpoint right after we delete it
            return err(409, "busy", "a message is still being answered; try again when it has finished")
        a = get_advisor()
        tids = a.memory.threads(student_id)
        res = a.forget(student_id)
        budget.drop(tids)
        return {"deleted": True, **res}

    return app


app = create_app()
