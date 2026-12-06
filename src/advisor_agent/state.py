"""Typed profile + LangGraph state."""
from __future__ import annotations

from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field, field_validator

BACKGROUND_IDS = ("bg:dev", "bg:data", "bg:ba", "bg:arch", "bg:cust", "bg:new")
ROLE_IDS = ("role:aieng", "role:dataarch", "role:po", "role:fde", "role:aiarch", "role:mlops")
TIERS = ("week", "month", "m3", "m6", "y1", "y2")
Intent = Literal["intake", "profile_paste", "recommend", "followup", "faq", "offtopic", "smalltalk"]
INTENTS = ("intake", "profile_paste", "recommend", "followup", "faq", "offtopic", "smalltalk")


class StudentProfile(BaseModel):
    background_id: str | None = None       # one of BACKGROUND_IDS
    current_role: str | None = None
    years_experience: float | None = None
    skills: list[str] = Field(default_factory=list)
    education: str | None = None
    goal_role_id: str | None = None        # one of ROLE_IDS
    goal_text: str | None = None
    known_programs: list[str] = Field(default_factory=list)   # portal program ids
    hours_per_week: float | None = None
    preferred_tier: str | None = None      # one of TIERS
    linkedin_url: str | None = None        # reference only; never fetched
    consent_stored: bool = False

    @field_validator("background_id")
    @classmethod
    def _bg(cls, v):
        return v if v in BACKGROUND_IDS else None

    @field_validator("goal_role_id")
    @classmethod
    def _role(cls, v):
        return v if v in ROLE_IDS else None

    @field_validator("preferred_tier")
    @classmethod
    def _tier(cls, v):
        return v if v in TIERS else None

    @field_validator("years_experience", "hours_per_week")
    @classmethod
    def _num(cls, v):
        return v if v is not None and 0 < v <= 80 else None


class AgentState(TypedDict, total=False):
    # persisted across turns (checkpointed)
    messages: Annotated[list, add_messages]
    profile: dict
    recommendations: list[dict]
    phase: str                      # intake | recommended | followup
    summary: str
    intake_turns: int
    asked_slot: str | None
    student_id: str
    returning: bool
    # per-turn (reset by `ingest`)
    user_text: str
    consent: bool
    intent: str
    is_paste: bool
    facts: dict
    plan: dict
    draft: str
    mode: str                       # which composer produced the draft: intake|recommend|followup|faq|template
    answer: str
    path: dict
    quick_replies: list[dict]
    guard: dict
    ready: bool
