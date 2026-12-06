"""LLM provider factory + the tiny interface the agent depends on (so tests can swap in a FakeLLM).

LLM_PROVIDER=ollama (default) | bedrock.  Qwen3 "thinking" is switched off at the API level
(langchain-ollama `reasoning=False`, which sends think=false) and any stray <think> block is stripped defensively.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Protocol, TypeVar

from pydantic import BaseModel

log = logging.getLogger("advisor.llm")
T = TypeVar("T", bound=BaseModel)
_THINK = re.compile(r"<think>.*?</think>\s*|<think>.*\Z", re.S | re.I)


def strip_think(text: str) -> str:
    return _THINK.sub("", text or "").strip()


class LLM(Protocol):
    name: str

    def complete(self, system: str, user: str, *, max_tokens: int | None = None) -> str: ...
    def extract(self, schema: type[T], system: str, user: str) -> T | None: ...


class LangChainLLM:
    """Wraps any LangChain BaseChatModel. Never raises on model errors: complete() -> "" and extract() -> None, so the
    caller falls back to deterministic output."""

    def __init__(self, model, name: str, extract_method: str | None = None):
        self.model, self.name, self.extract_method = model, name, extract_method

    def complete(self, system: str, user: str, *, max_tokens: int | None = None) -> str:
        from langchain_core.messages import HumanMessage, SystemMessage
        try:
            m = self.model.bind(max_tokens=max_tokens) if (max_tokens and self.name.startswith("bedrock")) else self.model
            r = m.invoke([SystemMessage(system), HumanMessage(user)])
            c = r.content if isinstance(r.content, str) else "".join(b.get("text", "") for b in r.content if isinstance(b, dict))
            return strip_think(c)
        except Exception as e:  # network down, model missing, timeout...
            log.warning("llm.complete failed: %s", type(e).__name__)
            return ""

    def extract(self, schema: type[T], system: str, user: str) -> T | None:
        from langchain_core.messages import HumanMessage, SystemMessage
        for _ in range(2):
            try:
                kw = {"method": self.extract_method} if self.extract_method else {}
                r = self.model.with_structured_output(schema, **kw).invoke([SystemMessage(system), HumanMessage(user)])
                if isinstance(r, schema):
                    return r
                if isinstance(r, dict):
                    return schema.model_validate(r)
            except Exception as e:
                log.warning("llm.extract failed: %s", type(e).__name__)
        return None


def get_llm(provider: str | None = None) -> LLM:
    provider = (provider or os.environ.get("LLM_PROVIDER") or "ollama").lower()
    if provider == "ollama":
        from langchain_ollama import ChatOllama
        model = os.environ.get("OLLAMA_MODEL", "qwen3:8b")
        m = ChatOllama(model=model, base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434"), temperature=0.2,
                       reasoning=False,            # qwen3: no <think> output
                       num_ctx=8192, num_predict=900, keep_alive="30m", client_kwargs={"timeout": 180})
        # qwen3 + Ollama's constrained json_schema decoding fills only one or two fields and leaves skills/role/years/education
        # empty even when stated; tool calling extracts the full profile (checked against qwen3:8b)
        return LangChainLLM(m, f"ollama:{model}", extract_method="function_calling")
    if provider == "bedrock":
        try:
            from langchain_aws import ChatBedrockConverse
        except ImportError as e:
            raise RuntimeError("Bedrock needs the optional extra: `uv sync --extra bedrock`") from e
        model_id = os.environ.get("BEDROCK_MODEL_ID")
        if not model_id:
            raise RuntimeError("set BEDROCK_MODEL_ID for LLM_PROVIDER=bedrock")
        m = ChatBedrockConverse(model=model_id, region_name=os.environ.get("AWS_REGION", "us-east-1"), temperature=0.2, max_tokens=1024)
        return LangChainLLM(m, f"bedrock:{model_id}")
    if provider == "fake":  # offline demo / API smoke tests
        from .fake_llm import FakeLLM
        return FakeLLM()
    raise ValueError(f"unknown LLM_PROVIDER {provider!r} (ollama|bedrock)")


def ollama_reachable(timeout: float = 2.0) -> bool:
    import httpx
    try:
        return httpx.get(os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434") + "/api/tags", timeout=timeout).status_code == 200
    except Exception:
        return False
