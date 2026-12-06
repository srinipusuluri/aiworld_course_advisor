import json
import uuid

import pytest
from fastapi.testclient import TestClient

from advisor_agent.agent import Advisor
from advisor_agent.fake_llm import FakeLLM
from advisor_agent.memory import SqliteMemory
from advisor_api.app import create_app
from advisor_api.settings import Settings

from agent.fixtures import extract_fn

U = lambda: str(uuid.uuid4())


def make(tmp_path, **env):
    st = Settings()
    for k, v in env.items():
        setattr(st, k, v)
    adv = Advisor(llm=FakeLLM(extract_fn=extract_fn), memory=SqliteMemory(tmp_path / "p", tmp_path / "c"))
    return TestClient(create_app(adv, st)), adv


def events(resp):
    out, ev = [], None
    for line in resp.text.splitlines():
        if line.startswith("event: "):
            ev = line[7:]
        elif line.startswith("data: "):
            out.append((ev, json.loads(line[6:])))
    return out


def chat(c, sid, tid, msg, **kw):
    return c.post("/chat", json={"student_id": sid, "thread_id": tid, "message": msg, "consent_stored": True, **kw})


@pytest.fixture
def client(tmp_path):
    c, adv = make(tmp_path)
    yield c, adv


def test_chat_sse_schema(client):
    c, _ = client
    r = chat(c, U(), U(), "I'm a developer and I want to be an AI engineer")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    ev = events(r)
    names = [e for e, _ in ev]
    assert names[-1] == "done" and "status" in names and names.count("final") == 1 and names.index("token") < names.index("final")
    final = dict(ev)["final"]
    assert {"message", "intent", "phase", "recommendations", "path", "profile", "quick_replies", "latency_ms"} <= set(final)
    assert "".join(d["text"] for e, d in ev if e == "token") == final["message"]
    assert final["recommendations"][0]["link"].startswith("https://") and final["path"]["steps"]


def test_healthz(client):
    c, _ = client
    j = c.get("/healthz").json()
    assert j["kb_loaded"] is True and "llm_reachable" in j


def test_student_id_must_be_uuid(client):
    c, _ = client
    assert chat(c, "not-a-uuid", U(), "hi").status_code == 422
    assert c.get("/student/abc/graph").status_code == 422
    assert c.delete("/student/abc").status_code == 422


def test_validation_does_not_echo_input(client):
    c, _ = client
    r = c.post("/chat", json={"student_id": "x", "thread_id": U(), "message": "my secret phone 555-1234"})
    assert "secret" not in r.text


def test_graph_and_forget(client):
    c, adv = client
    sid, tid = U(), U()
    chat(c, sid, tid, "I'm a developer, I know Python and I want to be an AI engineer")
    g = c.get(f"/student/{sid}/graph", params={"thread_id": tid}).json()
    assert {"nodes", "edges"} <= set(g) and any(n["type"] == "Program" for n in g["nodes"])
    d = c.delete(f"/student/{sid}")
    assert d.status_code == 200 and d.json()["profile_deleted"]
    assert adv.memory.load_profile(sid) is None and not adv.state(tid)
    assert len(c.get(f"/student/{sid}/graph").json()["nodes"]) == 1   # just the empty Student node


def test_thread_of_other_student_forbidden(client):
    c, _ = client
    tid = U()
    chat(c, U(), tid, "hi")
    assert chat(c, U(), tid, "hi").status_code == 403


