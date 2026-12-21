"""Interview Performance Report Generator (honest, measurable metrics only)."""

from __future__ import annotations

from typing import Any


def generate_interview_report(session) -> dict[str, Any]:
    """Aggregate real question & answer evaluations for a MockInterviewSession."""
    questions = list(session.questions.select_related("answer").order_by("order", "id"))
    total_q = len(questions)
    answered_items = []
    scores = []
    strong_areas = []
    weak_areas = []
    technical_gaps: list[str] = []

    for q in questions:
        ans = getattr(q, "answer", None)
        if not ans:
            answered_items.append({
                "order": q.order,
                "topic": q.topic,
                "question_text": q.question_text,
                "answered": False,
                "overall_score": None,
                "feedback": "Unanswered.",
            })
            weak_areas.append(f"{q.topic} (unanswered)")
            continue

        sc = float(ans.overall_score or 0.0)
        scores.append(sc)
        answered_items.append({
            "order": q.order,
            "topic": q.topic,
            "question_text": q.question_text,
            "answered": True,
            "overall_score": sc,
            "accuracy_score": float(ans.accuracy_score or 0.0),
            "relevance_score": float(ans.relevance_score or 0.0),
            "completeness_score": float(ans.completeness_score or 0.0),
            "feedback": ans.feedback,
        })
        if sc >= 70.0:
            strong_areas.append(f"{q.topic} ({sc}/100)")
        else:
            weak_areas.append(f"{q.topic} ({sc}/100)")
            # Collect missing expected keywords explicitly cited in improvements
            low_trans = (ans.transcript or "").lower()
            for kw in (q.expected_keywords or []):
                if str(kw).lower() not in low_trans and str(kw) not in technical_gaps:
                    technical_gaps.append(str(kw))

    overall = round(sum(scores) / len(scores), 1) if scores else 0.0
    recommendations = []
    if technical_gaps:
        recommendations.append(f"Review and practice explaining: {', '.join(technical_gaps[:8])}.")
    if len(scores) < total_q:
        recommendations.append(f"Complete the remaining {total_q - len(scores)} unanswered question(s) for a full baseline.")
    if overall < 70 and scores:
        recommendations.append("Structure responses as: concept definition → trade-off → concrete project example.")
    if overall >= 75 and len(scores) == total_q:
        recommendations.append("Strong mock performance — practice timed system/project deep-dives next.")

    limitations_note = (
        "This report evaluates strictly text/transcribed answer relevance, concept coverage, and completeness. "
        "It does NOT fabricate eye-contact, facial-expression, emotion, or confidence scores from video/audio. "
        "Treat AI feedback as a structured preparation aid rather than a definitive hiring judgment."
    )

    return {
        "session_id": session.id,
        "job_role": session.job_role,
        "total_questions": total_q,
        "answered_questions": len(scores),
        "overall_score": overall,
        "question_breakdown": answered_items,
        "strong_areas": strong_areas,
        "weak_areas": weak_areas,
        "technical_skill_gaps": technical_gaps[:10],
        "recommendations": recommendations,
        "limitations_note": limitations_note,
    }
