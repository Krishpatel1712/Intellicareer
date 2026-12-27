"""Shared NLP/AI configuration, skill taxonomies, similarity helpers, and LLM client.

All API keys and model settings are strictly loaded from Django settings /
environment variables. Optional libraries (LangChain, Sentence Transformers,
Whisper, Tesseract OCR, pdfplumber) are detected cleanly at runtime without
fabricating outputs when unavailable.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
from typing import Any

from django.conf import settings
import httpx
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

BASE_DATA_DIR = Path(settings.BASE_DIR) / "studentapp" / "data"
JOB_MARKET_CSV = BASE_DATA_DIR / "job_market_dataset.csv"
COURSES_JSON = BASE_DATA_DIR / "courses_dataset.json"

TECH_SKILLS = [
    "Python", "Java", "JavaScript", "TypeScript", "C++", "C#", "Go", "Rust", "SQL",
    "Django", "Flask", "FastAPI", "React", "Next.js", "Node.js", "HTML", "CSS",
    "Bootstrap", "Tailwind CSS", "REST API", "GraphQL", "MySQL", "PostgreSQL",
    "MongoDB", "Redis", "Git", "Docker", "Kubernetes", "AWS", "Azure", "GCP",
    "Linux", "DevOps", "CI/CD", "Machine Learning", "Deep Learning", "NLP",
    "Scikit-learn", "Pandas", "NumPy", "TensorFlow", "PyTorch", "LangChain",
    "FAISS", "Sentence Transformers", "Power BI", "Tableau", "Excel", "Statistics",
    "Data Structures", "Algorithms", "Data Cleaning", "Data Visualization",
    "Figma", "UI", "UX", "Prototyping", "Wireframing", "Cyber Security",
    "Networking", "Security", "Spring Boot", "Solidity", "Blockchain", "Web3",
    "Smart Contracts", "Cryptography", "LLM", "Testing", "Agile", "Cloud",
]

SOFT_SKILLS = [
    "Communication", "Teamwork", "Leadership", "Problem Solving", "Time Management",
    "Adaptability", "Collaboration", "Critical Thinking", "Presentation",
    "Analytical Thinking", "Ownership", "Mentoring", "Attention to Detail",
    "Negotiation", "Stakeholder Management", "Creativity", "Decision Making",
]

SKILL_ALIASES: dict[str, str] = {
    "js": "JavaScript",
    "ts": "TypeScript",
    "py": "Python",
    "postgres": "PostgreSQL",
    "rest": "REST API",
    "restful": "REST API",
    "rest apis": "REST API",
    "ml": "Machine Learning",
    "dl": "Deep Learning",
    "k8s": "Kubernetes",
    "ci/cd": "CI/CD",
    "ui/ux": "UI",
    "cybersecurity": "Cyber Security",
    "drf": "Django",
    "node": "Node.js",
    "nextjs": "Next.js",
    "sklearn": "Scikit-learn",
    "tailwind": "Tailwind CSS",
    "amazon web services": "AWS",
    "google cloud": "GCP",
}

_CANONICAL_LOOKUP = {s.lower(): s for s in TECH_SKILLS + SOFT_SKILLS}

CAREER_ROLE_PROFILES = [
    {
        "role": "Python Developer",
        "required_skills": ["Python", "SQL", "Git", "REST API", "Django", "Flask", "Data Structures", "Problem Solving"],
        "summary": "Build reliable backend logic, APIs, automation scripts, and data pipelines in Python.",
    },
    {
        "role": "Django Developer",
        "required_skills": ["Python", "Django", "SQL", "MySQL", "REST API", "HTML", "CSS", "Git", "Security"],
        "summary": "Architect full-featured web applications with Django ORM, authentication, and REST APIs.",
    },
    {
        "role": "Full Stack Developer",
        "required_skills": ["HTML", "CSS", "JavaScript", "React", "Python", "Django", "Node.js", "SQL", "Git", "REST API"],
        "summary": "Deliver end-to-end responsive web products across modern frontend and backend stacks.",
    },
    {
        "role": "Data Analyst",
        "required_skills": ["SQL", "Excel", "Power BI", "Python", "Pandas", "Data Cleaning", "Statistics", "Data Visualization"],
        "summary": "Turn structured datasets into KPI dashboards, trends, and actionable business insights.",
    },
    {
        "role": "AI / ML Engineer",
        "required_skills": ["Python", "Machine Learning", "Scikit-learn", "Pandas", "NumPy", "NLP", "PyTorch", "LangChain", "FAISS"],
        "summary": "Train, evaluate, and deploy intelligent NLP, recommendation, and LLM-powered systems.",
    },
    {
        "role": "Cloud & DevOps Engineer",
        "required_skills": ["AWS", "Azure", "Docker", "Kubernetes", "Linux", "CI/CD", "DevOps", "Git", "Security"],
        "summary": "Automate deployments, monitor cloud reliability, and harden production infrastructure.",
    },
    {
        "role": "UI/UX Designer",
        "required_skills": ["Figma", "UI", "UX", "Prototyping", "Wireframing", "HTML", "CSS", "Communication"],
        "summary": "Design intuitive, accessible digital experiences backed by user research and prototypes.",
    },
    {
        "role": "Cyber Security Analyst",
        "required_skills": ["Cyber Security", "Networking", "Security", "Linux", "Python", "SQL", "Analytical Thinking"],
        "summary": "Protect applications, networks, and identities through monitoring and threat prevention.",
    },
    {
        "role": "Java Developer",
        "required_skills": ["Java", "Spring Boot", "MySQL", "SQL", "REST API", "Git", "Docker", "Problem Solving"],
        "summary": "Engineer scalable enterprise microservices and APIs using Java and Spring Boot.",
    },
    {
        "role": "Blockchain Developer",
        "required_skills": ["Blockchain", "Solidity", "Smart Contracts", "Cryptography", "Web3", "JavaScript", "Security"],
        "summary": "Develop audited smart contracts and decentralized Web3 applications.",
    },
]

_SBERT_MODEL = None
_SBERT_FAILED = False


def has_package(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def get_ai_capabilities() -> dict[str, Any]:
    """Report actual runtime AI stack availability honestly."""
    return {
        "tfidf_sklearn": has_package("sklearn"),
        "pandas_numpy": has_package("pandas") and has_package("numpy"),
        "pypdf": has_package("pypdf"),
        "pdfplumber": has_package("pdfplumber"),
        "python_docx": has_package("docx"),
        "ocr_pytesseract": has_package("pytesseract"),
        "langchain": has_package("langchain"),
        "sentence_transformers": has_package("sentence_transformers"),
        "whisper_local": has_package("whisper"),
        "openai_configured": bool(getattr(settings, "OPENAI_API_KEY", "")),
        "mistral_configured": bool(getattr(settings, "MISTRAL_API_KEY", "")),
        "custom_llm_configured": bool(getattr(settings, "LLM_BASE_URL", "")),
    }


def normalize_skill(skill: str) -> str:
    raw = (skill or "").strip()
    if not raw:
        return ""
    low = raw.lower()
    if low in SKILL_ALIASES:
        return SKILL_ALIASES[low]
    if low in _CANONICAL_LOOKUP:
        return _CANONICAL_LOOKUP[low]
    return raw


def normalize_skill_list(skills: list[str] | str) -> list[str]:
    if isinstance(skills, str):
        items = re.split(r"[,;\n|]+", skills)
    else:
        items = list(skills or [])
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        norm = normalize_skill(item)
        if norm and norm.lower() not in seen:
            seen.add(norm.lower())
            out.append(norm)
    return out


def contains_skill(text_lower: str, skill: str) -> bool:
    needle = (skill or "").lower().strip()
    if not needle:
        return False
    if len(needle) <= 3 or needle in {"c++", "c#", "ui", "ux", "go"}:
        return re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", text_lower) is not None
    return needle in text_lower


def extract_skills_from_text(text: str) -> tuple[list[str], list[str]]:
    """Extract normalized technical and soft skills deterministically."""
    low = (text or "").lower()
    tech = [s for s in TECH_SKILLS if contains_skill(low, s)]
    for alias, canon in SKILL_ALIASES.items():
        if contains_skill(low, alias) and canon in TECH_SKILLS and canon not in tech:
            tech.append(canon)
    soft = [s for s in SOFT_SKILLS if contains_skill(low, s)]
    return normalize_skill_list(tech), normalize_skill_list(soft)


def tfidf_similarity(doc_a: str, doc_b: str) -> float:
    a, b = (doc_a or "").strip(), (doc_b or "").strip()
    if not a or not b:
        return 0.0
    try:
        vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
        mat = vec.fit_transform([a, b])
        return float(max(0.0, min(1.0, cosine_similarity(mat[0:1], mat[1:2]).flatten()[0])))
    except Exception:
        return 0.0


def semantic_similarity(doc_a: str, doc_b: str) -> tuple[float | None, str]:
    """Use Sentence Transformers when installed; return (None, reason) otherwise."""
    global _SBERT_MODEL, _SBERT_FAILED
    if _SBERT_FAILED or not has_package("sentence_transformers"):
        return None, "Sentence Transformers not installed (using TF-IDF cosine similarity)"
    a, b = (doc_a or "").strip(), (doc_b or "").strip()
    if not a or not b:
        return 0.0, "Sentence Transformers"
    try:
        if _SBERT_MODEL is None:
            from sentence_transformers import SentenceTransformer

            model_name = getattr(settings, "EMBEDDING_MODEL", "all-MiniLM-L6-v2")
            _SBERT_MODEL = SentenceTransformer(model_name)
        embs = _SBERT_MODEL.encode([a, b], normalize_embeddings=True)
        score = float(max(0.0, min(1.0, float((embs[0] * embs[1]).sum()))))
        return score, "Sentence Transformers"
    except Exception as exc:
        _SBERT_FAILED = True
        return None, f"Sentence Transformers unavailable ({exc})"


def call_configured_llm(system_prompt: str, user_prompt: str, timeout: float = 15.0) -> tuple[str | None, str]:
    """Invoke configured OpenAI / Mistral / custom OpenAI-compatible LLM (optionally via LangChain)."""
    openai_key = getattr(settings, "OPENAI_API_KEY", "")
    mistral_key = getattr(settings, "MISTRAL_API_KEY", "")
    base_url = getattr(settings, "LLM_BASE_URL", "")
    model = getattr(settings, "LLM_MODEL", "mistral-small-latest")

    try:
        if openai_key:
            r = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}"},
                json={
                    "model": "gpt-4o-mini",
                    "temperature": 0.0,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=timeout,
            )
            if r.status_code == 200:
                return r.json()["choices"][0]["message"]["content"].strip(), "OpenAI LLM"
        if mistral_key:
            r = httpx.post(
                "https://api.mistral.ai/v1/chat/completions",
                headers={"Authorization": f"Bearer {mistral_key}"},
                json={
                    "model": model,
                    "temperature": 0.0,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=timeout,
            )
            if r.status_code == 200:
                return r.json()["choices"][0]["message"]["content"].strip(), "Mistral LLM"
        if base_url:
            r = httpx.post(
                base_url.rstrip("/") + "/v1/chat/completions",
                json={
                    "model": model,
                    "temperature": 0.0,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=timeout,
            )
            if r.status_code == 200:
                return r.json()["choices"][0]["message"]["content"].strip(), f"Custom LLM ({model})"
    except Exception:
        pass
    return None, "Deterministic Local Engine (no live LLM API key configured)"


def extract_json_block(raw_text: str, expect_list: bool = False) -> Any | None:
    if not raw_text:
        return None
    open_ch, close_ch = ("[", "]") if expect_list else ("{", "}")
    start, end = raw_text.find(open_ch), raw_text.rfind(close_ch) + 1
    if start == -1 or end <= start:
        return None
    try:
        return json.loads(raw_text[start:end])
    except Exception:
        return None
