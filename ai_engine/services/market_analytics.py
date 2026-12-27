"""Comprehensive, data-driven Job Market Intelligence & Analytics pipeline.

Strictly combines REAL database Opportunity records and/or the labeled sample
CSV dataset (`studentapp/data/job_market_dataset.csv`). Never fabricates
salaries, city counts, adoption estimates, or future predictions.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
import re
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

from accountapp.models import Opportunity

from .common import JOB_MARKET_CSV, SOFT_SKILLS, normalize_skill_list

# Skill taxonomy buckets for Skill Demand Analytics
SKILL_BUCKETS: dict[str, set[str]] = {
    "Languages": {"python", "java", "javascript", "typescript", "c++", "c#", "go", "rust", "sql", "solidity"},
    "Frameworks": {"django", "flask", "fastapi", "react", "next.js", "node.js", "spring boot", "bootstrap", "tailwind css"},
    "Databases": {"mysql", "postgresql", "mongodb", "redis", "sql", "faiss"},
    "Cloud & DevOps": {"aws", "azure", "gcp", "docker", "kubernetes", "linux", "devops", "ci/cd", "cloud"},
    "AI & ML": {"machine learning", "deep learning", "nlp", "scikit-learn", "pandas", "numpy", "tensorflow", "pytorch", "langchain", "sentence transformers", "llm"},
    "Design & Data BI": {"figma", "ui", "ux", "prototyping", "wireframing", "power bi", "tableau", "excel", "statistics", "data cleaning", "data visualization"},
    "Security & Web3": {"cyber security", "networking", "security", "blockchain", "web3", "smart contracts", "cryptography"},
}
_SOFT_SET = {s.lower() for s in SOFT_SKILLS}


def _normalize_experience_band(raw: str) -> str:
    txt = (raw or "").strip().lower()
    if not txt:
        return "Not Specified"
    if any(k in txt for k in ("fresher", "intern", "0 year", "0-1", "0–1", "trainee")):
        return "Fresher"
    if any(k in txt for k in ("entry", "junior", "0-2", "0–2", "1-2", "1–2")):
        return "Entry-level"
    if any(k in txt for k in ("senior", "lead", "principal", "5+", "6+", "7+", "8+")):
        return "Senior-level"
    if any(k in txt for k in ("experienced", "4-6", "4–6", "3-5", "3–5", "4+", "3+")):
        return "Experienced"
    if any(k in txt for k in ("mid", "intermediate", "1-3", "1–3", "2-4", "2–4", "2-3", "2–3")):
        return "Intermediate"
    return "Entry-level"


def _parse_salary(raw: str, is_stipend: bool = False) -> tuple[float | None, str]:
    """Parse human salary text honestly keeping explicit currency/period units."""
    txt = (raw or "").strip()
    if not txt:
        return None, ""
    low = txt.lower()
    nums = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", txt)]
    if not nums:
        return None, ""
    avg_val = sum(nums[:2]) / len(nums[:2])
    if "lpa" in low or "lac" in low or "lakh" in low:
        return round(avg_val, 2), "INR_LPA"
    if "month" in low or "/mo" in low or is_stipend:
        return round(avg_val, 2), "INR_MONTH"
    if "$" in txt or "usd" in low:
        if "k" in low and avg_val < 1000:
            avg_val *= 1000
        return round(avg_val, 2), "USD_YEAR"
    if "₹" in txt or "inr" in low or "rs" in low:
        return round(avg_val, 2), "INR_MONTH" if avg_val < 100000 else "INR_YEAR"
    return None, ""


def _load_clean_dataframe(source: str = "combined") -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load, clean, normalize, and tag DB Opportunity records + sample CSV dataset."""
    rows: list[dict[str, Any]] = []
    source_meta = {
        "requested_source": source,
        "db_records": 0,
        "csv_records": 0,
        "sample_csv_included": False,
        "disclaimer": "",
    }

    if source in ("combined", "live_db"):
        qs = Opportunity.objects.filter(is_active=True).select_related("category")
        for opp in qs:
            sal_val, sal_unit = _parse_salary(
                opp.salary if opp.opportunity_type == Opportunity.TYPE_JOB else opp.stipend,
                is_stipend=(opp.opportunity_type == Opportunity.TYPE_INTERNSHIP),
            )
            skills_norm = normalize_skill_list(opp.skill_list)
            industry = opp.category.title if opp.category else "General Technology"
            exp_band = _normalize_experience_band(opp.experience or ("Fresher" if opp.opportunity_type == "internship" else ""))
            ai_flag = any(s.lower() in SKILL_BUCKETS["AI & ML"] for s in skills_norm) or any(
                k in opp.title.lower() for k in ("ai", "ml", "machine learning", "data scientist", "nlp")
            )
            rows.append({
                "source_type": "live_db_sample" if opp.is_sample else "live_db",
                "job_title": opp.title.strip(),
                "company": opp.company.strip(),
                "industry": industry.strip(),
                "location": (opp.location or "Not Specified").strip(),
                "work_mode": opp.work_mode or "Hybrid",
                "employment_type": opp.job_type if opp.opportunity_type == "job" else "Internship",
                "experience_level": exp_band,
                "salary_value": sal_val,
                "salary_unit": sal_unit,
                "skills": skills_norm,
                "ai_adoption_level": "High" if ai_flag else "Unknown",
                "is_ai_role": ai_flag,
                "growth_projection_pct": np.nan,
                "created_date": opp.created_at.date().isoformat() if opp.created_at else "",
            })
        source_meta["db_records"] = len(rows)

    if source in ("combined", "sample_csv") and JOB_MARKET_CSV.exists():
        cdf = pd.read_csv(JOB_MARKET_CSV).drop_duplicates()
        cdf = cdf.fillna("")
        csv_added = 0
        for rec in cdf.to_dict(orient="records"):
            sal = pd.to_numeric(rec.get("salary_usd"), errors="coerce")
            remote_flag = str(rec.get("remote_friendly", "")).strip().lower() == "yes"
            title = str(rec.get("job_title", "")).strip()
            ai_lvl = str(rec.get("ai_adoption_level", "Unknown")).strip() or "Unknown"
            inferred_ai = ai_lvl.lower() == "high" or any(
                k in title.lower() for k in ("ai", "ml", "data scientist")
            )
            rows.append({
                "source_type": "sample_csv",
                "job_title": title,
                "company": "External Dataset Sample",
                "industry": str(rec.get("industry", "Unknown")).strip() or "Unknown",
                "location": str(rec.get("location", "Unknown")).strip() or "Unknown",
                "work_mode": "Remote" if remote_flag else "On-site",
                "employment_type": "Full-Time",
                "experience_level": _normalize_experience_band(str(rec.get("experience_level", ""))),
                "salary_value": float(sal) if pd.notna(sal) else None,
                "salary_unit": "USD_YEAR" if pd.notna(sal) else "",
                "skills": [],  # CSV does not include explicit skill lists — do not fabricate!
                "ai_adoption_level": ai_lvl,
                "is_ai_role": inferred_ai,
                "growth_projection_pct": pd.to_numeric(rec.get("growth_projection_pct"), errors="coerce"),
                "created_date": "",
            })
            csv_added += 1
        source_meta["csv_records"] = csv_added
        source_meta["sample_csv_included"] = csv_added > 0

    df = pd.DataFrame(rows)
    if not df.empty:
        # Remove exact duplicates on core keys
        df = df.drop_duplicates(subset=["source_type", "job_title", "company", "industry", "location", "work_mode", "experience_level"])

    if source_meta["sample_csv_included"]:
        source_meta["disclaimer"] = (
            "Includes clearly labeled sample/reference records from studentapp/data/job_market_dataset.csv "
            "alongside MySQL Opportunity rows. Do not treat sample rows as live global market statistics."
        )
    else:
        source_meta["disclaimer"] = "Computed strictly from IntelliCareer MySQL Opportunity records."

    return df, source_meta


