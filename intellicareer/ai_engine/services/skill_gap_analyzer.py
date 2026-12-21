"""AI Skill Gap Analysis Service with prioritized gaps, learning roadmap, and courses."""

from __future__ import annotations

from typing import Any

from .common import SOFT_SKILLS, normalize_skill_list
from .course_recommender import recommend_courses

_SOFT_SET = {s.lower() for s in SOFT_SKILLS}


def analyze_skill_gap(
    candidate_skills: list[str] | str,
    required_skills: list[str] | str,
    target_role: str = "",
) -> dict[str, Any]:
    """Compare candidate skills against job or career requirements and build a roadmap."""
    c_skills = normalize_skill_list(candidate_skills)
    r_skills = normalize_skill_list(required_skills)

    c_low = {s.lower() for s in c_skills}
    matching = [s for s in r_skills if s.lower() in c_low]
    missing = [s for s in r_skills if s.lower() not in c_low]

    missing_tech = [s for s in missing if s.lower() not in _SOFT_SET]
    missing_soft = [s for s in missing if s.lower() in _SOFT_SET]

    prioritized_gaps = []
    for idx, skill in enumerate(missing_tech):
        importance = "High" if idx < 3 else ("Medium" if idx < 6 else "Nice to Have")
        prioritized_gaps.append({"skill": skill, "category": "Technical", "importance": importance})
    for skill in missing_soft:
        prioritized_gaps.append({"skill": skill, "category": "Soft Skill", "importance": "Medium"})

    coverage_pct = round((len(matching) / len(r_skills)) * 100.0, 1) if r_skills else 100.0

    # Structured 3-phase learning roadmap based on prioritized missing skills
    roadmap = []
    high_items = [g["skill"] for g in prioritized_gaps if g["importance"] == "High"]
    med_items = [g["skill"] for g in prioritized_gaps if g["importance"] == "Medium"]
    low_items = [g["skill"] for g in prioritized_gaps if g["importance"] == "Nice to Have"]

    if high_items:
        roadmap.append({
            "phase": "Phase 1 — Core Foundations (Weeks 1–3)",
            "focus_skills": high_items,
            "action": f"Complete guided exercises and build one mini-project demonstrating {', '.join(high_items)}.",
        })
    if med_items:
        roadmap.append({
            "phase": "Phase 2 — Applied Proficiency (Weeks 4–6)",
            "focus_skills": med_items,
            "action": f"Integrate {', '.join(med_items)} into a portfolio repository with clean documentation.",
        })
    if low_items:
        roadmap.append({
            "phase": "Phase 3 — Differentiation (Weeks 7–8)",
            "focus_skills": low_items,
            "action": f"Explore {', '.join(low_items)} to stand out for {target_role or 'target roles'}.",
        })
    if not roadmap:
        roadmap.append({
            "phase": "Ready to Apply",
            "focus_skills": matching[:5],
            "action": "You cover all listed core skills. Practice mock interviews and refine measurable project impact.",
        })

    courses = recommend_courses(missing or r_skills, target_role=target_role, top_n=5)

    return {
        "target_role": target_role or "Target Role",
        "coverage_pct": coverage_pct,
        "matching_skills": matching,
        "missing_technical_skills": missing_tech,
        "missing_soft_skills": missing_soft,
        "prioritized_gaps": prioritized_gaps,
        "learning_roadmap": roadmap,
        "recommended_courses": courses,
        "method": "Normalized Skill Gap Diff + TF-IDF Course Matching",
    }
