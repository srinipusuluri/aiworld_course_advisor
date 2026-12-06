"""Shared, deterministic (no-LLM) logic for the AIVU Course Advisor."""
from .graph_ops import (load_graph, prerequisites_closure, course_prerequisites, learning_path, gap_analysis, rank_roles,
                        list_roles, list_backgrounds, estimate_weeks)
from .retrieval import search, valid_urls, link_for, resolve, Hit, RetrievalConfigError

__all__ = ["load_graph", "prerequisites_closure", "course_prerequisites", "learning_path", "gap_analysis", "rank_roles",
           "list_roles", "list_backgrounds", "estimate_weeks", "search", "valid_urls", "link_for", "resolve", "Hit",
           "RetrievalConfigError"]
