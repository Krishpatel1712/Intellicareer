"""Transparent AI Interview Answer Evaluation Service."""

from __future__ import annotations

from typing import Any

from .common import tfidf_similarity


def evaluate_interview_answer(
    question_text: str,
    expected_keywords: list[str] | None,
    transcript: str,
    job_role: str = "",
) -> dict[str, Any]:
    """Evaluate answer relevance, correctness, completeness, and clarity deterministically.

    Clearly labeled as an assessment aid rather than a definitive measure of ability.
    """
    clean = (transcript or "").strip()
    if not clean:
        return {
            "accuracy_score": 0.0,
            "relevance_score": 0.0,
            "completeness_score": 0.0,
            "overall_score": 0.0,
            "feedback": "No answer text/transcript provided. Submit a written answer or enable Whisper audio transcription.",
            "strengths": [],
            "improvements": ["Provide a clear explanation covering core concepts and a concrete example."],
            "evaluation_provider": "Transparent Rubric Evaluator (Assessment Aid)",
        }

    low = clean.lower()
    words = len(clean.split())
    kw = [k.lower().strip() for k in (expected_keywords or []) if str(k).strip()]
    matched_kw = [k for k in kw if k in low]
    missing_kw = [k for k in kw if k not in low]

    kw_ratio = (len(matched_kw) / len(kw)) if kw else 0.5
    sim = tfidf_similarity(clean, f"{question_text} {' '.join(kw)} {job_role}")

    has_example = any(p in low for p in ("for example", "for instance", "in my project", "when i built", "such as", "e.g."))
    has_structure = any(p in low for p in ("first", "second", "however", "because", "therefore", "finally"))

    accuracy = round(min(100.0, kw_ratio * 85.0 + (15.0 if matched_kw else 5.0)), 1)
    relevance = round(min(100.0, sim * 140.0 + (20.0 if matched_kw else 0.0)), 1)
    completeness = round(min(100.0, (min(words, 85) / 85.0) * 85.0 + (10.0 if has_example else 0.0) + (5.0 if has_structure else 0.0)), 1)
    overall = round(accuracy * 0.40 + relevance * 0.35 + completeness * 0.25, 1)

    strengths, improvements = [], []
    if matched_kw:
        strengths.append(f"Covered key concepts: {', '.join(matched_kw)}.")
    if has_example:
        strengths.append("Included a concrete example to support the explanation.")
    if has_structure:
        strengths.append("Logical reasoning/transition markers improve clarity.")
    if words >= 35:
        strengths.append(f"Substantive explanation length ({words} words).")

    if missing_kw:
        improvements.append(f"Missing core concepts: {', '.join(missing_kw)}.")
    if not has_example:
        improvements.append("Add a short real-world or project example ('for example, in my project...').")
    if words < 25:
        improvements.append("Expand the explanation with trade-offs or implementation details.")

    if missing_kw:
        example_tip = (
            f"Better-structured answer template: Define the core idea briefly, explain how "
            f"{', '.join(missing_kw[:3])} work in practice, and finish with a brief project example."
        )
        improvements.append(example_tip)

    feedback = (
        f"[AI Assessment Aid — not a definitive measure of candidate ability] "
        f"Evaluated {words} words against {len(kw)} expected concept(s) ({len(matched_kw)} covered)."
    )
    return {
        "accuracy_score": accuracy,
        "relevance_score": relevance,
        "completeness_score": completeness,
        "overall_score": overall,
        "feedback": feedback,
        "strengths": strengths,
        "improvements": improvements,
        "evaluation_provider": "TF-IDF + Concept Coverage Rubric (Assessment Aid)",
    }