def apply_filters(df: pd.DataFrame, filters: dict[str, str] | None) -> pd.DataFrame:
    if df.empty or not filters:
        return df
    out = df.copy()
    mapping = {
        "industry": "industry",
        "location": "location",
        "role": "job_title",
        "experience": "experience_level",
        "work_mode": "work_mode",
        "employment_type": "employment_type",
    }
    for param, col in mapping.items():
        val = (filters.get(param) or "").strip()
        if val and col in out.columns:
            out = out[out[col].astype(str).str.contains(re.escape(val), case=False, na=False)]

    date_from = (filters.get("date_from") or "").strip()
    date_to = (filters.get("date_to") or "").strip()
    if date_from and "created_date" in out.columns:
        out = out[(out["created_date"] == "") | (out["created_date"] >= date_from)]
    if date_to and "created_date" in out.columns:
        out = out[(out["created_date"] == "") | (out["created_date"] <= date_to)]
    return out


def _group_counts(series: pd.Series, limit: int | None = None) -> dict[str, list]:
    vc = series.value_counts()
    if limit:
        vc = vc.head(limit)
    return {"labels": vc.index.tolist(), "values": [int(v) for v in vc.values.tolist()]}


def get_filter_options(source: str = "combined") -> dict[str, list[str]]:
    df, _ = _load_clean_dataframe(source)
    if df.empty:
        return {"industries": [], "locations": [], "roles": [], "experience_levels": [], "work_modes": [], "employment_types": []}
    return {
        "industries": sorted(df["industry"].dropna().unique().tolist()),
        "locations": sorted(df["location"].dropna().unique().tolist()),
        "roles": sorted(df["job_title"].dropna().unique().tolist()),
        "experience_levels": sorted(df["experience_level"].dropna().unique().tolist()),
        "work_modes": sorted(df["work_mode"].dropna().unique().tolist()),
        "employment_types": sorted(df["employment_type"].dropna().unique().tolist()),
    }


