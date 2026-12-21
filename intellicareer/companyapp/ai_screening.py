"""Backward-compatible facade delegating to ai_engine.services.candidate_ranker."""

from ai_engine.services.candidate_ranker import rank_applications, screen_application

__all__ = ["screen_application", "rank_applications"]
