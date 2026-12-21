"""Backward-compatible facade delegating to the centralized ai_engine.services package.

All core NLP, ML, document extraction, recommendation, interview, market analysis,
and verification logic now lives once inside `ai_engine/services/`.
"""

from ai_engine.services import (
    CAREER_ROLE_PROFILES,
    SOFT_SKILLS,
    TECH_SKILLS,
    compute_job_market_insights,
    evaluate_interview_answer,
    evaluate_resume,
    extract_document_text,
    generate_mock_questions,
    parse_resume_text,
    recommend_careers,
    recommend_courses,
    recommend_jobs,
    transcribe_audio_with_whisper,
    verify_certificate_document,
)

__all__ = [
    "TECH_SKILLS",
    "SOFT_SKILLS",
    "CAREER_ROLE_PROFILES",
    "extract_document_text",
    "parse_resume_text",
    "evaluate_resume",
    "recommend_jobs",
    "recommend_careers",
    "recommend_courses",
    "compute_job_market_insights",
    "generate_mock_questions",
    "transcribe_audio_with_whisper",
    "evaluate_interview_answer",
    "verify_certificate_document",
]
