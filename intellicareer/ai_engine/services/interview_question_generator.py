"""AI Mock Interview Question Generator (role, category, difficulty, non-repetitive)."""

from __future__ import annotations

from typing import Any

from .common import call_configured_llm, extract_json_block

QUESTION_BANK = {
    "python": [
        ("Technical", "Core Python", "Explain the difference between lists, tuples, sets, and dictionaries and when you would choose each.", ["mutable", "immutable", "unique", "key", "hash"]),
        ("Technical", "Functions & Memory", "How do Python generators using `yield` differ from normal functions returning a list?", ["lazy", "iterator", "memory", "yield", "next"]),
        ("Technical", "OOP", "How does inheritance work in Python and what is the purpose of `super()`?", ["parent", "subclass", "method", "override", "mro"]),
        ("Problem-Solving", "Error Handling", "Explain try / except / else / finally blocks and how you design clean error handling in APIs.", ["exception", "finally", "catch", "specific", "cleanup"]),
        ("Technical", "Concurrency", "What is Python's GIL and how do you handle I/O-bound vs CPU-bound workloads?", ["thread", "multiprocessing", "async", "lock", "cpu"]),
    ],
    "django": [
        ("Technical", "Architecture", "Walk through the request-response lifecycle in Django's MTV architecture.", ["url", "view", "model", "template", "middleware"]),
        ("Technical", "ORM", "How do `select_related` and `prefetch_related` prevent the N+1 query problem?", ["join", "foreignkey", "manytomany", "query", "performance"]),
        ("Technical", "Security", "How does Django protect against CSRF, XSS, and SQL Injection out of the box?", ["csrf", "escape", "orm", "parameterized", "middleware"]),
        ("Technical", "REST API", "How do DRF serializers, permissions, and JWT authentication fit together?", ["serializer", "validation", "permission", "jwt", "token"]),
        ("Problem-Solving", "Migrations", "Explain how `makemigrations` and `migrate` keep code and MySQL schema safely in sync.", ["schema", "history", "sql", "version", "apply"]),
    ],
    "data": [
        ("Technical", "SQL", "Explain INNER JOIN, LEFT JOIN, and the difference between WHERE and HAVING.", ["join", "null", "group", "aggregate", "filter"]),
        ("Problem-Solving", "Cleaning", "What steps do you take to handle missing values, duplicates, and outliers in a dataset?", ["null", "impute", "duplicate", "outlier", "validate"]),
        ("Technical", "Visualization", "How do you choose between a bar chart, histogram, line chart, and scatter plot?", ["trend", "distribution", "category", "correlation", "time"]),
        ("Technical", "Statistics", "When is median more informative than mean, and how do you detect skew?", ["outlier", "mean", "median", "distribution", "skew"]),
        ("Behavioral", "BI / Impact", "Describe how you translate raw KPI metrics into clear recommendations for stakeholders.", ["insight", "metric", "business", "action", "story"]),
    ],
    "hr": [
        ("HR", "Motivation", "Why are you interested in this role and what strengths will you bring to the team?", ["role", "strength", "value", "team", "growth"]),
        ("Behavioral", "Conflict", "Tell me about a time you disagreed with a teammate and how you resolved it constructively.", ["listen", "communicate", "compromise", "outcome", "teamwork"]),
        ("Situational", "Deadlines", "How do you prioritize tasks when two urgent deliverables have overlapping deadlines?", ["priority", "impact", "deadline", "communicate", "plan"]),
        ("Behavioral", "Learning", "Share an example of a difficult technical or project concept you learned quickly.", ["challenge", "approach", "practice", "result", "learned"]),
        ("HR", "Career Goals", "Where do you want to grow professionally over the next two years?", ["skill", "goal", "learn", "impact", "career"]),
    ],
    "general": [
        ("Technical", "Fundamentals", "Describe a recent project you built, the architecture choices you made, and one challenge you solved.", ["architecture", "problem", "solution", "result", "stack"]),
        ("Technical", "Databases", "How do indexing and normalization affect read and write performance in relational databases?", ["index", "normalize", "query", "speed", "join"]),
        ("Technical", "APIs", "Explain RESTful design principles, HTTP methods, and common status codes.", ["get", "post", "put", "delete", "status"]),
        ("Problem-Solving", "Testing & Quality", "How do you test and debug an issue before deploying changes to production?", ["test", "log", "unit", "edge", "reproduce"]),
        ("Behavioral", "Collaboration", "How do you use Git branching, pull requests, and code reviews on a team?", ["branch", "pull request", "review", "merge", "conflict"]),
    ],
}