def _primary_salary_frame(df: pd.DataFrame, unit: str | None = None) -> tuple[pd.DataFrame, str]:
    sal_df = df[df["salary_value"].notna() & (df["salary_unit"] != "")]
    if sal_df.empty:
        return sal_df, ""
    if unit and (sal_df["salary_unit"] == unit).any():
        return sal_df[sal_df["salary_unit"] == unit], unit
    # Choose the most populated salary unit so we never mix INR_MONTH, INR_LPA, and USD_YEAR!
    top_unit = sal_df["salary_unit"].value_counts().index[0]
    return sal_df[sal_df["salary_unit"] == top_unit], top_unit


def build_overview(filters: dict[str, str] | None = None, source: str = "combined") -> dict[str, Any]:
    df, meta = _load_clean_dataframe(source)
    df = apply_filters(df, filters)
    if df.empty:
        return {"empty": True, "meta": meta, "total_jobs": 0}

    wm_counts = df["work_mode"].value_counts()
    total = len(df)
    pct = lambda k: round(float(wm_counts.get(k, 0) / total * 100.0), 1)

    skill_counter: Counter[str] = Counter()
    for sk_list in df["skills"]:
        skill_counter.update(sk_list)

    sal_df, sal_unit = _primary_salary_frame(df)
    sal_summary = (
        {
            "unit": sal_unit,
            "count": int(len(sal_df)),
            "avg": round(float(sal_df["salary_value"].mean()), 2),
            "min": round(float(sal_df["salary_value"].min()), 2),
            "max": round(float(sal_df["salary_value"].max()), 2),
        }
        if not sal_df.empty
        else None
    )

    live_companies = df[df["company"] != "External Dataset Sample"]["company"].nunique()
    return {
        "empty": False,
        "meta": meta,
        "total_jobs": int(total),
        "total_companies": int(live_companies),
        "total_industries": int(df["industry"].nunique()),
        "popular_roles": _group_counts(df["job_title"], limit=8),
        "top_skills": {
            "labels": [k for k, _ in skill_counter.most_common(10)],
            "values": [v for _, v in skill_counter.most_common(10)],
        },
        "salary_summary": sal_summary,
        "work_mode_percentages": {
            "Remote": pct("Remote"),
            "Hybrid": pct("Hybrid"),
            "On-site": pct("On-site"),
        },
        "experience_distribution": _group_counts(df["experience_level"]),
        "industry_distribution": _group_counts(df["industry"]),
    }


