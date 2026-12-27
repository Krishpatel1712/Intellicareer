"""Transparent, deterministic AI Resume Scoring Service."""

from __future__ import annotations

from typing import Any

from .common import normalize_skill_list, tfidf_similarity

SCORING_WEIGHTS = {
    "technical_skills": 0.28,
    "experience": 0.16,
    "projects": 0.15,
    "education": 0.12,
    "soft_skills": 0.08,
    "certifications": 0.08,
    "achievements": 0.05,
    "completeness": 0.08,
}


def evaluate_resume(parsed_data: dict[str, Any], raw_text: str, target_job=None) -> dict[str, Any]:
    """Evaluate a parsed resume across 8 transparent dimensions (no random scores)."""
    pd_data = parsed_data or {}
    tech = normalize_skill_list(pd_data.get("technical_skills", []))
    soft = normalize_skill_list(pd_data.get("soft_skills", []))
    edu = pd_data.get("education", []) or []
    exp = pd_data.get("experience", []) or []
    projects = pd_data.get("projects", []) or []
    certs = pd_data.get("certifications", []) or []
    achievements = pd_data.get("achievements", []) or []
    word_count = int(pd_data.get("word_count") or len((raw_text or "").split()))

    technical_score = round(min(100.0, 20.0 + len(tech) * 8.0), 1) if tech else 10.0
    soft_score = round(min(100.0, 25.0 + len(soft) * 15.0), 1) if soft else 15.0
    edu_score = round(min(100.0, 40.0 + len(edu) * 28.0), 1) if edu else 20.0
    exp_score = round(min(100.0, 35.0 + len(exp) * 16.0), 1) if exp else 20.0
    proj_score = round(min(100.0, 35.0 + len(projects) * 20.0), 1) if projects else 15.0
    cert_score = round(min(100.0, 35.0 + len(certs) * 25.0), 1) if certs else 15.0
    achieve_score = round(min(100.0, 40.0 + len(achievements) * 25.0), 1) if achievements else 15.0

    completeness_checks = [
        bool(pd_data.get("name")),
        bool(pd_data.get("email")),
        bool(pd_data.get("phone")),
        bool(edu),
        bool(tech),
        bool(exp),
        bool(projects),
        word_count >= 120,
    ]
    completeness_score = round((sum(1 for c in completeness_checks if c) / len(completeness_checks)) * 100.0, 1)

    overall = round(
        technical_score * SCORING_WEIGHTS["technical_skills"]
        + exp_score * SCORING_WEIGHTS["experience"]
        + proj_score * SCORING_WEIGHTS["projects"]
        + edu_score * SCORING_WEIGHTS["education"]
        + soft_score * SCORING_WEIGHTS["soft_skills"]
        + cert_score * SCORING_WEIGHTS["certifications"]
        + achieve_score * SCORING_WEIGHTS["achievements"]
        + completeness_score * SCORING_WEIGHTS["completeness"],
        1,
    )

    strengths, weaknesses, missing_info, suggestions, recommended_skills = [], [], [], [], []
    if len(tech) >= 5:
        strengths.append(f"Strong technical breadth ({len(tech)} normalized skills detected).")
    else:
        weaknesses.append("Too few technical skills explicitly listed.")
        suggestions.append("Add a dedicated Technical Skills section matching your target role.")

    if projects:
        strengths.append(f"Includes {len(projects)} project highlight(s).")
    else:
        missing_info.append("Projects section")
        weaknesses.append("Missing clear action-oriented project descriptions.")
        suggestions.append("Begin project bullets with action verbs (Built, Designed, Deployed) and measurable results.")

    if certs:
        strengths.append(f"Lists {len(certs)} certification(s).")
    else:
        missing_info.append("Certifications")
        suggestions.append("Add relevant industry certifications (Python, Django, SQL, Cloud, or Security).")

    if achievements:
        strengths.append(f"Highlights {len(achievements)} achievement(s).")
    else:
        missing_info.append("Achievements / awards")

    if not soft:
        weaknesses.append("Soft skills are not explicitly demonstrated.")
        suggestions.append("Weave teamwork, leadership, or communication into project outcomes.")

    if not pd_data.get("email"):
        missing_info.append("Email address")
    if not pd_data.get("phone"):
        missing_info.append("Contact number")
    if not edu:
        missing_info.append("Education details")
    if word_count < 120:
        weaknesses.append(f"Resume text appears brief ({word_count} words).")
        suggestions.append("Target 250–650 concise, impact-focused words.")

    job_match_score = None
    method = "Explainable 8-Factor Rubric (Deterministic)"
    if target_job is not None:
        job_text = f"{target_job.title} {target_job.skills} {target_job.description} {target_job.requirements}"
        sim = tfidf_similarity(raw_text, job_text)
        req_skills = normalize_skill_list(target_job.skill_list)
        cand_low = {s.lower() for s in tech}
        matched = [s for s in req_skills if s.lower() in cand_low]
        missing = [s for s in req_skills if s.lower() not in cand_low]
        coverage = (len(matched) / len(req_skills)) if req_skills else 0.0
        job_match_score = round((sim * 45.0) + (coverage * 55.0), 1)
        recommended_skills = missing[:8]
        method = "TF-IDF Cosine Similarity + Skill Coverage + 8-Factor Rubric"
        if missing:
            suggestions.insert(0, f"For {target_job.title}, add demonstrated skills in: {', '.join(missing[:5])}.")
        if matched:
            strengths.append(f"Matches {len(matched)}/{len(req_skills)} required skills for {target_job.title}.")
    else:
        base_set = {s.lower() for s in tech}
        for s in ["Git", "SQL", "REST API", "Docker", "Cloud", "Testing"]:
            if s.lower() not in base_set:
                recommended_skills.append(s)

    return {
        "overall_score": overall,
        "technical_score": technical_score,
        "soft_skills_score": soft_score,
        "education_score": edu_score,
        "experience_score": exp_score,
        "projects_score": proj_score,
        "certifications_score": cert_score,
        "job_match_score": job_match_score,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "suggestions": suggestions,
        "recommended_skills": recommended_skills,
        "scoring_method": method,
        "criteria_breakdown": {
            "weights": SCORING_WEIGHTS,
            "achievements_score": achieve_score,
            "completeness_score": completeness_score,
            "missing_information": missing_info,
            "word_count": word_count,
            "detected_tech_count": len(tech),
        },
    }
