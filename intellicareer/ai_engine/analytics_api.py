"""DRF REST API views for Job Market Intelligence & Analytics (/ai/api/analytics/)."""

from __future__ import annotations

from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from .models import AnalyticsReport, JobMarketSnapshot
from .services import market_analytics as ma


class AnalyticsThrottle(UserRateThrottle):
    scope = "ai_burst"


def _extract_filters(request) -> tuple[dict[str, str], str]:
    source = request.GET.get("source", "combined").strip()
    if source not in {"combined", "live_db", "sample_csv"}:
        source = "combined"
    filters = {
        "industry": request.GET.get("industry", "").strip(),
        "location": request.GET.get("location", "").strip(),
        "role": request.GET.get("role", "").strip(),
        "experience": request.GET.get("experience", "").strip(),
        "work_mode": request.GET.get("work_mode", "").strip(),
        "employment_type": request.GET.get("employment_type", "").strip(),
        "date_from": request.GET.get("date_from", "").strip(),
        "date_to": request.GET.get("date_to", "").strip(),
    }
    return filters, source


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
@throttle_classes([AnalyticsThrottle])
def api_analytics_bundle(request):
    """Combined payload for updating every interactive chart in a single round-trip."""
    filters, source = _extract_filters(request)
    unit = request.GET.get("unit") or None
    skill = request.GET.get("skill", "").strip()
    snaps = JobMarketSnapshot.objects.filter(source_label=source)
    return Response({
        "filter_options": ma.get_filter_options(source),
        "overview": ma.build_overview(filters, source),
        "salary": ma.build_salary_analytics(filters, source, unit=unit),
        "industries": ma.build_industry_analytics(filters, source),
        "skills": ma.build_skill_demand_analytics(filters, source),
        "roles": ma.build_role_trends(filters, source),
        "work_modes": ma.build_work_mode_analytics(filters, source),
        "experience": ma.build_experience_analytics(filters, source),
        "locations": ma.build_location_analytics(filters, source),
        "ai_adoption": ma.build_ai_adoption_analytics(filters, source),
        "projections": ma.build_growth_projections(snaps),
        "career_insights": ma.build_ai_career_insights(filters, source, selected_skill=skill),
    })


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_overview(request):
    f, s = _extract_filters(request)
    return Response(ma.build_overview(f, s))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_salary(request):
    f, s = _extract_filters(request)
    return Response(ma.build_salary_analytics(f, s, unit=request.GET.get("unit") or None))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_industries(request):
    f, s = _extract_filters(request)
    return Response(ma.build_industry_analytics(f, s))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_skills(request):
    f, s = _extract_filters(request)
    return Response(ma.build_skill_demand_analytics(f, s))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_roles(request):
    f, s = _extract_filters(request)
    return Response(ma.build_role_trends(f, s))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_work_modes(request):
    f, s = _extract_filters(request)
    return Response(ma.build_work_mode_analytics(f, s))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_experience(request):
    f, s = _extract_filters(request)
    return Response(ma.build_experience_analytics(f, s))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_locations(request):
    f, s = _extract_filters(request)
    return Response(ma.build_location_analytics(f, s))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_ai_adoption(request):
    f, s = _extract_filters(request)
    return Response(ma.build_ai_adoption_analytics(f, s))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_projections(request):
    _, s = _extract_filters(request)
    return Response(ma.build_growth_projections(JobMarketSnapshot.objects.filter(source_label=s)))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_career_insights(request):
    f, s = _extract_filters(request)
    return Response(ma.build_ai_career_insights(f, s, selected_skill=request.GET.get("skill", "").strip()))


@api_view(["GET", "POST"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_snapshots(request):
    if request.method == "POST":
        source = request.data.get("source", "combined")
        if source not in {"combined", "live_db", "sample_csv"}:
            return Response({"error": "Invalid source label."}, status=400)
        payload = ma.capture_snapshot(source=source)
        snap = JobMarketSnapshot.objects.create(**payload)
        return Response(
            {
                "id": snap.id,
                "source_label": snap.source_label,
                "total_jobs": snap.total_jobs,
                "captured_at": snap.captured_at,
            },
            status=status.HTTP_201_CREATED,
        )

    rows = JobMarketSnapshot.objects.all()[:20]
    return Response([
        {
            "id": r.id,
            "source_label": r.source_label,
            "total_jobs": r.total_jobs,
            "total_companies": r.total_companies,
            "total_industries": r.total_industries,
            "remote_pct": float(r.remote_pct),
            "captured_at": r.captured_at,
        }
        for r in rows
    ])


@api_view(["GET", "POST"])
@permission_classes([permissions.IsAuthenticated])
def api_analytics_reports(request):
    if request.method == "POST":
        title = str(request.data.get("title", "Market Intelligence Snapshot")).strip()[:180]
        source = request.data.get("source", "combined")
        if source not in {"combined", "live_db", "sample_csv"}:
            source = "combined"
        filters = request.data.get("filters") if isinstance(request.data.get("filters"), dict) else {}
        summary = ma.build_overview(filters, source)
        rep = AnalyticsReport.objects.create(
            created_by=request.user,
            title=title,
            filters_json=filters,
            data_source=source,
            summary_json=summary,
        )
        return Response(
            {"id": rep.id, "title": rep.title, "data_source": rep.data_source, "created_at": rep.created_at},
            status=status.HTTP_201_CREATED,
        )

    rows = AnalyticsReport.objects.filter(created_by=request.user)[:20]
    return Response([
        {
            "id": r.id,
            "title": r.title,
            "data_source": r.data_source,
            "filters": r.filters_json,
            "summary": r.summary_json,
            "created_at": r.created_at,
        }
        for r in rows
    ])