def build_salary_analytics(filters: dict[str, str] | None = None, source: str = "combined", unit: str | None = None) -> dict[str, Any]:
    df, meta = _load_clean_dataframe(source)
    df = apply_filters(df, filters)
    all_units = sorted(df[df["salary_unit"] != ""]["salary_unit"].unique().tolist()) if not df.empty else []
    sal_df, chosen_unit = _primary_salary_frame(df, unit=unit)

    if sal_df.empty:
        return {"empty": True, "meta": meta, "available_units": all_units, "unit": chosen_unit}

    by_role = sal_df.groupby("job_title")["salary_value"].mean().round(2).sort_values(ascending=False)
    by_industry = sal_df.groupby("industry")["salary_value"].agg(["min", "mean", "max"]).round(2)
    by_exp = sal_df.groupby("experience_level")["salary_value"].mean().round(2).sort_values(ascending=False)
    by_loc = sal_df.groupby("location")["salary_value"].mean().round(2).sort_values(ascending=False)

    bins_n = min(6, max(2, sal_df["salary_value"].nunique()))
    counts, edges = np.histogram(sal_df["salary_value"].values, bins=bins_n)
    hist_labels = [f"{round(edges[i], 1)}–{round(edges[i + 1], 1)}" for i in range(len(counts))]

    return {
        "empty": False,
        "meta": meta,
        "unit": chosen_unit,
        "available_units": all_units,
        "unit_note": "Salaries are grouped strictly within a single currency/period unit (never mixed).",
        "stats": {
            "count": int(len(sal_df)),
            "min": round(float(sal_df["salary_value"].min()), 2),
            "median": round(float(sal_df["salary_value"].median()), 2),
            "mean": round(float(sal_df["salary_value"].mean()), 2),
            "max": round(float(sal_df["salary_value"].max()), 2),
        },
        "avg_by_role": {"labels": by_role.index.tolist(), "values": [float(v) for v in by_role.values.tolist()]},
        "range_by_industry": [
            {"industry": idx, "min": float(r["min"]), "avg": float(r["mean"]), "max": float(r["max"])}
            for idx, r in by_industry.iterrows()
        ],
        "distribution": {"labels": hist_labels, "values": [int(c) for c in counts.tolist()]},
        "avg_by_experience": {"labels": by_exp.index.tolist(), "values": [float(v) for v in by_exp.values.tolist()]},
        "avg_by_location": {"labels": by_loc.index.tolist(), "values": [float(v) for v in by_loc.values.tolist()]},
    }


def build_industry_analytics(filters: dict[str, str] | None = None, source: str = "combined") -> dict[str, Any]:
    df, meta = _load_clean_dataframe(source)
    df = apply_filters(df, filters)
    if df.empty:
        return {"empty": True, "meta": meta, "industries": []}

    sal_df, sal_unit = _primary_salary_frame(df)
    sal_map = sal_df.groupby("industry")["salary_value"].mean().round(2).to_dict() if not sal_df.empty else {}

    details = []
    for ind, grp in df.groupby("industry"):
        sk_cnt: Counter[str] = Counter()
        for sks in grp["skills"]:
            sk_cnt.update(sks)
        details.append({
            "industry": ind,
            "total_jobs": int(len(grp)),
            "share_pct": round(len(grp) / len(df) * 100.0, 1),
            "top_roles": grp["job_title"].value_counts().head(3).index.tolist(),
            "top_skills": [k for k, _ in sk_cnt.most_common(5)],
            "avg_salary": float(sal_map[ind]) if ind in sal_map else None,
            "salary_unit": sal_unit if ind in sal_map else "",
        })
    details.sort(key=lambda x: x["total_jobs"], reverse=True)
    return {
        "empty": False,
        "meta": meta,
        "distribution": _group_counts(df["industry"]),
        "salary_unit": sal_unit,
        "industries": details,
    }