def test_upload_txt_ok_and_pii_not_echoed(client):
    c, adv = client
    sid, tid = U(), U()
    txt = b"Jane Roe jane@corp.com +1 212 555 0100\nExperience: Software developer, 8 years. Skills: Python, Go. Wants to become an AI engineer."
    r = c.post("/profile/upload", files={"file": ("cv.txt", txt, "text/plain")}, data={"student_id": sid, "thread_id": tid, "consent_stored": "true"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["profile"]["background_id"] == "bg:dev" and "jane@corp.com" not in json.dumps(j)
    assert "jane@corp.com" not in json.dumps(adv.state(tid), default=str)


def test_upload_pdf_ok(client):
    from pypdf import PdfWriter  # blank page has no text -> expect 422 no_text
    import io
    w = PdfWriter(); w.add_blank_page(100, 100); b = io.BytesIO(); w.write(b)
    c, _ = client
    r = c.post("/profile/upload", files={"file": ("cv.pdf", b.getvalue(), "application/pdf")}, data={"student_id": U(), "thread_id": U()})
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_text"


def test_upload_validation(tmp_path):
    c, _ = make(tmp_path, max_upload_bytes=2000)
    d = lambda: {"student_id": U(), "thread_id": U()}
    assert c.post("/profile/upload", files={"file": ("a.txt", b"x" * 3000)}, data=d()).status_code == 413
    assert c.post("/profile/upload", files={"file": ("a.exe", b"hello world " * 10)}, data=d()).status_code == 415
    assert c.post("/profile/upload", files={"file": ("a.txt", b"\x00\x01binary" * 20)}, data=d()).status_code == 400
    assert c.post("/profile/upload", files={"file": ("a.pdf", b"not a pdf at all " * 5)}, data=d()).status_code == 415   # magic bytes missing
    assert c.post("/profile/upload", files={"file": ("a.txt", b"%PDF-1.4 fake" + b"x" * 50)}, data=d()).status_code == 400   # pdf magic, txt name
    assert c.post("/profile/upload", files={"file": ("a.txt", b"")}, data=d()).status_code == 400
    assert c.post("/profile/upload", files={"file": ("a.txt", b"hello there " * 5)}, data={"student_id": "bad", "thread_id": U()}).status_code == 422


def test_body_limit(tmp_path):
    c, _ = make(tmp_path, max_body_bytes=500)
    r = c.post("/chat", content=b"{" + b" " * 2000 + b"}", headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_rate_limit_per_student_and_ip(tmp_path):
    c, _ = make(tmp_path, rate_student_per_min=2, rate_ip_per_min=100)
    sid = U()
    codes = [chat(c, sid, U(), "hi").status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert chat(c, sid, U(), "hi").headers.get("retry-after")
    c2, _ = make(tmp_path / "x" if (tmp_path / "x").mkdir() is None else tmp_path, rate_ip_per_min=2, rate_student_per_min=100)
    assert [chat(c2, U(), U(), "hi").status_code for _ in range(3)] == [200, 200, 429]


def test_thread_turn_cap(tmp_path):
    c, _ = make(tmp_path, max_turns_per_thread=2)
    sid, tid = U(), U()
    assert [chat(c, sid, tid, "hi").status_code for _ in range(3)] == [200, 200, 429]
    assert chat(c, sid, tid, "hi").json()["error"]["code"] == "turn_limit"


def test_thread_token_cap(tmp_path):
    c, _ = make(tmp_path, max_tokens_per_thread=10)
    sid, tid = U(), U()
    assert chat(c, sid, tid, "hello there my friend").status_code == 200
    assert chat(c, sid, tid, "hi").json()["error"]["code"] == "token_limit"


def test_message_too_long(tmp_path):
    c, _ = make(tmp_path, max_message_chars=50)
    assert chat(c, U(), U(), "x" * 100).status_code == 413


def test_cors(tmp_path, monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "http://localhost:5173,https://advisor.example.org")
    c, _ = make(tmp_path)
    ok = c.options("/chat", headers={"Origin": "https://advisor.example.org", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    assert ok.headers["access-control-allow-origin"] == "https://advisor.example.org"
    bad = c.options("/chat", headers={"Origin": "https://evil.com", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers
    assert c.get("/healthz", headers={"Origin": "http://localhost:5173"}).headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_exposes_retry_after(tmp_path, monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "http://localhost:5173")
    c, _ = make(tmp_path, rate_student_per_min=1, rate_ip_per_min=100)
    sid = U()
    h = {"Origin": "http://localhost:5173"}
    assert chat(c, sid, U(), "hi").status_code == 200
    r = c.post("/chat", json={"student_id": sid, "thread_id": U(), "message": "hi"}, headers=h)
    assert r.status_code == 429 and r.headers.get("retry-after")
    assert "retry-after" in r.headers["access-control-expose-headers"].lower()


def test_default_cors_origin(tmp_path, monkeypatch):
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    assert Settings().allowed_origins == ["http://localhost:5173"]


# ---------------------------------------------------------------- review regressions
PASTE = ("Jane Roe\nExperience: Senior software developer, 8 years at Acme. Python, Go.\nEducation: BSc Computer Science\nSkills: Python, Go\n"
         "Summary: I want to become an AI engineer. " + "Built APIs and services. " * 40)


def test_pasted_profile_over_sse_reaches_extractor(client):
    # Starlette runs each next() of the SSE generator in a fresh context: the paste must still reach profile_extract
    c, adv = client
    r = chat(c, U(), U(), PASTE)
    ev = events(r)
    assert [e for e, _ in ev if e in ("error", "final")] == ["final"], ev[-3:]
    final = dict(ev)["final"]
    assert final["intent"] == "profile_paste" and final["profile"]["background_id"] == "bg:dev"
    assert any("Acme" in x["user"] for x in adv.llm.calls if x["kind"] == "extract")


def test_plan_event_precedes_tokens(client):
    c, _ = client
    ev = events(chat(c, U(), U(), "I'm a developer and I want to be an AI engineer"))
    names = [e for e, _ in ev]
    assert names.count("plan") == 1 and names.index("plan") < names.index("token")
    plan, final = dict(ev)["plan"], dict(ev)["final"]
    assert plan["recommendations"] == final["recommendations"] and plan["path"] == final["path"]
    assert plan["prerequisites"] == final["prerequisites"]


def test_no_plan_event_for_intake_question(client):
    c, _ = client
    assert "plan" not in [e for e, _ in events(chat(c, U(), U(), "hello, I need advice"))]


def test_forget_and_second_message_refused_while_turn_in_flight(client):
    import threading
    c, adv = client
    started, go = threading.Event(), threading.Event()
    real = adv.stream_events

    def slow(*a, **k):
        for i, ev in enumerate(real(*a, **k)):
            if i == 0:
                started.set()
                go.wait(10)
            yield ev
    adv.stream_events = slow
    sid, tid = U(), U()
    res = {}
    th = threading.Thread(target=lambda: res.setdefault("r", chat(c, sid, tid, "I'm a developer and I want to be an AI engineer")))
    th.start()
    assert started.wait(10)
    try:
        assert c.delete(f"/student/{sid}").status_code == 409          # would otherwise be re-written by the running turn
        assert chat(c, sid, tid, "hi").status_code == 409
    finally:
        go.set()
        th.join(10)
    adv.stream_events = real
    assert res["r"].status_code == 200
    assert chat(c, sid, tid, "hi").status_code == 200                  # lock released
    assert c.delete(f"/student/{sid}").status_code == 200


def test_upload_pdf_with_text(client):
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).parent))
    from pdfgen import make_pdf
    c, _ = client
    pdf = make_pdf(["Jane Roe", "Experience: Software developer, 8 years. Skills: Python, Go.", "I want to become an AI engineer."])
    r = c.post("/profile/upload", files={"file": ("cv.pdf", pdf, "application/pdf")}, data={"student_id": U(), "thread_id": U()})
    assert r.status_code == 200, r.text
    assert r.json()["intent"] == "profile_paste" and r.json()["profile"]["background_id"] == "bg:dev"


def test_every_error_has_contract_shape(client):
    c, _ = client
    for r, code in [(c.get("/nope"), "not_found"), (c.put("/chat"), "method_not_allowed"), (c.get("/student/abc/graph"), "validation_error"),
                    (c.get(f"/student/{U()}/graph", params={"thread_id": "x"}), "validation_error"), (c.delete("/student/abc"), "validation_error")]:
        assert r.json()["error"]["code"] == code, r.text


def test_x_forwarded_for_ignored_unless_trusted_hops(tmp_path):
    c, _ = make(tmp_path, rate_ip_per_min=2, rate_student_per_min=100)
    codes = [c.delete(f"/student/{U()}", headers={"X-Forwarded-For": f"10.0.0.{i}"}).status_code for i in range(3)]
    assert codes == [200, 200, 429]                                       # spoofed header does not mint new IPs
    c2, _ = make(tmp_path / "h" if (tmp_path / "h").mkdir() is None else tmp_path, rate_ip_per_min=2, rate_student_per_min=100, trusted_proxy_hops=1)
    hdr = lambda ip: {"X-Forwarded-For": f"6.6.6.6, {ip}"}                # left part is client-controlled; right-most added by our proxy
    assert [c2.delete(f"/student/{U()}", headers=hdr("1.1.1.1")).status_code for _ in range(3)] == [200, 200, 429]
    assert c2.delete(f"/student/{U()}", headers=hdr("2.2.2.2")).status_code == 200


def test_access_log_redacts_student_ids():
    import logging
    from advisor_api.app import _RedactIds
    sid = U()
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("1.2.3.4:5", "DELETE", f"/student/{sid}", "1.1", 200), None)
    _RedactIds().filter(rec)
    assert sid not in rec.getMessage() and "/student/<id>" in rec.getMessage()
