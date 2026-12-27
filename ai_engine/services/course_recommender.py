"""AI Course Recommendation Service backed strictly by the real courses dataset."""

from __future__ import annotations

import json
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .common import COURSES_JSON, normalize_skill_list


def recommend_courses(
    target_skills: list[str] | str,
    target_role: str = "",
    top_n: int = 6,
) -> list[dict[str, Any]]:
    """Recommend verified catalog courses covering missing/target skills (no invented URLs)."""
    if not COURSES_JSON.exists():
        return []
    catalog = json.loads(COURSES_JSON.read_text(encoding="utf-8"))
    norm_targets = normalize_skill_list(target_skills)
    query = f"{target_role} {' '.join(norm_targets)}".strip() or "Python Django SQL"
    docs = [f"{c['title']} {' '.join(c['skills'])} {c['level']}" for c in catalog]
    vec = TfidfVectorizer(stop_words="english")
    mat = vec.fit_transform([query] + docs)
    sims = cosine_similarity(mat[0:1], mat[1:]).flatten()

    t_low = {s.lower() for s in norm_targets}
    ranked = []
    for course, sim in zip(catalog, sims):
        covers = [s for s in course["skills"] if s.lower() in t_low]
        reason = (
            f"Directly covers {', '.join(covers[:4])}"
            + (f" for {target_role}." if target_role else ".")
            if covers
            else f"Relevant {course['level']} course matching your focus area ({round(float(sim) * 100, 1)}% similarity)."
        )
        ranked.append({
            **course,
            "relevance_score": round(float(sim) * 100.0, 1),
            "addresses_skills": covers,
            "reason": reason,
        })
    ranked.sort(key=lambda c: (len(c["addresses_skills"]), c["relevance_score"]), reverse=True)
    return ranked[:top_n]