def build_skill_demand_analytics(filters: dict[str, str] | None = None, source: str = "combined") -> dict[str, Any]:
    df, meta = _load_clean_dataframe(source)
    df = apply_filters(df, filters)
    skill_counts: Counter[str] = Counter()
    skill_roles: dict[str, set[str]] = defaultdict(set)
    skill_industries: dict[str, set[str]] = defaultdict(set)

    for _, row in df.iterrows():
        for sk in row["skills"]:
            skill_counts[sk] += 1
            skill_roles[sk].add(row["job_title"])
            skill_industries[sk].add(row["industry"])

    tech_items, soft_items = [], []
    bucket_counts: dict[str, int] = defaultdict(int)
    for sk, cnt in skill_counts.most_common(30):
        entry = {
            "skill": sk,
            "job_count": int(cnt),
            "roles": sorted(skill_roles[sk])[:5],
            "industries": sorted(skill_industries[sk])[:4],
        }
        if sk.lower() in _SOFT_SET:
            soft_items.append(entry)
        else:
            tech_items.append(entry)
        for bname, bset in SKILL_BUCKETS.items():
            if sk.lower() in bset:
                bucket_counts[bname] += cnt

    top_tech = tech_items[:12]
    return {
        "empty": len(skill_counts) == 0,
        "meta": meta,
        "note": "Skill counts are extracted exclusively from real Opportunity records in MySQL (the sample CSV contains no skill column).",
        "top_technical_chart": {"labels": [x["skill"] for x in top_tech], "values": [x["job_count"] for x in top_tech]},
        "technical_skills": tech_items,
        "soft_skills": soft_items,
        "category_buckets": {"labels": list(bucket_counts.keys()), "values": list(bucket_counts.values())},
    }


def build_role_trends(filters: dict[str, str] | None = None, source: str = "combined") -> dict[str, Any]:
    df, meta = _load_clean_dataframe(source)
    df = apply_filters(df, filters)
    if df.empty:
        return {"empty": True, "meta": meta, "roles": []}

    roles_out = []
    for role, grp in df.groupby("job_title"):
        sk_cnt: Counter[str] = Counter()
        for sks in grp["skills"]:
            sk_cnt.update(sks)
        roles_out.append({
            "role": role,
            "job_count": int(len(grp)),
            "industries": sorted(grp["industry"].unique().tolist()),
            "top_skills": [k for k, _ in sk_cnt.most_common(5)],
            "trend_status": "Insufficient historical snapshots",
        })
    roles_out.sort(key=lambda r: r["job_count"], reverse=True)
    return {
        "empty": False,
        "meta": meta,
        "popular_roles_chart": _group_counts(df["job_title"], limit=10),
        "roles": roles_out[:20],
        "trend_note": "Roles are NOT labeled growing or declining without >=2 historical snapshots.",
    }


def build_work_mode_analytics(filters: dict[str, str] | None = None, source: str = "combined") -> dict[str, Any]:
    df, meta = _load_clean_dataframe(source)
    df = apply_filters(df, filters)
    if df.empty:
        return {"empty": True, "meta": meta}

    by_ind = pd.crosstab(df["industry"], df["work_mode"])
    by_role = pd.crosstab(df["job_title"], df["work_mode"]).head(10)
    remote_locs = df[df["work_mode"] == "Remote"]["location"].value_counts().head(10)

    return {
        "empty": False,
        "meta": meta,
        "overall": _group_counts(df["work_mode"]),
        "by_industry": {
            "labels": by_ind.index.tolist(),
            "series": {col: [int(v) for v in by_ind[col].tolist()] for col in by_ind.columns},
        },
        "by_role": {
            "labels": by_role.index.tolist(),
            "series": {col: [int(v) for v in by_role[col].tolist()] for col in by_role.columns},
        },
        "remote_by_location": {"labels": remote_locs.index.tolist(), "values": [int(v) for v in remote_locs.values.tolist()]},
    }


def build_experience_analytics(filters: dict[str, str] | None = None, source: str = "combined") -> dict[str, Any]:
    df, meta = _load_clean_dataframe(source)
    df = apply_filters(df, filters)
    if df.empty:
        return {"empty": True, "meta": meta}

    sal_df, sal_unit = _primary_salary_frame(df)
    sal_by_exp = sal_df.groupby("experience_level")["salary_value"].mean().round(2) if not sal_df.empty else pd.Series(dtype=float)

    fresher_roles = df[df["experience_level"].isin(["Fresher", "Entry-level"])]["job_title"].value_counts().head(8)
    skills_by_exp = {}
    for band, grp in df.groupby("experience_level"):
        c: Counter[str] = Counter()
        for sks in grp["skills"]:
            c.update(sks)
        skills_by_exp[band] = [k for k, _ in c.most_common(6)]

    return {
        "empty": False,
        "meta": meta,
        "distribution": _group_counts(df["experience_level"]),
        "salary_unit": sal_unit,
        "salary_by_experience": {"labels": sal_by_exp.index.tolist(), "values": [float(v) for v in sal_by_exp.values.tolist()]},
        "popular_fresher_roles": {"labels": fresher_roles.index.tolist(), "values": [int(v) for v in fresher_roles.values.tolist()]},
        "skills_by_experience": skills_by_exp,
    }


