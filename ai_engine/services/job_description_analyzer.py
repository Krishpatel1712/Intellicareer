"""AI-powered Job Description Analyzer service."""

from __future__ import annotations

import re
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer

from .common import (
    call_configured_llm,
    extract_json_block,
    extract_skills_from_text,
    normalize_skill_list,
)


def _extract_top_keywords(text: str, top_k: int = 12) -> list[str]:
    clean = (text or "").strip()
    if not clean:
        return []
    try:
        vec = TfidfVectorizer(stop_words="english", max_features=top_k, ngram_range=(1, 2))
        mat = vec.fit_transform([clean])
        scores = mat.toarray()[0]
        terms = vec.get_feature_names_out()
        ranked = sorted(zip(terms, scores), key=lambda x: x[1], reverse=True)
        return [t for t, _ in ranked[:top_k]]
    except Exception:
        return []


def analyze_job_description(
    title: str,
    description: str,
    responsibilities: str = "",
    required_skills: str = "",
    qualification: str = "",
    experience: str = "",
) -> dict[str, Any]:
    """Extract a structured job requirement profile from raw JD fields."""
    combined = "\n".join(
        p for p in [title, description, responsibilities, required_skills, qualification, experience] if p
    ).strip()

    # Optional live LLM enrichment
    llm_out, provider = call_configured_llm(
        "Extract strictly a JSON object with keys: technical_skills, soft_skills, education_requirements, "
        "experience_requirements, preferred_qualifications, responsibilities, keywords (all lists of short strings).",
        f"Job Title: {title}\nSkills: {required_skills}\nQualification: {qualification}\n"
        f"Experience: {experience}\nDescription: {description}\nResponsibilities: {responsibilities}",
    )
    if llm_out:
        parsed = extract_json_block(llm_out, expect_list=False)
        if isinstance(parsed, dict) and parsed.get("technical_skills"):
            return {
                "technical_skills": normalize_skill_list(parsed.get("technical_skills", [])),
                "soft_skills": normalize_skill_list(parsed.get("soft_skills", [])),
                "education_requirements": list(parsed.get("education_requirements", []))[:6],
                "experience_requirements": str(parsed.get("experience_requirements", experience or "Not specified")),
                "preferred_qualifications": list(parsed.get("preferred_qualifications", []))[:6],
                "responsibilities": list(parsed.get("responsibilities", []))[:8],
                "keywords": list(parsed.get("keywords", []))[:12],
                "extraction_method": provider,
            }

    # Deterministic NLP extraction
    tech, soft = extract_skills_from_text(combined)
    explicit_tech = normalize_skill_list(required_skills)
    tech = normalize_skill_list(explicit_tech + tech)

    edu_reqs: list[str] = []
    if qualification:
        edu_reqs.append(qualification.strip())
    for line in combined.splitlines():
        low = line.lower()
        if any(k in low for k in ("b.tech", "b.e", "b.sc", "m.tech", "m.sc", "bca", "mca", "bachelor", "master", "degree")):
            cleaned = line.lstrip("-•* ").strip()
            if cleaned and cleaned not in edu_reqs:
                edu_reqs.append(cleaned)

    exp_m = re.search(r"(\d+\s*(?:[-–to]+\s*\d+)?\s*\+?\s*(?:years?|yrs?))", combined, flags=re.IGNORECASE)
    exp_req = experience.strip() or (exp_m.group(1) if exp_m else "Entry-level / Not specified")

    preferred: list[str] = []
    for line in combined.splitlines():
        if any(k in line.lower() for k in ("preferred", "bonus", "plus", "nice to have", "good to have")):
            preferred.append(line.lstrip("-•* ").strip())

    resp_lines = [ln.lstrip("-•* ").strip() for ln in (responsibilities or "").splitlines() if ln.strip()]
    if not resp_lines:
        resp_lines = [
            ln.lstrip("-•* ").strip()
            for ln in (description or "").splitlines()
            if any(ln.lower().lstrip("-•* ").startswith(v) for v in ("build", "develop", "design", "manage", "collaborate", "maintain", "write", "lead", "analyze", "implement"))
        ][:8]

    return {
        "technical_skills": tech,
        "soft_skills": soft,
        "education_requirements": edu_reqs[:6],
        "experience_requirements": exp_req,
        "preferred_qualifications": preferred[:6],
        "responsibilities": resp_lines[:8],
        "keywords": _extract_top_keywords(combined, top_k=12),
        "extraction_method": "Deterministic NLP + TF-IDF Keyword Extractor",
    }