def generate_mock_questions(
    job_role: str,
    job_description: str = "",
    count: int = 5,
    difficulty: str = "Intermediate",
    category: str = "Mixed",
    skills: list[str] | None = None,
    exclude_questions: list[str] | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Generate unique, non-repetitive interview questions via LLM or curated bank."""
    count = max(1, min(10, int(count or 5)))
    seen = {q.strip().lower() for q in (exclude_questions or []) if q}
    skill_str = ", ".join(skills or [])

    llm_out, provider = call_configured_llm(
        "Return strictly a JSON list of unique interview question objects with keys: "
        "category, topic, difficulty, question_text, expected_keywords (list of 4-5 lowercase strings).",
        f"Role: {job_role}\nCategory: {category}\nDifficulty: {difficulty}\nSkills: {skill_str}\n"
        f"Description: {job_description}\nCount: {count}\nAvoid repeating: {list(seen)[:10]}",
    )
    if llm_out:
        parsed = extract_json_block(llm_out, expect_list=True)
        if isinstance(parsed, list) and parsed:
            clean_items = []
            for item in parsed:
                qt = str(item.get("question_text", "")).strip()
                if qt and qt.lower() not in seen:
                    seen.add(qt.lower())
                    clean_items.append({
                        "category": item.get("category", category),
                        "topic": item.get("topic", "Technical"),
                        "difficulty": item.get("difficulty", difficulty),
                        "question_text": qt,
                        "expected_keywords": [str(k).lower() for k in item.get("expected_keywords", [])][:6],
                    })
            if clean_items:
                return clean_items[:count], provider

    low = f"{job_role} {job_description} {skill_str}".lower()
    if category.lower() in {"hr", "behavioral"}:
        pool = QUESTION_BANK["hr"] + QUESTION_BANK["general"]
    elif "django" in low:
        pool = QUESTION_BANK["django"] + QUESTION_BANK["python"] + QUESTION_BANK["hr"]
    elif "python" in low:
        pool = QUESTION_BANK["python"] + QUESTION_BANK["general"] + QUESTION_BANK["hr"]
    elif any(k in low for k in ("data", "sql", "analyst", "power bi")):
        pool = QUESTION_BANK["data"] + QUESTION_BANK["general"] + QUESTION_BANK["hr"]
    else:
        pool = QUESTION_BANK["general"] + QUESTION_BANK["hr"]

    out = []
    for cat, topic, qt, kw in pool:
        if qt.lower() in seen:
            continue
        if category.lower() != "mixed" and cat.lower() != category.lower() and len(out) < count:
            # Prefer matching category first, fall back cleanly if bank needs more items
            continue
        seen.add(qt.lower())
        out.append({
            "category": cat,
            "topic": topic,
            "difficulty": difficulty,
            "question_text": qt,
            "expected_keywords": kw,
        })
        if len(out) >= count:
            break

    if len(out) < count:
        for cat, topic, qt, kw in pool:
            if qt.lower() in seen:
                continue
            seen.add(qt.lower())
            out.append({
                "category": cat,
                "topic": topic,
                "difficulty": difficulty,
                "question_text": qt,
                "expected_keywords": kw,
            })
            if len(out) >= count:
                break

    return out[:count], "Curated Question Bank (configure OPENAI_API_KEY / MISTRAL_API_KEY / LLM_BASE_URL for live LLM generation)"