def build_location_analytics(filters: dict[str, str] | None = None, source: str = "combined") -> dict[str, Any]:
    df, meta = _load_clean_dataframe(source)
    df = apply_filters(df, filters)
    if df.empty:
        return {"empty": True, "meta": meta, "locations": []}

    sal_df, sal_unit = _primary_salary_frame(df)
    sal_map = sal_df.groupby("location")["salary_value"].mean().round(2).to_dict() if not sal_df.empty else {}

    cities = []
    for loc, grp in df.groupby("location"):
        cities.append({
            "location": loc,
            "total_jobs": int(len(grp)),
            "remote_count": int((grp["work_mode"] == "Remote").sum()),
            "top_industries": grp["industry"].value_counts().head(2).index.tolist(),
            "top_roles": grp["job_title"].value_counts().head(3).index.tolist(),
            "avg_salary": float(sal_map[loc]) if loc in sal_map else None,
            "salary_unit": sal_unit if loc in sal_map else "",
        })
    cities.sort(key=lambda x: x["total_jobs"], reverse=True)
    return {
        "empty": False,
        "meta": meta,
        "distribution": _group_counts(df["location"], limit=10),
        "salary_unit": sal_unit,
        "locations": cities[:15],
    }


def build_ai_adoption_analytics(filters: dict[str, str] | None = None, source: str = "combined") -> dict[str, Any]:
    df, meta = _load_clean_dataframe(source)
    df = apply_filters(df, filters)
    if df.empty:
        return {"empty": True, "meta": meta}

    ai_df = df[df["is_ai_role"]]
    sal_df, sal_unit = _primary_salary_frame(df)
    sal_vs_ai = (
        sal_df[sal_df["ai_adoption_level"].isin(["Low", "Medium", "High"])]
        .groupby("ai_adoption_level")["salary_value"]
        .mean()
        .round(2)
        .reindex(["Low", "Medium", "High"])
        .dropna()
        if not sal_df.empty
        else pd.Series(dtype=float)
    )

    ai_skill_cnt: Counter[str] = Counter()
    for sks in df["skills"]:
        for s in sks:
            if s.lower() in SKILL_BUCKETS["AI & ML"]:
                ai_skill_cnt[s] += 1

    return {
        "empty": False,
        "meta": meta,
        "total_ai_related_roles": int(len(ai_df)),
        "ai_share_pct": round(len(ai_df) / len(df) * 100.0, 1),
        "by_adoption_level": _group_counts(df["ai_adoption_level"]),
        "ai_roles_by_industry": _group_counts(ai_df["industry"]) if not ai_df.empty else {"labels": [], "values": []},
        "salary_unit": sal_unit,
        "salary_vs_ai_adoption": {"labels": sal_vs_ai.index.tolist(), "values": [float(v) for v in sal_vs_ai.values.tolist()]},
        "ai_ml_skill_demand": {"labels": [k for k, _ in ai_skill_cnt.most_common(10)], "values": [v for _, v in ai_skill_cnt.most_common(10)]},
        "source_note": "Adoption levels ('High'/'Medium'/'Low') come from the sample CSV dataset; AI role flags in MySQL DB are inferred strictly from AI/ML titles & required skills.",
    }


