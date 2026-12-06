"""Wire the nodes into the LangGraph state machine (see PLAN section 4)."""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from .llm import LLM
from .memory import Memory
from .nodes import build_nodes
from .state import AgentState


def build_graph(llm: LLM, memory: Memory):
    n = build_nodes(llm, memory)
    g = StateGraph(AgentState)
    for name, fn in n.items():
        g.add_node(name, fn)
    g.add_edge(START, "ingest")
    g.add_edge("ingest", "router")
    g.add_conditional_edges("router", lambda s: {
        "profile_paste": "profile_extract", "intake": "profile_extract", "recommend": "profile_extract",
        "followup": "retrieve", "faq": "retrieve", "offtopic": "offtopic_reply", "smalltalk": "smalltalk_reply"}[s["intent"]],
        ["profile_extract", "retrieve", "offtopic_reply", "smalltalk_reply"])
    g.add_edge("profile_extract", "update_memory")
    g.add_conditional_edges("update_memory", lambda s: "retrieve" if s["ready"] else "intake_ask", ["retrieve", "intake_ask"])
    g.add_conditional_edges("retrieve", lambda s: "compose" if s["intent"] in ("followup", "faq") else "plan_path", ["compose", "plan_path"])
    g.add_edge("plan_path", "compose")
    for src in ("compose", "intake_ask", "offtopic_reply", "smalltalk_reply"):
        g.add_edge(src, "link_guard")
    g.add_edge("link_guard", "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=memory.checkpointer)
