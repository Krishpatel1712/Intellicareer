"""AdminApp Database Management views: CompanyJoinHistory, LoginHistory, and ActivityLog."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta

from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.functions import TruncDate, TruncMonth, TruncWeek
from django.shortcuts import render
from django.utils import timezone

from accountapp.models import ActivityLog, Application, LoginHistory, Opportunity, UserProfile
from companyapp.models import CompanyJoinHistory, CompanyProfile, DirectMessage, Interview
from studentapp.models import Course

from .views import _base_ctx, admin_required


def get_database_kpis() -> dict:
    """Compute the 12 live MySQL KPI counts requested for Admin Database Management."""
    return {
        "kpi_students": UserProfile.objects.filter(role=UserProfile.ROLE_STUDENT).count(),
        "kpi_companies": CompanyProfile.objects.count(),
        "kpi_job_companies": CompanyProfile.objects.filter(company_type__icontains="Job").count(),
        "kpi_internship_companies": CompanyProfile.objects.filter(company_type__icontains="Internship").count(),
        "kpi_student_logins": LoginHistory.objects.filter(user_role=UserProfile.ROLE_STUDENT, status=LoginHistory.STATUS_SUCCESS).count(),
        "kpi_company_logins": LoginHistory.objects.filter(user_role=UserProfile.ROLE_RECRUITER, status=LoginHistory.STATUS_SUCCESS).count(),
        "kpi_jobs": Opportunity.objects.filter(opportunity_type=Opportunity.TYPE_JOB).count(),
        "kpi_internships": Opportunity.objects.filter(opportunity_type=Opportunity.TYPE_INTERNSHIP).count(),
        "kpi_job_apps": Application.objects.filter(opportunity__opportunity_type=Opportunity.TYPE_JOB).count(),
        "kpi_internship_apps": Application.objects.filter(opportunity__opportunity_type=Opportunity.TYPE_INTERNSHIP).count(),
        "kpi_courses": Course.objects.count(),
        "kpi_messages": DirectMessage.objects.count(),
    }


@admin_required
def admin_company_joins_view(request):
    ctx = _base_ctx(request, "company_joins")
    q = request.GET.get("q", "").strip()
    ctype = request.GET.get("type", "").strip()
    ver = request.GET.get("verification", "").strip()

    qs = CompanyJoinHistory.objects.select_related("company_profile", "user").order_by("-joined_at")
    if q:
        qs = qs.filter(Q(company_name__icontains=q) | Q(company_email__icontains=q) | Q(industry__icontains=q))
    if ctype:
        qs = qs.filter(company_type__icontains=ctype)
    if ver:
        qs = qs.filter(verification_status__iexact=ver)

    page_obj = Paginator(qs, 15).get_page(request.GET.get("page"))
    ctx.update(
        {
            "page_obj": page_obj,
            "q": q,
            "ctype": ctype,
            "ver": ver,
            **get_database_kpis(),
        }
    )
    return render(request, "adminapp/company_joins.html", ctx)


@admin_required
def admin_login_history_view(request):
    ctx = _base_ctx(request, "login_history")
    q = request.GET.get("q", "").strip()
    role = request.GET.get("role", "").strip()
    status = request.GET.get("status", "").strip()

    qs = LoginHistory.objects.select_related("user").order_by("-created_at")
    if q:
        qs = qs.filter(Q(attempted_email__icontains=q) | Q(user__username__icontains=q) | Q(browser_info__icontains=q))
    if role:
        qs = qs.filter(user_role__iexact=role)
    if status:
        qs = qs.filter(status__iexact=status)

    page_obj = Paginator(qs, 20).get_page(request.GET.get("page"))
    ctx.update(
        {
            "page_obj": page_obj,
            "q": q,
            "role": role,
            "status": status,
            "status_choices": [s[0] for s in LoginHistory.STATUS_CHOICES],
            **get_database_kpis(),
        }
    )
    return render(request, "adminapp/login_history.html", ctx)


@admin_required
def admin_platform_activity_view(request):
    ctx = _base_ctx(request, "platform_activity")
    q = request.GET.get("q", "").strip()
    role = request.GET.get("role", "").strip()
    act_type = request.GET.get("activity_type", "").strip()

    qs = ActivityLog.objects.select_related("user").order_by("-created_at")
    if q:
        qs = qs.filter(Q(description__icontains=q) | Q(user__username__icontains=q) | Q(activity_type__icontains=q))
    if role:
        qs = qs.filter(user_role__iexact=role)
    if act_type:
        qs = qs.filter(activity_type__icontains=act_type)

    page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))
    types = list(ActivityLog.objects.values_list("activity_type", flat=True).distinct().order_by("activity_type"))
    ctx.update(
        {
            "page_obj": page_obj,
            "q": q,
            "role": role,
            "act_type": act_type,
            "activity_types": types,
            **get_database_kpis(),
        }
    )
    return render(request, "adminapp/platform_activity.html", ctx)


@admin_required
def admin_interviews_view(request):
    """Admin platform-wide interview oversight and monitoring."""
    ctx = _base_ctx(request, "interviews")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()
    mode = request.GET.get("mode", "").strip()

    qs = Interview.objects.select_related("student", "company", "opportunity").order_by("-interview_date", "-interview_time")
    if q:
        qs = qs.filter(
            Q(student__username__icontains=q)
            | Q(student__first_name__icontains=q)
            | Q(student__last_name__icontains=q)
            | Q(student__email__icontains=q)
            | Q(opportunity__title__icontains=q)
            | Q(opportunity__company__icontains=q)
        )
    if status:
        qs = qs.filter(status__iexact=status)
    if mode:
        qs = qs.filter(mode__iexact=mode)

    page_obj = Paginator(qs, 20).get_page(request.GET.get("page"))
    all_iv = Interview.objects.all()
    ctx.update(
        {
            "page_obj": page_obj,
            "q": q,
            "status": status,
            "mode": mode,
            "status_choices": [s[0] for s in Interview.STATUS_CHOICES],
            "mode_choices": [m[0] for m in Interview.MODE_CHOICES],
            "total_count": all_iv.count(),
            "accepted_count": all_iv.filter(student_response="Accepted").count(),
            "pending_count": all_iv.filter(student_response="Pending").count(),
        }
    )
    return render(request, "adminapp/interviews.html", ctx)


def _resolve_date_range(request) -> tuple[str, str, date, date, str]:
    """Parse requested analytics range into (range_key, range_label, start_date, end_date, group_by)."""
    today = timezone.localdate()
    range_key = request.GET.get("range", "30d").strip().lower()
    group_by = request.GET.get("group", "").strip().lower()

    if range_key == "today":
        start_d, end_d, label = today, today, "Today"
        default_group = "daily"
    elif range_key == "7d":
        start_d, end_d, label = today - timedelta(days=6), today, "Last 7 Days"
        default_group = "daily"
    elif range_key == "90d":
        start_d, end_d, label = today - timedelta(days=89), today, "Last 3 Months"
        default_group = "weekly"
    elif range_key == "custom":
        try:
            start_d = date.fromisoformat(request.GET.get("start", "").strip())
            end_d = date.fromisoformat(request.GET.get("end", "").strip())
        except ValueError:
            start_d, end_d = today - timedelta(days=29), today
        if start_d > end_d:
            start_d, end_d = end_d, start_d
        label = "Custom Date Range"
        span_days = (end_d - start_d).days
        default_group = "monthly" if span_days > 120 else ("weekly" if span_days > 35 else "daily")
    else:
        range_key = "30d"
        start_d, end_d, label = today - timedelta(days=29), today, "Last 30 Days"
        default_group = "daily"

    if group_by not in {"daily", "weekly", "monthly"}:
        group_by = default_group
    return range_key, label, start_d, end_d, group_by


@admin_required
def admin_analytics_view(request):
    """Dynamic Job Market Insights & Analytics powered by real MySQL date-range queries."""
    ctx = _base_ctx(request, "analytics")
    range_key, range_label, start_d, end_d, group_by = _resolve_date_range(request)

    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(start_d, time.min), tz)
    end_dt = timezone.make_aware(datetime.combine(end_d, time.max), tz)

    opps_qs = Opportunity.objects.filter(created_at__range=(start_dt, end_dt))
    apps_qs = Application.objects.filter(created_at__range=(start_dt, end_dt))
    ivs_qs = Interview.objects.filter(interview_date__range=(start_d, end_d))
    students_qs = UserProfile.objects.filter(role=UserProfile.ROLE_STUDENT, user__date_joined__range=(start_dt, end_dt))
    companies_qs = CompanyProfile.objects.filter(created_at__range=(start_dt, end_dt))

    trunc_fn = {"daily": TruncDate, "weekly": TruncWeek, "monthly": TruncMonth}[group_by]

    def _bucket_key(val):
        if val is None:
            return None
        if isinstance(val, datetime):
            return val.date()
        return val

    jobs_by_bucket = {
        _bucket_key(r["bucket"]): r["total"]
        for r in opps_qs.filter(opportunity_type=Opportunity.TYPE_JOB)
        .annotate(bucket=trunc_fn("created_at"))
        .values("bucket")
        .annotate(total=Count("id"))
    }
    internships_by_bucket = {
        _bucket_key(r["bucket"]): r["total"]
        for r in opps_qs.filter(opportunity_type=Opportunity.TYPE_INTERNSHIP)
        .annotate(bucket=trunc_fn("created_at"))
        .values("bucket")
        .annotate(total=Count("id"))
    }
    apps_by_bucket = {
        _bucket_key(r["bucket"]): r["total"]
        for r in apps_qs.annotate(bucket=trunc_fn("created_at"))
        .values("bucket")
        .annotate(total=Count("id"))
    }

    all_buckets = sorted({b for b in (*jobs_by_bucket, *internships_by_bucket, *apps_by_bucket) if b is not None})
    if not all_buckets:
        all_buckets = [start_d]
    if group_by == "monthly":
        trend_labels = [b.strftime("%b %Y") for b in all_buckets]
    else:
        trend_labels = [b.strftime("%d %b") for b in all_buckets]

    status_rows = list(apps_qs.values("status").annotate(total=Count("id")).order_by("-total"))

    skill_counter: Counter[str] = Counter()
    skill_source_qs = opps_qs if opps_qs.exists() else Opportunity.objects.all()
    for raw_skills in skill_source_qs.values_list("skills", flat=True):
        for part in (raw_skills or "").split(","):
            name = part.strip()
            if name:
                skill_counter[name] += 1
    top_skills = skill_counter.most_common(8)

    ind_rows = list(
        CompanyProfile.objects.exclude(industry="")
        .values("industry")
        .annotate(total=Count("id"))
        .order_by("-total")[:8]
    )

    chart_data = {
        "trend_labels": trend_labels,
        "trend_jobs": [jobs_by_bucket.get(b, 0) for b in all_buckets],
        "trend_internships": [internships_by_bucket.get(b, 0) for b in all_buckets],
        "trend_apps": [apps_by_bucket.get(b, 0) for b in all_buckets],
        "status_labels": [r["status"] or "Unknown" for r in status_rows],
        "status_values": [r["total"] for r in status_rows],
        "skill_labels": [k for k, _ in top_skills],
        "skill_values": [v for _, v in top_skills],
        "industry_labels": [r["industry"] for r in ind_rows],
        "industry_values": [r["total"] for r in ind_rows],
    }

    ctx.update(
        {
            "range_key": range_key,
            "range_label": range_label,
            "start_date": start_d,
            "end_date": end_d,
            "group_by": group_by,
            "metrics": {
                "jobs_count": opps_qs.filter(opportunity_type=Opportunity.TYPE_JOB).count(),
                "internships_count": opps_qs.filter(opportunity_type=Opportunity.TYPE_INTERNSHIP).count(),
                "applications_count": apps_qs.count(),
                "interviews_count": ivs_qs.count(),
                "students_count": students_qs.count(),
                "companies_count": companies_qs.count(),
            },
            "chart_data": chart_data,
        }
    )
    return render(request, "adminapp/analytics.html", ctx)