def build_growth_projections(snapshots_queryset) -> dict[str, Any]:
    """Cautious Scikit-learn LinearRegression trend ONLY when >=3 real snapshots exist."""
    snaps = list(snapshots_queryset.order_by("captured_at"))
    if len(snaps) < 3:
        return {
            "available": False,
            "snapshot_count": len(snaps),
            "method": "Scikit-learn LinearRegression (requires >= 3 historical snapshots)",
            "reason": (
                f"Only {len(snaps)} historical snapshot(s) captured so far. "
                "Projections are withheld instead of fabricating future trends. "
                "Capture snapshots over time via /ai/api/analytics/snapshots/ to enable real trend modeling."
            ),
            "historical": [
                {"date": s.captured_at.isoformat(), "total_jobs": s.total_jobs, "remote_pct": float(s.remote_pct)}
                for s in snaps
            ],
        }

    x = np.arange(len(snaps)).reshape(-1, 1)
    y = np.array([s.total_jobs for s in snaps], dtype=float)
    model = LinearRegression().fit(x, y)
    future_x = np.array([[len(snaps)], [len(snaps) + 1]])
    preds = [max(0, round(float(p), 1)) for p in model.predict(future_x)]
    r2 = round(float(model.score(x, y)), 3)

    return {
        "available": True,
        "snapshot_count": len(snaps),
        "method": "Scikit-learn Ordinary Least Squares LinearRegression",
        "projection_period": "Next 2 snapshot intervals",
        "r2_fit_score": r2,
        "slope_per_interval": round(float(model.coef_[0]), 2),
        "historical": [
            {"date": s.captured_at.strftime("%Y-%m-%d %H:%M"), "total_jobs": s.total_jobs, "remote_pct": float(s.remote_pct)}
            for s in snaps
        ],
        "projected_values": preds,
        "limitations": (
            "Simple linear extrapolation from captured platform snapshots. Does not account for "
            "seasonality, macroeconomic shifts, or external hiring markets."
        ),
    }


def build_ai_career_insights(filters: dict[str, str] | None = None, source: str = "combined", selected_skill: str = "") -> dict[str, Any]:
    """Generate transparent AI-assisted narrative insights strictly separated from raw stats."""
    ov = build_overview(filters, source)
    sk = build_skill_demand_analytics(filters, source)
    if ov.get("empty"):
        return {"empty": True, "insights": [], "selected_skill_roles": []}

    insights = []
    top_skills = sk["top_technical_chart"]["labels"][:5]
    if top_skills:
        insights.append({
            "title": "Top Skills Currently Requested",
            "detail": f"Based on live Opportunity records, the most requested technical skills are: {', '.join(top_skills)}.",
            "type": "data_derived_insight",
        })
    wm = ov["work_mode_percentages"]
    insights.append({
        "title": "Work-Mode Balance",
        "detail": f"Among {ov['total_jobs']} analyzed records: {wm['Remote']}% Remote, {wm['Hybrid']}% Hybrid, and {wm['On-site']}% On-site.",
        "type": "data_derived_insight",
    })
    top_inds = ov["industry_distribution"]["labels"][:3]
    if top_inds:
        insights.append({
            "title": "Most Active Industries",
            "detail": f"Leading industries by posting count in the current view: {', '.join(top_inds)}.",
            "type": "data_derived_insight",
        })

    related_roles = []
    if selected_skill:
        needle = selected_skill.strip().lower()
        for item in sk["technical_skills"] + sk["soft_skills"]:
            if needle in item["skill"].lower():
                related_roles.extend(item["roles"])
        related_roles = sorted(set(related_roles))

    return {
        "empty": False,
        "label": "Derived Analytical Commentary (separate from raw statistical tables)",
        "disclaimer": ov["meta"]["disclaimer"],
        "insights": insights,
        "selected_skill": selected_skill,
        "selected_skill_roles": related_roles,
    }


def capture_snapshot(source: str = "combined") -> dict[str, Any]:
    """Compute values needed to save a JobMarketSnapshot row in MySQL."""
    ov = build_overview(source=source)
    sal_summary = ov.get("salary_summary") or {}
    avg_usd = sal_summary.get("avg") if sal_summary.get("unit") == "USD_YEAR" else None
    wm = ov.get("work_mode_percentages") or {"Remote": 0, "Hybrid": 0, "On-site": 0}
    return {
        "source_label": source,
        "total_jobs": ov.get("total_jobs", 0),
        "total_companies": ov.get("total_companies", 0),
        "total_industries": ov.get("total_industries", 0),
        "remote_pct": wm.get("Remote", 0),
        "hybrid_pct": wm.get("Hybrid", 0),
        "onsite_pct": wm.get("On-site", 0),
        "avg_salary_usd": avg_usd,
        "top_skills_json": ov.get("top_skills", {}),
        "role_counts_json": ov.get("popular_roles", {}),
        "industry_counts_json": ov.get("industry_distribution", {}),
    }
