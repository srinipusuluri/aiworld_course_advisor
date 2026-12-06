"""Real Ollama (qwen3:8b). `make test-live`. Prints per-turn latency. Skipped when Ollama is not reachable."""
import re
import time
import uuid

import pytest

from advisor_agent.agent import Advisor
from advisor_agent.llm import get_llm, ollama_reachable
from advisor_agent.memory import SqliteMemory
from advisor_core import valid_urls

pytestmark = pytest.mark.live

PERSONAS = {
    "developer": (["I'm a backend software developer with 6 years of Java and Python. I want to become an AI engineer building LLM apps."],
                  "bg:dev", "role:aieng", lambda ids: "program:genai" in ids and "program:python" not in ids[:1]),
    "data_engineer": (["I'm a data engineer, 8 years of SQL, Snowflake and Airflow. I want to become an AI data architect."],
                      "bg:data", "role:dataarch", lambda ids: len(ids) >= 2),
    "business_analyst": (["I'm a business analyst with 5 years in banking. I want to become an AI product owner."],
                         "bg:ba", "role:po", lambda ids: ids[0] == "program:product"),
    "salesforce_architect": (["I'm a Salesforce architect with 12 years experience. I want to design AI agents for enterprises."],
                             "bg:arch", "role:aiarch", lambda ids: "program:genai" in ids or "program:architect" in ids),
    "consultant": (["I'm a solutions consultant in pre-sales for 4 years. I'd like to become a forward deployed engineer."],
                   "bg:cust", "role:fde", lambda ids: len(ids) >= 2),
    "career_switcher": (["I'm a career switcher, I have never coded. I want to become an AI engineer and can study 5 hours a week."],
                        "bg:new", "role:aieng", lambda ids: ids[0] in ("program:python", "program:math") and "program:ml" in ids[:3] or ids[:2] == ["program:python", "program:ml"]),
}
RESULTS = []


@pytest.fixture(scope="module")
def adv(tmp_path_factory):
    if not ollama_reachable():
        pytest.skip("Ollama not running")
    d = tmp_path_factory.mktemp("live")
    return Advisor(llm=get_llm("ollama"), memory=SqliteMemory(d / "p", d / "c"))


@pytest.mark.parametrize("name", PERSONAS)
def test_persona(adv, name):
    msgs, bg, role, ok = PERSONAS[name]
    sid, tid = str(uuid.uuid4()), str(uuid.uuid4())
    r, lat = None, []
    for m in msgs + ["I want to become " + {"role:aieng": "an AI engineer"}.get(role, "an " + role.split(":")[1])] * 2:
        t = time.perf_counter()
        r = adv.turn(sid, tid, m)
        lat.append(int((time.perf_counter() - t) * 1000))
        if r["phase"] == "recommended":
            break
    ids = [c["program_id"] for c in r["recommendations"]]
    RESULTS.append((name, r["profile"]["background_id"], r["profile"]["goal_role_id"], r["path"]["kind"] if r["path"] else None, ids,
                    r["guard"], lat))
    print(f"\n[{name}] bg={r['profile']['background_id']} goal={r['profile']['goal_role_id']} path={r['path']['kind']} recs={ids} latency_ms={lat}\n{r['message']}\n")
    assert r["phase"] == "recommended" and r["profile"]["background_id"] == bg and r["profile"]["goal_role_id"] == role
    assert ids and ok(ids), ids
    allowed = {u.rstrip("/").lower() for u in valid_urls()}
    urls = {u.rstrip(").,*") for u in re.findall(r"https?://[^\s]+", r["message"])}
    assert urls and all(u.rstrip("/").lower() in allowed for u in urls), urls - allowed
    assert "<think" not in r["message"].lower()
    if name == "developer":   # structured extraction must fill more than the two slots the regexes already cover
        p = r["profile"]
        assert p["years_experience"] == 6 and {"java", "python"} <= {s.lower() for s in p["skills"]}, p


def test_live_followup_faq_offtopic(adv):
    sid, tid = str(uuid.uuid4()), str(uuid.uuid4())
    adv.turn(sid, tid, "I'm a software developer and I want to be an AI engineer")
    for msg, intent in [("Why not Robotics?", "followup"), ("Is this an accredited degree?", "faq"), ("What's a good pasta recipe?", "offtopic")]:
        t = time.perf_counter()
        r = adv.turn(sid, tid, msg)
        ms = int((time.perf_counter() - t) * 1000)
        print(f"\n[{msg}] intent={r['intent']} {ms}ms guard={r['guard']}\n{r['message']}\n")
        assert r["intent"] == intent and "<think" not in r["message"].lower()
        allowed = {u.rstrip("/").lower() for u in valid_urls()}
        assert all(u.rstrip(").,*/").lower() in allowed for u in re.findall(r"https?://[^\s]+", r["message"]))
    assert "not" in r["message"].lower() or "only" in r["message"].lower()
