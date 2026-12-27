"""Job Market & Career Insights Analyzer (Pandas / NumPy).

Clearly separates historical/dataset observations from projection columns.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import numpy as np
import pandas as pd

from .common import JOB_MARKET_CSV


def compute_job_market_insights(opportunities_queryset=None) -> dict[str, Any]:
    """Compute real dataset-based market analytics + live DB skill demand."""
    if not JOB_MARKET_CSV.exists():
        return {"error": "Dataset job_market_dataset.csv not found."}

    df = pd.read_csv(JOB_MARKET_CSV)

    avg_salary_by_title = (
        df.groupby("job_title")["salary_usd"].mean().round(0).sort_values(ascending=False)
    )
    industry_dist = df["industry"].value_counts()

    hist_counts, hist_edges = np.histogram(df["salary_usd"], bins=6)
    salary_bins = [
        f"${int(hist_edges[i] / 1000)}k–${int(hist_edges[i + 1] / 1000)}k"
        for i in range(len(hist_counts))
    ]

    salary_vs_ai = (
        df.groupby("ai_adoption_level")["salary_usd"].mean().round(0).reindex(["Low", "Medium", "High"]).dropna()
    )
    remote_by_industry = (
        df[df["remote_friendly"] == "Yes"].groupby("industry").size().sort_values(ascending=False)
    )
    growth_by_title = (
        df.groupby("job_title")["growth_projection_pct"].mean().round(1).sort_values(ascending=False)
    )
    remote_share_pct = round(float((df["remote_friendly"] == "Yes").mean() * 100.0), 1)

    in_demand_skills: list[dict[str, Any]] = []
    if opportunities_queryset is not None:
        counter: Counter[str] = Counter()
        for opp in opportunities_queryset:
            for sk in opp.skill_list:
                counter[sk] += 1
        in_demand_skills = [{"skill": k, "count": v} for k, v in counter.most_common(10)]

    return {
        "row_count": int(len(df)),
        "dataset_source": "studentapp/data/job_market_dataset.csv",
        "data_disclaimer": (
            "Dataset averages and distributions reflect historical/sample records in "
            "job_market_dataset.csv. Growth percentages are illustrative dataset projection "
            "columns, not guaranteed future outcomes."
        ),
        "remote_share_pct": remote_share_pct,
        "in_demand_platform_skills": in_demand_skills,
        "emerging_roles": growth_by_title.head(5).index.tolist(),
        "avg_salary_by_title": {
            "labels": avg_salary_by_title.index.tolist(),
            "values": [int(v) for v in avg_salary_by_title.values.tolist()],
        },
        "industry_distribution": {
            "labels": industry_dist.index.tolist(),
            "values": [int(v) for v in industry_dist.values.tolist()],
        },
        "salary_distribution": {
            "labels": salary_bins,
            "values": [int(v) for v in hist_counts.tolist()],
        },
        "salary_vs_ai_adoption": {
            "labels": salary_vs_ai.index.tolist(),
            "values": [int(v) for v in salary_vs_ai.values.tolist()],
        },
        "remote_by_industry": {
            "labels": remote_by_industry.index.tolist(),
            "values": [int(v) for v in remote_by_industry.values.tolist()],
        },
        "growth_projections": {
            "labels": growth_by_title.index.tolist(),
            "values": [float(v) for v in growth_by_title.values.tolist()],
        },
    }
