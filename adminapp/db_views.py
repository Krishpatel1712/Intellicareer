"""AdminApp Database Management views: CompanyJoinHistory, LoginHistory, and ActivityLog."""

from __future__ import annotations

from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

from accountapp.models import ActivityLog, Application, LoginHistory, Opportunity, UserProfile
from companyapp.models import CompanyJoinHistory, CompanyProfile, DirectMessage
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
