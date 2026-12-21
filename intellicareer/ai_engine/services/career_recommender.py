"""AI Career Path Recommendation Engine (top-5 similarity-matched roles)."""

from __future__ import annotations

from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .common import CAREER_ROLE_PROFILES, normalize_skill_list


def recommend_careers(
    student_skills: list[str] | str,
    extra_text: str = "",
    top_n: int = 5,
) -> list[dict[str, Any]]:
    """Return top-N career path recommendations with required skills & gaps."""
    norm_skills = normalize_skill_list(student_skills)
    query_doc = f"{' '.join(norm_skills)} {' '.join(norm_skills)} {extra_text}".strip() or "python sql"
    role_docs = [f"{p['role']} {' '.join(p['required_skills'])} {p['summary']}" for p in CAREER_ROLE_PROFILES]

    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
    mat = vec.fit_transform([query_doc] + role_docs)
    sims = cosine_similarity(mat[0:1], mat[1:]).flatten()

    s_low = {s.lower() for s in norm_skills}
    ranked = []
    for prof, sim in zip(CAREER_ROLE_PROFILES, sims):
        req = prof["required_skills"]
        matched = [r for r in req if r.lower() in s_low]
        gaps = [r for r in req if r not in matched]
        coverage = (len(matched) / len(req) * 100.0) if req else 0.0
        score = round(min(100.0, float(sim) * 40.0 + coverage * 0.60), 1)
        ranked.append({
            "role": prof["role"],
            "match_score": score,
            "required_skills": req,
            "matching_skills": matched,
            "skill_gaps": gaps,
            "summary": prof["summary"],
            "development_suggestion": (
                f"Focus next on {', '.join(gaps[:3])} to strengthen readiness for {prof['role']}."
                if gaps
                else f"You cover every core skill listed for {prof['role']}."
            ),
            "explanation": (
                f"You cover {len(matched)}/{len(req)} core skills ({', '.join(matched[:4]) or 'foundational overlap'})."
            ),
        })
    ranked.sort(key=lambda r: r["match_score"], reverse=True)
    return ranked[:top_n]
