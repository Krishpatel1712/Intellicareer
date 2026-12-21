"""Resume-to-Job Matching and Student Job Recommendation Engine."""

from __future__ import annotations

from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .common import normalize_skill_list, semantic_similarity, tfidf_similarity


def match_candidate_to_job(
    candidate_text: str,
    candidate_skills: list[str] | str,
    job_title: str,
    job_skills: list[str] | str,
    job_description: str = "",
    job_qualification: str = "",
    candidate_education: str = "",
    candidate_experience_text: str = "",
) -> dict[str, Any]:
    """Deterministic resume-to-job compatibility score with explainable factors."""
    c_skills = normalize_skill_list(candidate_skills)
    j_skills = normalize_skill_list(job_skills)

    c_low = {s.lower() for s in c_skills}
    matching = [s for s in j_skills if s.lower() in c_low or any(s.lower() in cs for cs in c_low if len(cs) >= 3)]
    missing = [s for s in j_skills if s not in matching]
    skill_pct = round((len(matching) / len(j_skills)) * 100.0, 1) if j_skills else 50.0

    job_doc = f"{job_title} {' '.join(j_skills)} {job_description} {job_qualification}".strip()
    cand_doc = f"{candidate_text} {' '.join(c_skills)} {candidate_education} {candidate_experience_text}".strip()

    tfidf_score = tfidf_similarity(cand_doc, job_doc)
    tfidf_pct = round(tfidf_score * 100.0, 1)

    sem_score, sem_method = semantic_similarity(cand_doc, job_doc)
    if sem_score is not None:
        text_pct = round((tfidf_score * 0.45 + sem_score * 0.55) * 100.0, 1)
        method = f"Hybrid TF-IDF + {sem_method}"
    else:
        text_pct = tfidf_pct
        method = "TF-IDF Cosine Similarity + Normalized Skill Coverage"

    edu_low = (candidate_education or "").lower()
    if job_qualification:
        tokens = [t.lower() for t in job_qualification.replace(",", " ").split() if len(t) >= 2]
        hits = sum(1 for t in tokens if t in edu_low)
        edu_pct = round((hits / max(1, len(tokens))) * 100.0, 1) if edu_low.strip() else 25.0
    else:
        edu_pct = 75.0 if edu_low.strip() else 40.0

    exp_low = (candidate_experience_text or candidate_text or "").lower()
    has_exp = any(w in exp_low for w in ("intern", "engineer", "developer", "analyst", "worked", "experience"))
    exp_pct = 80.0 if has_exp else 45.0

    compatibility = round(
        skill_pct * 0.45 + text_pct * 0.28 + edu_pct * 0.12 + exp_pct * 0.15,
        1,
    )

    strengths, reasons = [], []
    if matching:
        strengths.append(f"Matched {len(matching)}/{len(j_skills)} listed skills: {', '.join(matching[:5])}.")
        reasons.append(f"Strong overlap on {', '.join(matching[:4])}.")
    if has_exp:
        strengths.append("Profile/resume demonstrates relevant practical or internship experience.")
    if edu_pct >= 60:
        strengths.append("Education aligns well with the job's listed qualification.")
    reasons.append(f"{text_pct}% textual/semantic similarity between your profile and the role description.")

    return {
        "compatibility_score": compatibility,
        "skill_match_pct": skill_pct,
        "tfidf_similarity_pct": tfidf_pct,
        "semantic_similarity_pct": round(sem_score * 100.0, 1) if sem_score is not None else None,
        "education_match_pct": edu_pct,
        "experience_match_pct": exp_pct,
        "matching_skills": matching,
        "missing_skills": missing,
        "strengths": strengths,
        "reasons": reasons,
        "scoring_method": method,
    }


def recommend_jobs(student_text: str, student_skills: list[str], opportunities) -> list[dict[str, Any]]:
    """Rank active opportunities for a student using normalized skills + TF-IDF similarity."""
    opps = list(opportunities)
    if not opps:
        return []
    norm_skills = normalize_skill_list(student_skills)
    query_doc = f"{student_text} {' '.join(norm_skills)} {' '.join(norm_skills)}".strip() or "student software"
    opp_docs = [f"{o.title} {o.skills} {o.skills} {o.description}" for o in opps]
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
    mat = vec.fit_transform([query_doc] + opp_docs)
    sims = cosine_similarity(mat[0:1], mat[1:]).flatten()

    s_low = {s.lower() for s in norm_skills}
    results = []
    for opp, sim in zip(opps, sims):
        req = normalize_skill_list(opp.skill_list)
        matched = [r for r in req if r.lower() in s_low or any(r.lower() in sl for sl in s_low if len(sl) >= 3)]
        missing = [r for r in req if r not in matched]
        coverage = (len(matched) / len(req) * 100.0) if req else 0.0
        score = round(min(100.0, float(sim) * 45.0 + coverage * 0.55), 1)
        reason = (
            f"Matches {', '.join(matched[:4])} ({len(matched)}/{len(req)} listed skills) with {round(float(sim) * 100, 1)}% TF-IDF similarity."
            if matched
            else f"Text similarity of {round(float(sim) * 100, 1)}% based on your profile summary."
        )
        results.append({
            "id": opp.id,
            "slug": opp.slug,
            "title": opp.title,
            "company": opp.company,
            "opportunity_type": opp.opportunity_type,
            "location": opp.location,
            "work_mode": opp.work_mode,
            "salary": opp.salary,
            "stipend": opp.stipend,
            "match_score": score,
            "tfidf_similarity_pct": round(float(sim) * 100.0, 1),
            "matching_skills": matched,
            "missing_skills": missing,
            "explanation": reason,
        })
    results.sort(key=lambda r: r["match_score"], reverse=True)
    return results
