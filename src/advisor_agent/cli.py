"""Interactive chat: `uv run python -m advisor_agent.cli [--student-id ID] [--thread ID] [--provider ollama|bedrock|fake]`."""
from __future__ import annotations

import argparse
import uuid


def main(argv=None):
    ap = argparse.ArgumentParser(description="AIVU Course Advisor (CLI)")
    ap.add_argument("--student-id", default=None, help="anonymous student id (default: new UUID; reuse it to be recognised)")
    ap.add_argument("--thread", default=None, help="thread id to resume (default: new)")
    ap.add_argument("--provider", default=None, help="ollama | bedrock | fake (default: $LLM_PROVIDER or ollama)")
    ap.add_argument("--no-store", action="store_true", help="do not keep a long-term profile (no consent)")
    ap.add_argument("--forget", action="store_true", help="delete everything stored for --student-id and exit")
    a = ap.parse_args(argv)

    from .agent import Advisor
    from .llm import get_llm
    adv = Advisor(llm=get_llm(a.provider))
    sid = a.student_id or str(uuid.uuid4())
    if a.forget:
        print(adv.forget(sid))
        return
    tid = a.thread or str(uuid.uuid4())
    print(f"AIVU Course Advisor  [{adv.llm.name}]  student={sid}  thread={tid}\n(type 'quit' to exit, '/forget' to erase your data)\n")
    while True:
        try:
            msg = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not msg:
            continue
        if msg in ("quit", "exit"):
            break
        if msg == "/forget":
            print(adv.forget(sid))
            continue
        for ev in adv.stream_events(sid, tid, msg, consent=not a.no_store):
            if ev["event"] == "final":
                print(f"\nadvisor> {ev['message']}\n")
                if ev["quick_replies"]:
                    print("   [" + " | ".join(q["label"] for q in ev["quick_replies"][:6]) + "]")
                print(f"   ({ev['intent']}, {ev['latency_ms']} ms)\n")


if __name__ == "__main__":
    main()
