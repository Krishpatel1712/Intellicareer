"""AI Candidate Screening & Transparent Ranking Engine for Recruiters.

Uses ONLY job-relevant attributes (skills, education, experience, projects,
certifications, resume text). Never uses protected/sensitive personal attributes
and never automatically rejects candidates.
"""

from __future__ import annotations

from typing import Any

from accountapp.models import Application, Opportunity, Resume, UserProfile
from studentapp.models import StudentDetails, UploadedResume

from .common import normalize_skill_list
from .job_matching import match_candidate_to_job


def screen_application(application: Application) -> dict[str, Any]:
    """Compute explainable AI matching scores for one Application against its Opportunity."""
    opp: Opportunity = application.opportunity
    candidate = application.applicant

    profile = UserProfile.objects.filter(user=candidate).first() if candidate else None
    details = StudentDetails.objects.filter(user=candidate).first() if candidate else None
    uploaded = UploadedResume.objects.filter(user=candidate, is_current=True).first() if candidate else None
    builder_resume = Resume.objects.filter(user=candidate).first() if candidate else None

    cand_skills: list[str] = []
    if profile and profile.skills:
        cand_skills.extend(profile.skill_list)
    if uploaded and isinstance(uploaded.parsed_data, dict):
        cand_skills.extend(uploaded.parsed_data.get("technical_skills", []))
    if builder_resume and builder_resume.skills:
        cand_skills.extend(builder_resume.skills.split(","))
    cand_skills = normalize_skill_list(cand_skills)

    cand_text_parts = [
        application.note or "",
        profile.skills if profile else "",
        profile.degree if profile else "",
        profile.college if profile else "",
        details.projects if details else "",
        details.soft_skills if details else "",
        uploaded.extracted_text if uploaded else "",
        (f"{builder_resume.summary} {builder_resume.education} {builder_resume.projects}" if builder_resume else ""),
    ]
    cand_text = " ".join(p for p in cand_text_parts if p).strip()
    edu_text = f"{profile.degree if profile else ''} {details.branch if details else ''} {builder_resume.education if builder_resume else ''}".strip()

    match_res = match_candidate_to_job(
        candidate_text=cand_text,
        candidate_skills=cand_skills,
        job_title=opp.title,
        job_skills=opp.skill_list,
        job_description=f"{opp.description} {opp.requirements}",
        job_qualification=opp.qualification,
        candidate_education=edu_text,
        candidate_experience_text=cand_text,
    )

    proj_hits = len(uploaded.parsed_data.get("projects", [])) if (uploaded and isinstance(uploaded.parsed_data, dict)) else 0
    cert_hits = len(uploaded.parsed_data.get("certifications", [])) if (uploaded and isinstance(uploaded.parsed_data, dict)) else 0
    if details and details.projects:
        proj_hits += 1
    if builder_resume and builder_resume.projects:
        proj_hits += 1
    proj_cert_score = round(min(100.0, 30.0 + proj_hits * 22.0 + cert_hits * 20.0), 1)

    skill_match_pct = match_res["skill_match_pct"]
    tfidf_pct = match_res["tfidf_similarity_pct"]
    edu_score = match_res["education_match_pct"]
    exp_score = match_res["experience_match_pct"]

    overall = round(
        skill_match_pct * 0.40
        + tfidf_pct * 0.25
        + edu_score * 0.12
        + exp_score * 0.13
        + proj_cert_score * 0.10,
        1,
    )

    strengths = list(match_res["strengths"])
    improvements = []
    if proj_hits > 0:
        strengths.append(f"Includes project evidence ({proj_hits} signal(s)).")
    if match_res["missing_skills"]:
        improvements.append(f"Missing listed skills: {', '.join(match_res['missing_skills'][:5])}.")
    if not uploaded and not builder_resume:
        improvements.append("No saved or uploaded resume attached yet — evaluate profile directly.")

    explanation = (
        f"Score {overall}/100 computed transparently from 40% skill match ({skill_match_pct}%), "
        f"25% TF-IDF similarity ({tfidf_pct}%), 12% education ({edu_score}%), "
        f"13% experience ({exp_score}%), and 10% projects/certifications ({proj_cert_score}%). "
        "No sensitive personal attributes are used. Final hiring decisions remain with the recruiter."
    )

    return {
        "overall_score": overall,
        "skill_match_pct": skill_match_pct,
        "tfidf_similarity_pct": tfidf_pct,
        "education_match_score": edu_score,
        "experience_match_score": exp_score,
        "projects_certs_score": proj_cert_score,
        "matching_skills": match_res["matching_skills"],
        "missing_skills": match_res["missing_skills"],
        "strengths": strengths,
        "improvement_areas": improvements,
        "explanation": explanation,
        "scoring_method": f"{match_res['scoring_method']} + 5-Factor Recruiter Rubric",
    }


def rank_applications(applications) -> list[dict[str, Any]]:
    """Score and rank a collection of Application objects highest-compatibility first."""
    ranked = []
    for app_obj in applications:
        res = screen_application(app_obj)
        ranked.append({"application_id": app_obj.id, "candidate_name": app_obj.full_name, **res})
    ranked.sort(key=lambda x: x["overall_score"], reverse=True)
    return ranked
