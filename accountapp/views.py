"""Database-backed views for IntelliCareer accountapp.

Includes dynamic directory queries, real Application/Resume/ContactMessage CRUD,
server-side SavedOpportunity bookmarks, strict role guards, and Django Auth.
"""

from __future__ import annotations

import re
import uuid

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator, validate_email
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import add_never_cache_headers, never_cache
from django.views.decorators.http import require_POST

from .data import (
    CAREER_GUIDANCE_CARDS,
    HOW_IT_WORKS_STEPS,
    WHY_CHOOSE_FEATURES,
)
from .models import (
    Application,
    ContactMessage,
    JobCategory,
    Opportunity,
    Resume,
    SavedOpportunity,
    UserProfile,
)


def _google_oauth_context() -> dict:
    cid = getattr(settings, "GOOGLE_CLIENT_ID", "")
    csec = getattr(settings, "GOOGLE_CLIENT_SECRET", "")
    return {
        "google_oauth_configured": bool(cid and csec),
        "google_redirect_uri": getattr(settings, "GOOGLE_REDIRECT_URI", ""),
    }


def _clerk_context() -> dict:
    pub_key = getattr(settings, "CLERK_PUBLISHABLE_KEY", "")
    sec_key = getattr(settings, "CLERK_SECRET_KEY", "")
    return {
        "clerk_configured": bool(pub_key and sec_key),
        "clerk_publishable_key": pub_key if (pub_key and sec_key) else "",
        **_google_oauth_context(),
    }


def _get_or_create_profile(user: User) -> UserProfile:
    """Return user's verified profile, assigning admin only to staff/superusers."""
    default_role = (
        UserProfile.ROLE_ADMIN if (user.is_superuser or user.is_staff) else UserProfile.ROLE_STUDENT
    )
    profile, _ = UserProfile.objects.get_or_create(
        user=user,
        defaults={
            "role": default_role,
            "profile_completed": (default_role == UserProfile.ROLE_ADMIN),
        },
    )
    if (user.is_superuser or user.is_staff) and profile.role != UserProfile.ROLE_ADMIN:
        profile.role = UserProfile.ROLE_ADMIN
        profile.profile_completed = True
        profile.save(update_fields=["role", "profile_completed"])
    return profile


def _redirect_for_role(user: User):
    profile = _get_or_create_profile(user)
    if profile.role == UserProfile.ROLE_ADMIN:
        return redirect("adminapp:dashboard")
    if profile.role == UserProfile.ROLE_RECRUITER:
        from companyapp.models import CompanyProfile
        cp = CompanyProfile.objects.filter(user=user).first()
        if not cp or not cp.profile_completed:
            return redirect("companyapp:edit_company_profile")
        return redirect("companyapp:dashboard")
    return redirect("studentapp:dashboard")


def _generate_unique_username(email: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9._-]", "", email.split("@", 1)[0]).lower() or "user"
    candidate = base[:24]
    while User.objects.filter(username__iexact=candidate).exists():
        candidate = f"{base[:18]}_{uuid.uuid4().hex[:5]}"
    return candidate


def _query_opportunities(
    opp_type: str,
    query: str,
    location: str,
    category: str,
    work_mode: str,
    *,
    company: str = "",
    industry: str = "",
    job_type: str = "",
    duration: str = "",
    skills: str = "",
):
    from datetime import date
    from adminapp.models import JobModerationRecord

    qs = (
        Opportunity.objects.filter(
            is_active=True,
            listing_status=Opportunity.STATUS_ACTIVE,
            is_sample=False,
            opportunity_type=opp_type,
        )
        .filter(Q(deadline__isnull=True) | Q(deadline__gte=date.today()))
        .exclude(
            moderation_record__status__in=[
                JobModerationRecord.STATUS_PENDING,
                JobModerationRecord.STATUS_REJECTED,
                JobModerationRecord.STATUS_DEACTIVATED,
                JobModerationRecord.STATUS_CLOSED,
            ]
        )
        .select_related("category", "company_profile")
    )
    q = query.strip()
    loc = location.strip()
    cat = category.strip()
    wm = work_mode.strip()

    if q:
        qs = qs.filter(
            Q(title__icontains=q)
            | Q(company__icontains=q)
            | Q(company_profile__company_name__icontains=q)
            | Q(description__icontains=q)
            | Q(skills__icontains=q)
        )
    if loc:
        qs = qs.filter(Q(location__icontains=loc) | Q(work_mode__icontains=loc))
    if cat:
        qs = qs.filter(category__slug=cat)
    if wm:
        qs = qs.filter(work_mode__iexact=wm)
    if company.strip():
        qs = qs.filter(
            Q(company__icontains=company.strip())
            | Q(company_profile__company_name__icontains=company.strip())
        )
    if industry.strip():
        qs = qs.filter(company_profile__industry__icontains=industry.strip())
    if job_type.strip():
        qs = qs.filter(job_type__iexact=job_type.strip())
    if duration.strip():
        qs = qs.filter(duration__icontains=duration.strip())
    if skills.strip():
        qs = qs.filter(skills__icontains=skills.strip())
    return qs


def _saved_ids_for_user(user) -> set[int]:
    if not user.is_authenticated:
        return set()
    return set(SavedOpportunity.objects.filter(user=user).values_list("opportunity_id", flat=True))


# ---------------------------------------------------------------------------
# Public Pages (Database-Backed)
# ---------------------------------------------------------------------------
def _featured_companies_queryset(request):
    """Return approved, active registered companies with live job/internship counts and filters."""
    from companyapp.models import CompanyProfile
    from adminapp.models import CompanyVerificationRecord

    qs = (
        CompanyProfile.objects.filter(
            is_active=True,
            user__is_active=True,
            verification_record__status=CompanyVerificationRecord.STATUS_APPROVED,
        )
        .select_related("user", "verification_record")
        .annotate(
            active_jobs_count=Count(
                "user__posted_opportunities",
                filter=Q(
                    user__posted_opportunities__opportunity_type=Opportunity.TYPE_JOB,
                    user__posted_opportunities__is_active=True,
                    user__posted_opportunities__listing_status=Opportunity.STATUS_ACTIVE,
                ),
                distinct=True,
            ),
            active_internships_count=Count(
                "user__posted_opportunities",
                filter=Q(
                    user__posted_opportunities__opportunity_type=Opportunity.TYPE_INTERNSHIP,
                    user__posted_opportunities__is_active=True,
                    user__posted_opportunities__listing_status=Opportunity.STATUS_ACTIVE,
                ),
                distinct=True,
            ),
        )
        .distinct()
        .order_by("company_name")
    )

    company_q = request.GET.get("company_q", "").strip()
    company_city = request.GET.get("company_city", "").strip()
    company_industry = request.GET.get("company_industry", "").strip()
    has_jobs = request.GET.get("has_jobs", "").strip()
    has_internships = request.GET.get("has_internships", "").strip()

    if company_q:
        qs = qs.filter(
            Q(company_name__icontains=company_q)
            | Q(description__icontains=company_q)
            | Q(industry__icontains=company_q)
        )
    if company_city:
        qs = qs.filter(Q(city__icontains=company_city) | Q(location__icontains=company_city))
    if company_industry:
        qs = qs.filter(industry__iexact=company_industry)
    if has_jobs == "1":
        qs = qs.filter(active_jobs_count__gt=0)
    if has_internships == "1":
        qs = qs.filter(active_internships_count__gt=0)

    base_approved = CompanyProfile.objects.filter(
        is_active=True,
        user__is_active=True,
        verification_record__status=CompanyVerificationRecord.STATUS_APPROVED,
    )
    cities = sorted({c.strip() for c in base_approved.exclude(city="").values_list("city", flat=True) if c.strip()})
    industries = sorted({i.strip() for i in base_approved.exclude(industry="").values_list("industry", flat=True) if i.strip()})

    return qs, {
        "company_q": company_q,
        "company_city": company_city,
        "company_industry": company_industry,
        "has_jobs": has_jobs,
        "has_internships": has_internships,
        "company_cities": cities,
        "company_industries": industries,
    }


def home_view(request):
    """Render the IntelliCareer Home Page showing live approved opportunities first, filled with demo-only samples."""
    from datetime import date
    import logging
    from django.db import DatabaseError
    from django.http import HttpResponse
    from adminapp.models import JobModerationRecord
    from .home_samples import SAMPLE_FEATURED_INTERNSHIPS, SAMPLE_FEATURED_JOBS

    db_logger = logging.getLogger("intellicareer.db")
    today = date.today()
    excluded_mod = [
        JobModerationRecord.STATUS_PENDING,
        JobModerationRecord.STATUS_REJECTED,
        JobModerationRecord.STATUS_DEACTIVATED,
        JobModerationRecord.STATUS_CLOSED,
    ]
    live_base_q = (
        Q(is_active=True)
        & Q(listing_status=Opportunity.STATUS_ACTIVE)
        & Q(is_sample=False)
        & (Q(deadline__isnull=True) | Q(deadline__gte=today))
    )

    try:
        categories = list(
            JobCategory.objects.annotate(
                live_count=Count(
                    "opportunities",
                    filter=Q(
                        opportunities__is_active=True,
                        opportunities__listing_status=Opportunity.STATUS_ACTIVE,
                        opportunities__is_sample=False,
                    )
                    & (Q(opportunities__deadline__isnull=True) | Q(opportunities__deadline__gte=today)),
                    distinct=True,
                )
            ).order_by("display_order", "title")
        )

        live_jobs = list(
            Opportunity.objects.filter(live_base_q, opportunity_type=Opportunity.TYPE_JOB)
            .exclude(moderation_record__status__in=excluded_mod)
            .select_related("category", "company_profile")
            .order_by("-is_featured", "-created_at")[:6]
        )
        live_internships = list(
            Opportunity.objects.filter(live_base_q, opportunity_type=Opportunity.TYPE_INTERNSHIP)
            .exclude(moderation_record__status__in=excluded_mod)
            .select_related("category", "company_profile")
            .order_by("-is_featured", "-created_at")[:6]
        )
        featured_companies_qs, company_filters = _featured_companies_queryset(request)
        featured_companies = list(featured_companies_qs)
        saved_ids = _saved_ids_for_user(request.user)
    except DatabaseError as exc:
        db_cfg = settings.DATABASES.get("default", {})
        db_logger.error(
            "Database unavailable in home_view (host=%s, port=%s, db=%s): %s",
            db_cfg.get("HOST") or "<EMPTY>",
            db_cfg.get("PORT") or "<EMPTY>",
            db_cfg.get("NAME") or "<EMPTY>",
            exc,
        )
        return HttpResponse(
            "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<title>Service Temporarily Unavailable — IntelliCareer</title></head>"
            "<body style='font-family:system-ui,sans-serif;max-width:560px;margin:4rem auto;padding:1.5rem;text-align:center;'>"
            "<h1>Database Temporarily Unavailable</h1>"
            "<p>IntelliCareer could not connect to its MySQL database right now. "
            "No placeholder jobs are shown. Please verify database configuration and try again shortly.</p>"
            "</body></html>",
            status=503,
        )

    featured_jobs = list(live_jobs)
    if len(featured_jobs) < 4:
        featured_jobs.extend(SAMPLE_FEATURED_JOBS[: 4 - len(featured_jobs)])

    internships = list(live_internships)
    if len(internships) < 4:
        internships.extend(SAMPLE_FEATURED_INTERNSHIPS[: 4 - len(internships)])

    return render(
        request,
        "accountapp/index.html",
        {
            "active_nav": "home",
            "categories": categories,
            "featured_jobs": featured_jobs,
            "internships": internships,
            "live_jobs_count": len(live_jobs),
            "live_internships_count": len(live_internships),
            "has_demo_jobs": len(live_jobs) < 4,
            "has_demo_internships": len(live_internships) < 4,
            "featured_companies": featured_companies,
            "steps": HOW_IT_WORKS_STEPS,
            "features": WHY_CHOOSE_FEATURES,
            "guidance_cards": CAREER_GUIDANCE_CARDS,
            "saved_ids": saved_ids,
            **company_filters,
        },
    )


def companies_list_view(request):
    """Universal public Companies Directory (/companies/) displaying ALL approved & active companies globally."""
    from django.core.paginator import Paginator
    from adminapp.models import CompanyVerificationRecord
    from companyapp.models import CompanyProfile

    public_company_q = Q(verification_record__status=CompanyVerificationRecord.STATUS_APPROVED) | Q(is_reference_profile=True)
    approved_qs = (
        CompanyProfile.objects.filter(
            public_company_q,
            is_active=True,
            user__is_active=True,
        )
        .select_related("user", "verification_record")
        .annotate(
            active_jobs_count=Count(
                "user__posted_opportunities",
                filter=Q(
                    user__posted_opportunities__opportunity_type=Opportunity.TYPE_JOB,
                    user__posted_opportunities__is_active=True,
                    user__posted_opportunities__listing_status=Opportunity.STATUS_ACTIVE,
                ),
                distinct=True,
            ),
            active_internships_count=Count(
                "user__posted_opportunities",
                filter=Q(
                    user__posted_opportunities__opportunity_type=Opportunity.TYPE_INTERNSHIP,
                    user__posted_opportunities__is_active=True,
                    user__posted_opportunities__listing_status=Opportunity.STATUS_ACTIVE,
                ),
                distinct=True,
            ),
        )
        .distinct()
    )

    # Summary stats across all approved & active companies
    total_approved = approved_qs.count()
    total_open_jobs = Opportunity.objects.filter(
        opportunity_type=Opportunity.TYPE_JOB,
        is_active=True,
        listing_status=Opportunity.STATUS_ACTIVE,
        posted_by__company_profile__is_active=True,
        posted_by__company_profile__verification_record__status=CompanyVerificationRecord.STATUS_APPROVED,
    ).count()
    total_open_internships = Opportunity.objects.filter(
        opportunity_type=Opportunity.TYPE_INTERNSHIP,
        is_active=True,
        listing_status=Opportunity.STATUS_ACTIVE,
        posted_by__company_profile__is_active=True,
        posted_by__company_profile__verification_record__status=CompanyVerificationRecord.STATUS_APPROVED,
    ).count()

    # Dynamic filter option lists from ALL publicly visible companies (no city restriction)
    base_approved = CompanyProfile.objects.filter(
        public_company_q,
        is_active=True,
        user__is_active=True,
    )
    industries = sorted(
        {i.strip() for i in base_approved.exclude(industry="").values_list("industry", flat=True) if i.strip()}
    )
    cities = sorted(
        {c.strip() for c in base_approved.exclude(city="").values_list("city", flat=True) if c.strip()}
    )
    states = sorted(
        {s.strip() for s in base_approved.exclude(state="").values_list("state", flat=True) if s.strip()}
    )
    size_choices = [(val, lbl) for val, lbl in CompanyProfile.SIZE_CHOICES if val]

    # GET parameters (none restricted or pre-selected by default)
    q = request.GET.get("q", "").strip()
    industry = request.GET.get("industry", "").strip()
    city = request.GET.get("city", "").strip()
    state = request.GET.get("state", "").strip()
    country = request.GET.get("country", "").strip()
    location = request.GET.get("location", "").strip()
    size = request.GET.get("size", "").strip()
    company_type = request.GET.get("type", "").strip().lower()
    sort = request.GET.get("sort", "newest").strip().lower()

    qs = approved_qs
    if q:
        qs = qs.filter(
            Q(company_name__icontains=q)
            | Q(description__icontains=q)
            | Q(industry__icontains=q)
        )
    if industry:
        qs = qs.filter(industry__iexact=industry)
    if city:
        qs = qs.filter(Q(city__icontains=city) | Q(location__icontains=city))
    if state:
        qs = qs.filter(Q(state__icontains=state) | Q(location__icontains=state))
    if country:
        qs = qs.filter(
            Q(country__icontains=country)
            | Q(location__icontains=country)
            | Q(address__icontains=country)
            | Q(state__icontains=country)
        )
    if location:
        qs = qs.filter(
            Q(city__icontains=location)
            | Q(state__icontains=location)
            | Q(location__icontains=location)
            | Q(address__icontains=location)
        )
    if size:
        qs = qs.filter(company_size=size)
    if company_type == "hiring_jobs":
        qs = qs.filter(active_jobs_count__gt=0)
    elif company_type == "hiring_internships":
        qs = qs.filter(active_internships_count__gt=0)
    elif company_type == "hiring_any":
        qs = qs.filter(Q(active_jobs_count__gt=0) | Q(active_internships_count__gt=0))
    elif company_type:
        qs = qs.filter(company_type__icontains=company_type)

    if sort == "az":
        qs = qs.order_by("company_name")
    elif sort == "za":
        qs = qs.order_by("-company_name")
    elif sort == "jobs":
        qs = qs.order_by("-active_jobs_count", "company_name")
    else:
        sort = "newest"
        qs = qs.order_by("-created_at", "company_name")

    paginator = Paginator(qs, 9)
    page_obj = paginator.get_page(request.GET.get("page"))

    # Preserve active filter params on pagination links
    params = request.GET.copy()
    params.pop("page", None)
    querystring = params.urlencode()

    has_active_filters = bool(
        q or industry or city or state or country or location or size or company_type or (sort and sort != "newest")
    )

    return render(
        request,
        "accountapp/companies.html",
        {
            "active_nav": "companies",
            "page_obj": page_obj,
            "companies": page_obj.object_list,
            "total_results": paginator.count,
            "total_approved": total_approved,
            "total_open_jobs": total_open_jobs,
            "total_open_internships": total_open_internships,
            "industries": industries,
            "cities": cities,
            "states": states,
            "size_choices": size_choices,
            "q": q,
            "selected_industry": industry,
            "selected_city": city,
            "selected_state": state,
            "selected_country": country,
            "selected_location": location,
            "selected_size": size,
            "selected_type": company_type,
            "selected_sort": sort,
            "has_active_filters": has_active_filters,
            "querystring": querystring,
        },
    )


def company_public_detail_view(request, company_id: int):
    """Public profile page for an approved and active registered company."""
    from companyapp.models import CompanyProfile
    from adminapp.models import CompanyVerificationRecord

    company = get_object_or_404(
        CompanyProfile.objects.select_related("user", "verification_record"),
        Q(verification_record__status=CompanyVerificationRecord.STATUS_APPROVED) | Q(is_reference_profile=True),
        pk=company_id,
        is_active=True,
        user__is_active=True,
    )
    jobs = Opportunity.objects.filter(
        Q(company_profile=company) | Q(posted_by=company.user),
        opportunity_type=Opportunity.TYPE_JOB,
        is_active=True,
        listing_status=Opportunity.STATUS_ACTIVE,
    ).distinct().order_by("-created_at")
    internships = Opportunity.objects.filter(
        Q(company_profile=company) | Q(posted_by=company.user),
        opportunity_type=Opportunity.TYPE_INTERNSHIP,
        is_active=True,
        listing_status=Opportunity.STATUS_ACTIVE,
    ).distinct().order_by("-created_at")
    return render(
        request,
        "accountapp/company_detail.html",
        {
            "active_nav": "companies",
            "company": company,
            "jobs": jobs,
            "internships": internships,
        },
    )


def ahmedabad_directory_public_view(request):
    """Legacy /companies/ahmedabad/ route safely redirected to the universal Companies Directory."""
    return redirect("accountapp:companies")


def jobs_view(request):
    from adminapp.models import CompanyVerificationRecord
    from companyapp.models import CompanyProfile

    query = request.GET.get("q", "")
    location = request.GET.get("location", "")
    category = request.GET.get("category", "")
    work_mode = request.GET.get("mode", "")
    company = request.GET.get("company", "")
    industry = request.GET.get("industry", "")
    experience = request.GET.get("experience", "")
    job_type = request.GET.get("job_type", "")
    skills = request.GET.get("skills", "")

    public_q = Q(verification_record__status=CompanyVerificationRecord.STATUS_APPROVED) | Q(is_reference_profile=True)
    job_companies = (
        CompanyProfile.objects.filter(public_q, is_active=True, user__is_active=True)
        .select_related("user", "verification_record")
        .annotate(
            active_jobs_count=Count(
                "opportunities",
                filter=Q(
                    opportunities__opportunity_type=Opportunity.TYPE_JOB,
                    opportunities__is_active=True,
                    opportunities__listing_status=Opportunity.STATUS_ACTIVE,
                ),
                distinct=True,
            )
        )
        .order_by("-is_reference_profile", "company_name")
        .distinct()
    )
    if query.strip():
        job_companies = job_companies.filter(
            Q(company_name__icontains=query.strip())
            | Q(industry__icontains=query.strip())
            | Q(description__icontains=query.strip())
        )
    if location.strip():
        job_companies = job_companies.filter(
            Q(city__icontains=location.strip())
            | Q(state__icontains=location.strip())
            | Q(country__icontains=location.strip())
            | Q(location__icontains=location.strip())
        )
    if industry.strip():
        job_companies = job_companies.filter(industry__icontains=industry.strip())
    if company.strip():
        job_companies = job_companies.filter(company_name__icontains=company.strip())

    all_industries = sorted({
        i.strip() for i in CompanyProfile.objects.filter(public_q, is_active=True).exclude(industry="").values_list("industry", flat=True) if i.strip()
    })

    jobs = _query_opportunities(
        Opportunity.TYPE_JOB, query, location, category, work_mode,
        company=company, industry=industry, job_type=job_type, skills=skills,
    )
    if experience.strip():
        jobs = jobs.filter(experience__icontains=experience.strip())
    selected_category_obj = (
        JobCategory.objects.filter(slug=category.strip()).first()
        if category.strip()
        else None
    )

    return render(
        request,
        "accountapp/jobs.html",
        {
            "active_nav": "jobs",
            "job_companies": job_companies,
            "job_companies_count": job_companies.count(),
            "industries": all_industries,
            "jobs": jobs,
            "total_count": jobs.count(),
            "categories": JobCategory.objects.all().order_by("display_order", "title"),
            "query": query,
            "location": location,
            "selected_category": category.strip(),
            "selected_category_obj": selected_category_obj,
            "selected_mode": work_mode,
            "company_filter": company,
            "industry_filter": industry,
            "experience_filter": experience,
            "job_type_filter": job_type,
            "skills_filter": skills,
            "saved_ids": _saved_ids_for_user(request.user),
        },
    )


def internships_view(request):
    from adminapp.models import CompanyVerificationRecord
    from companyapp.models import CompanyProfile

    query = request.GET.get("q", "")
    location = request.GET.get("location", "")
    category = request.GET.get("category", "")
    work_mode = request.GET.get("mode", "")
    company = request.GET.get("company", "")
    industry = request.GET.get("industry", "")
    duration = request.GET.get("duration", "")
    stipend = request.GET.get("stipend", "")
    skills = request.GET.get("skills", "")

    public_q = Q(verification_record__status=CompanyVerificationRecord.STATUS_APPROVED) | Q(is_reference_profile=True)
    internship_companies = (
        CompanyProfile.objects.filter(public_q, is_active=True, user__is_active=True)
        .select_related("user", "verification_record")
        .annotate(
            active_internships_count=Count(
                "opportunities",
                filter=Q(
                    opportunities__opportunity_type=Opportunity.TYPE_INTERNSHIP,
                    opportunities__is_active=True,
                    opportunities__listing_status=Opportunity.STATUS_ACTIVE,
                ),
                distinct=True,
            )
        )
        .filter(Q(company_type__icontains="Internship") | Q(active_internships_count__gt=0))
        .order_by("-is_reference_profile", "company_name")
        .distinct()
    )
    if query.strip():
        internship_companies = internship_companies.filter(
            Q(company_name__icontains=query.strip())
            | Q(industry__icontains=query.strip())
            | Q(description__icontains=query.strip())
        )
    if location.strip():
        internship_companies = internship_companies.filter(
            Q(city__icontains=location.strip())
            | Q(state__icontains=location.strip())
            | Q(country__icontains=location.strip())
            | Q(location__icontains=location.strip())
        )
    if industry.strip():
        internship_companies = internship_companies.filter(industry__icontains=industry.strip())
    if company.strip():
        internship_companies = internship_companies.filter(company_name__icontains=company.strip())

    internships = _query_opportunities(
        Opportunity.TYPE_INTERNSHIP, query, location, category, work_mode,
        company=company, industry=industry, duration=duration, skills=skills,
    )
    if stipend.strip():
        internships = internships.filter(stipend__icontains=stipend.strip())
    selected_category_obj = (
        JobCategory.objects.filter(slug=category.strip()).first()
        if category.strip()
        else None
    )

    return render(
        request,
        "accountapp/internships.html",
        {
            "active_nav": "internships",
            "internship_companies": internship_companies,
            "internship_companies_count": internship_companies.count(),
            "internships": internships,
            "total_count": internships.count(),
            "categories": JobCategory.objects.all().order_by("display_order", "title"),
            "query": query,
            "location": location,
            "selected_category": category.strip(),
            "selected_category_obj": selected_category_obj,
            "selected_mode": work_mode,
            "company_filter": company,
            "industry_filter": industry,
            "duration_filter": duration,
            "stipend_filter": stipend,
            "skills_filter": skills,
            "saved_ids": _saved_ids_for_user(request.user),
        },
    )


def _handle_opportunity_detail(request, slug: str, opp_type: str):
    from adminapp.models import JobModerationRecord
    from companyapp.models import CompanyProfile

    opportunity = get_object_or_404(
        Opportunity.objects.select_related("category", "company_profile", "posted_by"),
        slug=slug,
        opportunity_type=opp_type,
        is_active=True,
    )
    mod_rec = JobModerationRecord.objects.filter(opportunity=opportunity).first()
    if mod_rec and mod_rec.status != JobModerationRecord.STATUS_APPROVED:
        from django.http import Http404
        raise Http404("This listing is not publicly available.")

    central_company = opportunity.company_profile
    if not central_company and opportunity.posted_by_id:
        central_company = CompanyProfile.objects.filter(user_id=opportunity.posted_by_id).first()
    user_role = "anonymous"
    student_profile = None
    student_details = None
    if request.user.is_authenticated:
        profile = _get_or_create_profile(request.user)
        user_role = profile.role
        if user_role == UserProfile.ROLE_STUDENT:
            from studentapp.models import StudentDetails
            student_profile = profile
            student_details = StudentDetails.objects.filter(user=request.user).first()

    is_student = user_role == UserProfile.ROLE_STUDENT
    already_applied = (
        is_student
        and Application.objects.filter(opportunity=opportunity, applicant=request.user).exists()
    )
    applied = already_applied

    if request.method == "POST":
        if not request.user.is_authenticated:
            msg = (
                "Please login as a student to apply for this job."
                if opp_type == Opportunity.TYPE_JOB
                else "Please login as a student to apply for this internship."
            )
            messages.info(request, msg)
            return redirect(f"{reverse('accountapp:login')}?next={request.path}")
        if not is_student:
            messages.error(request, "Only Student accounts can apply for jobs and internships.")
            return redirect(request.path)
        if opportunity.application_mode == Opportunity.APP_MODE_EXTERNAL:
            messages.info(request, "This opportunity accepts applications directly on the company's official website.")
            return redirect(request.path)
        if opportunity.is_expired:
            messages.error(request, "This opportunity has expired and is no longer accepting applications.")
            return redirect(request.path)

        full_name = request.POST.get("full_name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        phone = request.POST.get("phone", "").strip()[:24]
        qualification = request.POST.get("qualification", "").strip()[:180]
        skills = request.POST.get("skills", "").strip()[:300]
        cover_letter = request.POST.get("cover_letter", "").strip()
        additional_info = request.POST.get("additional_info", "").strip()
        note = (request.POST.get("note", "") or cover_letter).strip()
        resume_file = request.FILES.get("resume_file")

        if already_applied:
            messages.info(request, f"You have already applied for {opportunity.title}.")
        elif not full_name or len(full_name) < 2:
            messages.error(request, "Please enter your full name.")
        elif resume_file and not resume_file.name.lower().endswith(".pdf"):
            messages.error(request, "Resume upload must be a PDF file (.pdf).")
        elif resume_file and resume_file.size > 5 * 1024 * 1024:
            messages.error(request, "Resume PDF must be smaller than 5 MB.")
        else:
            try:
                validate_email(email)
            except ValidationError:
                messages.error(request, "Please enter a valid email address.")
            else:
                app_obj = Application.objects.create(
                    opportunity=opportunity,
                    applicant=request.user,
                    full_name=full_name,
                    email=email,
                    phone=phone,
                    qualification=qualification,
                    skills=skills,
                    resume_file=resume_file,
                    cover_letter=cover_letter,
                    additional_info=additional_info,
                    note=note,
                    status=Application.STATUS_PENDING,
                )
                from .email_service import (
                    send_application_confirmation_email,
                    send_new_application_company_email,
                )
                send_application_confirmation_email(app_obj)
                send_new_application_company_email(app_obj)
                if opportunity.posted_by_id:
                    from companyapp.models import CompanyNotification
                    CompanyNotification.objects.create(
                        company_id=opportunity.posted_by_id,
                        title=f"New Application: {opportunity.title}",
                        message=f"{full_name} applied for {opportunity.title}.",
                        category=CompanyNotification.CATEGORY_APPLICATION,
                        link_url=reverse("companyapp:application_detail", args=[app_obj.id]),
                    )
                applied = True
                already_applied = True
                messages.success(
                    request,
                    f"Your application has been submitted successfully through IntelliCareer. Application ID: {app_obj.application_code}.",
                )

    related = Opportunity.objects.filter(
        is_active=True, opportunity_type=opp_type
    ).exclude(pk=opportunity.pk)[:3]
    is_saved = (
        request.user.is_authenticated
        and SavedOpportunity.objects.filter(user=request.user, opportunity=opportunity).exists()
    )

    return render(
        request,
        "accountapp/opportunity_detail.html",
        {
            "active_nav": "jobs" if opp_type == Opportunity.TYPE_JOB else "internships",
            "opportunity": opportunity,
            "company_profile": central_company,
            "kind": opp_type,
            "applied": applied,
            "already_applied": already_applied,
            "can_apply": is_student,
            "user_role": user_role,
            "is_saved": is_saved,
            "related": related,
            "student_profile": student_profile,
            "student_details": student_details,
        },
    )


def apply_login_prompt_view(request, kind: str, slug: str):
    """Redirect anonymous visitors clicking Apply Now to Student Login with the exact prompt."""
    opp_type = Opportunity.TYPE_INTERNSHIP if kind == "internship" else Opportunity.TYPE_JOB
    opportunity = get_object_or_404(Opportunity, slug=slug, opportunity_type=opp_type, is_active=True)
    detail_url = reverse(
        "accountapp:internship_detail" if opp_type == Opportunity.TYPE_INTERNSHIP else "accountapp:job_detail",
        args=[opportunity.slug],
    )
    if not request.user.is_authenticated:
        msg = (
            "Please login as a student to apply for this job."
            if opp_type == Opportunity.TYPE_JOB
            else "Please login as a student to apply for this internship."
        )
        messages.info(request, msg)
        return redirect(f"{reverse('accountapp:login')}?next={detail_url}")
    profile = _get_or_create_profile(request.user)
    if profile.role != UserProfile.ROLE_STUDENT:
        messages.error(request, "Only Student accounts can apply for jobs and internships.")
    return redirect(detail_url)


def job_detail_view(request, slug: str):
    return _handle_opportunity_detail(request, slug, Opportunity.TYPE_JOB)


def internship_detail_view(request, slug: str):
    return _handle_opportunity_detail(request, slug, Opportunity.TYPE_INTERNSHIP)


def career_guidance_view(request):
    from studentapp.models import Course, LearningSkill

    return render(
        request,
        "accountapp/career_guidance.html",
        {
            "active_nav": "guidance",
            "guidance_cards": CAREER_GUIDANCE_CARDS,
            "categories": JobCategory.objects.all(),
            "learning_skills": LearningSkill.objects.filter(is_published=True).order_by("display_order", "name"),
            "courses": Course.objects.filter(is_published=True).prefetch_related("lessons", "videos", "notes").order_by("display_order", "title"),
        },
    )


def skill_detail_public_view(request, slug: str):
    """Dedicated skill-based learning page (/skills/<slug>/)."""
    from studentapp.models import Course, CourseEnrollment, CourseNote, CourseQuiz, CourseVideo, LearningSkill

    skill = get_object_or_404(
        LearningSkill.objects.prefetch_related("resources"),
        slug=slug,
        is_published=True,
    )
    courses = list(
        Course.objects.filter(skill=skill, is_published=True)
        .prefetch_related("lessons", "videos", "notes", "quizzes__questions")
        .order_by("display_order", "title")
    )
    videos = list(
        CourseVideo.objects.filter(course__in=courses)
        .select_related("course", "lesson")
        .order_by("lesson__order", "order", "id")
    )
    notes = list(
        CourseNote.objects.filter(course__in=courses)
        .select_related("course", "lesson")
        .order_by("lesson__order", "order", "id")
    )
    quizzes = list(CourseQuiz.objects.filter(course__in=courses).prefetch_related("questions"))

    course_cards = []
    enrolled_course_ids = set()
    if request.user.is_authenticated:
        enrolled_course_ids = set(
            CourseEnrollment.objects.filter(student=request.user, course__in=courses).values_list("course_id", flat=True)
        )
    for c in courses:
        course_cards.append(
            {
                "course": c,
                "enrolled": c.id in enrolled_course_ids,
                "progress": c.completion_for_user(request.user) if request.user.is_authenticated else {"pct": 0, "completed": 0, "total": c.lessons.count()},
                "videos_count": c.videos.count(),
                "lessons_count": c.lessons.count(),
            }
        )

    related_jobs = Opportunity.objects.filter(
        is_active=True,
        listing_status=Opportunity.STATUS_ACTIVE,
        opportunity_type=Opportunity.TYPE_JOB,
        skills__icontains=skill.name.split(".")[0].split(" ")[0],
    )[:3]

    return render(
        request,
        "accountapp/skill_learning.html",
        {
            "active_nav": "guidance",
            "skill": skill,
            "course_cards": course_cards,
            "videos": videos,
            "notes": notes,
            "quizzes": quizzes,
            "resources": list(skill.resources.all()),
            "related_jobs": related_jobs,
            "enrolled_course_ids": enrolled_course_ids,
        },
    )


def note_reader_view(request, note_id: int):
    """In-app reader for structured study notes (PDF download gated to enrolled students/admin)."""
    from studentapp.models import CourseEnrollment, CourseNote

    note = get_object_or_404(
        CourseNote.objects.select_related("course", "lesson", "course__skill"),
        pk=note_id,
    )
    can_download = False
    if request.user.is_authenticated:
        from adminapp.utils import is_admin_user
        can_download = is_admin_user(request.user) or CourseEnrollment.objects.filter(
            student=request.user, course=note.course
        ).exists()
        from .auth_tracking import record_activity
        record_activity(
            request.user,
            "Note Viewed",
            f"Read study note '{note.title}' in '{note.course.title}'.",
            related_object_type="CourseNote",
            related_object_id=note.id,
        )
    return render(
        request,
        "accountapp/note_reader.html",
        {
            "active_nav": "guidance",
            "note": note,
            "can_download": can_download,
        },
    )


def resume_builder_view(request):
    """Persistent Resume Builder: Create/Read/Update saved Resume for logged-in users."""
    resume_obj = None
    if request.user.is_authenticated:
        resume_obj = Resume.objects.filter(user=request.user).first()

    if request.method == "POST":
        if not request.user.is_authenticated:
            messages.info(request, "Please log in to save your resume to your account.")
            return redirect("accountapp:login")

        full_name = request.POST.get("full_name", "").strip()
        headline = request.POST.get("headline", "").strip()
        contact_info = request.POST.get("contact_info", "").strip()
        summary = request.POST.get("summary", "").strip()
        education = request.POST.get("education", "").strip()
        skills = request.POST.get("skills", "").strip()
        projects = request.POST.get("projects", "").strip()

        if not full_name:
            messages.error(request, "Please enter your Full Name before saving your resume.")
        else:
            resume_obj, created = Resume.objects.update_or_create(
                user=request.user,
                defaults={
                    "full_name": full_name,
                    "headline": headline,
                    "contact_info": contact_info,
                    "summary": summary,
                    "education": education,
                    "skills": skills,
                    "projects": projects,
                },
            )
            messages.success(
                request,
                "Resume created and saved to your account!" if created else "Resume updated successfully!",
            )
            return redirect("accountapp:resume_builder")

    return render(
        request,
        "accountapp/resume_builder.html",
        {
            "active_nav": "resume",
            "resume": resume_obj,
        },
    )


@login_required
@require_POST
def resume_delete_view(request):
    deleted, _ = Resume.objects.filter(user=request.user).delete()
    if deleted:
        messages.success(request, "Your saved resume was deleted.")
    else:
        messages.info(request, "No saved resume found to delete.")
    return redirect("accountapp:resume_builder")


def about_view(request):
    return render(
        request,
        "accountapp/about.html",
        {"active_nav": "about", "features": WHY_CHOOSE_FEATURES},
    )


def contact_view(request):
    """Persist Contact Us submissions into ContactMessage table (no login required, spam-protected)."""
    from django.core.cache import cache

    sent = False
    form_data = {"name": "", "email": "", "phone": "", "subject": "General Inquiry", "message": ""}
    if request.user.is_authenticated:
        form_data["name"] = request.user.get_full_name() or request.user.username
        form_data["email"] = request.user.email

    if request.method == "POST":
        # Honeypot spam check (hidden field should remain empty for human visitors)
        if request.POST.get("website_hp", "").strip():
            messages.success(request, "Thank you for reaching out! Your message has been received.")
            return redirect("accountapp:contact")

        # Basic IP rate limiting (5 submissions per 10 minutes)
        client_ip = (request.META.get("REMOTE_ADDR") or "unknown").strip()
        rate_key = f"ic_contact_rl_{client_ip}"
        count = int(cache.get(rate_key) or 0)

        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        phone = request.POST.get("phone", "").strip()[:24]
        subject = request.POST.get("subject", "General Inquiry").strip() or "General Inquiry"
        message_text = request.POST.get("message", "").strip()
        form_data = {"name": name, "email": email, "phone": phone, "subject": subject, "message": message_text}

        email_valid = True
        try:
            validate_email(email)
        except ValidationError:
            email_valid = False

        if count >= 5:
            messages.error(request, "Too many messages submitted recently. Please try again in a few minutes.")
        elif not name or len(name) < 2:
            messages.error(request, "Please enter your full name.")
        elif not email_valid:
            messages.error(request, "Please enter a valid email address.")
        elif len(message_text) < 10:
            messages.error(request, "Please enter a message of at least 10 characters.")
        else:
            cache.set(rate_key, count + 1, timeout=600)
            msg_obj = ContactMessage.objects.create(
                user=request.user if request.user.is_authenticated else None,
                name=name,
                email=email,
                phone=phone,
                subject=subject,
                message=message_text,
            )
            from .email_service import send_admin_alert_email, send_contact_confirmation_email
            send_contact_confirmation_email(msg_obj)
            send_admin_alert_email(
                f"New Contact Message: {subject}",
                f"From {name} ({email}{', ' + phone if phone else ''}): {message_text[:200]}",
                "/adminapp/contact-messages/",
            )
            sent = True
            form_data["message"] = ""
            form_data["phone"] = ""
            messages.success(request, "Thank you for reaching out! Your message has been saved and a confirmation email was sent.")

    return render(
        request,
        "accountapp/contact.html",
        {"active_nav": "contact", "sent": sent, "form_data": form_data},
    )


# ---------------------------------------------------------------------------
# Saved Bookmark Toggle & Student Application Withdrawal
# ---------------------------------------------------------------------------
@login_required
@require_POST
def saved_toggle_view(request, slug: str):
    opportunity = get_object_or_404(Opportunity, slug=slug, is_active=True)
    obj, created = SavedOpportunity.objects.get_or_create(user=request.user, opportunity=opportunity)
    if not created:
        obj.delete()
        saved = False
    else:
        saved = True

    total_saved = SavedOpportunity.objects.filter(user=request.user).count()
    if request.headers.get("X-Requested-With") == "XMLHttpRequest" or "application/json" in request.headers.get("Accept", ""):
        return JsonResponse({"saved": saved, "count": total_saved, "title": opportunity.title})

    messages.success(
        request,
        f"Saved '{opportunity.title}' to your dashboard." if saved else f"Removed '{opportunity.title}' from saved items.",
    )
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or "accountapp:student_dashboard"
    return redirect(next_url)


@login_required
@require_POST
def application_withdraw_view(request, pk: int):
    app_obj = get_object_or_404(Application, pk=pk, applicant=request.user)
    title = app_obj.opportunity.title
    app_obj.delete()
    messages.success(request, f"Withdrew your application for {title}.")
    return redirect("accountapp:student_dashboard")


# ---------------------------------------------------------------------------
# Recruiter / Admin Opportunity & Application CRUD
# ---------------------------------------------------------------------------
def _can_manage_opportunity(user: User, opportunity: Opportunity) -> bool:
    profile = _get_or_create_profile(user)
    if profile.role == UserProfile.ROLE_ADMIN:
        return True
    return profile.role == UserProfile.ROLE_RECRUITER and opportunity.posted_by_id == user.id


@login_required
def opportunity_create_view(request):
    profile = _get_or_create_profile(request.user)
    if profile.role not in (UserProfile.ROLE_RECRUITER, UserProfile.ROLE_ADMIN):
        messages.error(request, "Only Recruiter or Admin accounts can post opportunities.")
        return _redirect_for_role(request.user)

    if profile.role == UserProfile.ROLE_RECRUITER:
        from adminapp.models import CompanyVerificationRecord
        from companyapp.models import CompanyProfile

        cp = CompanyProfile.objects.filter(user=request.user).first()
        ver = CompanyVerificationRecord.objects.filter(company_profile=cp).first() if cp else None
        if not ver or ver.status != CompanyVerificationRecord.STATUS_APPROVED:
            messages.error(
                request,
                "Your company account is pending admin verification. You can publish jobs and internships once approved.",
            )
            return redirect("companyapp:dashboard")

    categories = JobCategory.objects.all()
    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        company = request.POST.get("company", "").strip() or profile.company_name
        opp_type = request.POST.get("opportunity_type", Opportunity.TYPE_JOB).strip().lower()
        location = request.POST.get("location", "").strip()
        work_mode = request.POST.get("work_mode", Opportunity.MODE_HYBRID).strip()
        category_id = request.POST.get("category") or None
        skills = request.POST.get("skills", "").strip()
        description = request.POST.get("description", "").strip()
        responsibilities = request.POST.get("responsibilities", "").strip()
        requirements = request.POST.get("requirements", "").strip()

        if opp_type not in (Opportunity.TYPE_JOB, Opportunity.TYPE_INTERNSHIP):
            opp_type = Opportunity.TYPE_JOB
        if not title or not company or not location or not description:
            messages.error(request, "Title, Company, Location, and Description are required.")
        else:
            category = JobCategory.objects.filter(pk=category_id).first() if category_id else None
            opp = Opportunity.objects.create(
                opportunity_type=opp_type,
                title=title,
                company=company,
                category=category,
                posted_by=request.user,
                location=location,
                work_mode=work_mode if work_mode in dict(Opportunity.WORK_MODE_CHOICES) else Opportunity.MODE_HYBRID,
                job_type=request.POST.get("job_type", "Full-Time").strip(),
                experience=request.POST.get("experience", "0–2 Years").strip(),
                salary=request.POST.get("salary", "").strip(),
                duration=request.POST.get("duration", "").strip(),
                stipend=request.POST.get("stipend", "").strip(),
                skills=skills,
                description=description,
                responsibilities=responsibilities,
                requirements=requirements,
                is_sample=False,
                is_featured=(profile.role == UserProfile.ROLE_ADMIN and request.POST.get("is_featured") == "on"),
            )
            from .email_service import send_job_posted_email
            send_job_posted_email(opp)
            messages.success(request, f"Published '{opp.title}' successfully!")
            return redirect("accountapp:recruiter_dashboard" if profile.role == UserProfile.ROLE_RECRUITER else "accountapp:admin_dashboard")

    return render(
        request,
        "accountapp/opportunity_form.html",
        {
            "active_nav": "dashboard",
            "mode": "create",
            "categories": categories,
            "profile": profile,
            "opportunity": None,
        },
    )


@login_required
def opportunity_edit_view(request, slug: str):
    opportunity = get_object_or_404(Opportunity, slug=slug)
    if not _can_manage_opportunity(request.user, opportunity):
        messages.error(request, "You do not have permission to edit this listing.")
        return _redirect_for_role(request.user)

    profile = _get_or_create_profile(request.user)
    categories = JobCategory.objects.all()

    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        company = request.POST.get("company", "").strip()
        location = request.POST.get("location", "").strip()
        description = request.POST.get("description", "").strip()
        if not title or not company or not location or not description:
            messages.error(request, "Title, Company, Location, and Description are required.")
        else:
            opportunity.title = title
            opportunity.company = company
            opportunity.location = location
            opportunity.description = description
            opportunity.skills = request.POST.get("skills", "").strip()
            opportunity.responsibilities = request.POST.get("responsibilities", "").strip()
            opportunity.requirements = request.POST.get("requirements", "").strip()
            opportunity.work_mode = request.POST.get("work_mode", opportunity.work_mode).strip()
            opportunity.job_type = request.POST.get("job_type", opportunity.job_type).strip()
            opportunity.experience = request.POST.get("experience", opportunity.experience).strip()
            opportunity.salary = request.POST.get("salary", opportunity.salary).strip()
            opportunity.duration = request.POST.get("duration", opportunity.duration).strip()
            opportunity.stipend = request.POST.get("stipend", opportunity.stipend).strip()
            category_id = request.POST.get("category") or None
            opportunity.category = JobCategory.objects.filter(pk=category_id).first() if category_id else None
            opportunity.save()
            messages.success(request, f"Updated '{opportunity.title}' successfully!")
            return redirect("accountapp:recruiter_dashboard" if profile.role == UserProfile.ROLE_RECRUITER else "accountapp:admin_dashboard")

    return render(
        request,
        "accountapp/opportunity_form.html",
        {
            "active_nav": "dashboard",
            "mode": "edit",
            "categories": categories,
            "profile": profile,
            "opportunity": opportunity,
        },
    )


@login_required
@require_POST
def opportunity_delete_view(request, slug: str):
    opportunity = get_object_or_404(Opportunity, slug=slug)
    if not _can_manage_opportunity(request.user, opportunity):
        messages.error(request, "You do not have permission to delete this listing.")
        return _redirect_for_role(request.user)

    profile = _get_or_create_profile(request.user)
    title = opportunity.title
    opportunity.delete()
    messages.success(request, f"Deleted listing '{title}'.")
    return redirect("accountapp:recruiter_dashboard" if profile.role == UserProfile.ROLE_RECRUITER else "accountapp:admin_dashboard")


@login_required
@require_POST
def application_status_update_view(request, pk: int):
    app_obj = get_object_or_404(Application.objects.select_related("opportunity"), pk=pk)
    if not _can_manage_opportunity(request.user, app_obj.opportunity):
        messages.error(request, "You do not have permission to update this application.")
        return _redirect_for_role(request.user)

    new_status = request.POST.get("status", "").strip()
    valid_statuses = dict(Application.STATUS_CHOICES)
    if new_status in valid_statuses:
        app_obj.status = new_status
        app_obj.save(update_fields=["status", "updated_at"])
        from .email_service import send_application_status_email
        send_application_status_email(app_obj)
        messages.success(request, f"Updated {app_obj.full_name}'s status to '{new_status}'.")
    else:
        messages.error(request, "Invalid application status.")

    profile = _get_or_create_profile(request.user)
    return redirect("accountapp:recruiter_dashboard" if profile.role == UserProfile.ROLE_RECRUITER else "accountapp:admin_dashboard")


# ---------------------------------------------------------------------------
# Admin Contact Message Actions
# ---------------------------------------------------------------------------
@login_required
@require_POST
def contact_message_status_view(request, pk: int):
    profile = _get_or_create_profile(request.user)
    if profile.role != UserProfile.ROLE_ADMIN:
        messages.error(request, "Admin privileges required.")
        return _redirect_for_role(request.user)

    msg = get_object_or_404(ContactMessage, pk=pk)
    new_status = request.POST.get("status", "").strip()
    if new_status in dict(ContactMessage.STATUS_CHOICES):
        msg.status = new_status
        msg.save(update_fields=["status", "updated_at"])
        messages.success(request, f"Message from {msg.name} marked as '{new_status}'.")
    return redirect("accountapp:admin_dashboard")


@login_required
@require_POST
def contact_message_delete_view(request, pk: int):
    profile = _get_or_create_profile(request.user)
    if profile.role != UserProfile.ROLE_ADMIN:
        messages.error(request, "Admin privileges required.")
        return _redirect_for_role(request.user)

    msg = get_object_or_404(ContactMessage, pk=pk)
    msg.delete()
    messages.success(request, "Contact message deleted.")
    return redirect("accountapp:admin_dashboard")


# ---------------------------------------------------------------------------
# Authentication, Onboarding & Protected Role-Based Dashboards
# ---------------------------------------------------------------------------
def _safe_next_url_for_role(request, user: User, next_url: str | None) -> str | None:
    """Validate ?next= is same-host and matches the user's authorized role prefix."""
    if not next_url or not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return None
    profile = _get_or_create_profile(user)
    if next_url.startswith("/adminapp/"):
        return next_url if (user.is_superuser or user.is_staff or profile.role == UserProfile.ROLE_ADMIN) else None
    if next_url.startswith("/company/"):
        return next_url if profile.role == UserProfile.ROLE_RECRUITER else None
    if next_url.startswith("/student/"):
        return next_url if profile.role == UserProfile.ROLE_STUDENT else None
    return next_url


def csrf_failure_view(request, reason=""):
    """Graceful CSRF recovery page (e.g., stale tab submitted after logout in another tab)."""
    resp = render(
        request,
        "accountapp/csrf_failure.html",
        {"reason": reason, "active_nav": "home"},
        status=403,
    )
    add_never_cache_headers(resp)
    return resp


@never_cache
def login_view(request):
    """Always render the Login page on GET — never auto-redirect already-signed-in tabs.

    Security: tracks failed attempts, shows Math CAPTCHA after 3 failures, locks temporarily
    after 5 failures, supports 30-day Remember Me, new-device email alerts, and suspicious-login OTP.
    """
    from .auth_tracking import parse_user_agent, record_login_event
    from .email_service import (
        send_new_device_login_email,
        send_otp_verification_email,
        send_suspicious_login_email,
    )
    from .models import LoginHistory
    from .security import (
        CAPTCHA_AFTER_FAILURES,
        PENDING_LOGIN_OTP_KEY,
        approximate_location,
        clear_failed_logins,
        generate_math_captcha,
        get_client_ip,
        get_failed_attempts,
        is_login_locked,
        is_new_device_for_user,
        needs_captcha,
        record_failed_login,
        register_user_session,
        verify_math_captcha,
    )
    import time

    form_email = ""
    ip_addr = get_client_ip(request)
    show_captcha = False
    captcha_prompt = ""
    locked_minutes = 0
    remember_checked = False

    if request.method == "POST":
        identifier = request.POST.get("email", "").strip()
        form_email = identifier
        password = request.POST.get("password", "")
        remember_me = request.POST.get("remember_me") == "on"
        remember_checked = remember_me
        next_url = (request.GET.get("next") or request.POST.get("next") or "").strip()

        if not identifier or not password:
            messages.error(request, "Please enter both your email address and password.")
        else:
            matched_user = User.objects.filter(email__iexact=identifier).first()
            locked, rem_secs = is_login_locked(identifier, ip_addr)
            if locked:
                locked_minutes = max(1, (rem_secs + 59) // 60)
                record_login_event(request, matched_user, attempted_email=identifier, method=LoginHistory.METHOD_EMAIL, status=LoginHistory.STATUS_LOCKED)
                messages.error(
                    request,
                    f"Too many failed login attempts. This account is temporarily locked for {locked_minutes} minute(s).",
                )
                show_captcha = True
            else:
                prev_failures = get_failed_attempts(identifier, ip_addr)
                captcha_ok = True
                if needs_captcha(identifier, ip_addr):
                    show_captcha = True
                    captcha_ans = request.POST.get("captcha_answer", "")
                    if not verify_math_captcha(request, captcha_ans):
                        captcha_ok = False
                        messages.error(request, "Please solve the security verification challenge correctly.")

                if captcha_ok:
                    username_to_auth = matched_user.username if matched_user else identifier
                    user = authenticate(request, username=username_to_auth, password=password)
                    if user is not None:
                        clear_failed_logins(identifier, ip_addr)
                        profile = UserProfile.objects.filter(user=user).first()
                        # Suspicious login check: require Email OTP if user had >=3 failures before succeeding
                        if prev_failures >= CAPTCHA_AFTER_FAILURES and profile and profile.email_verified and user.email:
                            request.session[PENDING_LOGIN_OTP_KEY] = {
                                "user_id": user.id,
                                "remember_me": remember_me,
                                "next": next_url,
                                "created_at": int(time.time()),
                            }
                            ok_otp, _ = send_otp_verification_email(
                                user,
                                purpose="suspicious_login",
                                enforce_cooldown=False,
                                subject="IntelliCareer Suspicious Login Verification Code",
                            )
                            if ok_otp:
                                messages.info(
                                    request,
                                    "Unusual login activity detected. Please enter the 6-digit verification code sent to your email.",
                                )
                                return redirect("accountapp:login_otp_verify")
                            # If email delivery failed, fail safely back to normal login error
                            request.session.pop(PENDING_LOGIN_OTP_KEY, None)

                        is_new_dev = is_new_device_for_user(user, request)
                        login(request, user)
                        register_user_session(request, user, login_method=LoginHistory.METHOD_EMAIL, remember_me=remember_me)
                        record_login_event(request, user, attempted_email=identifier, method=LoginHistory.METHOD_EMAIL, status=LoginHistory.STATUS_SUCCESS)
                        if is_new_dev:
                            br, dv = parse_user_agent(request.META.get("HTTP_USER_AGENT", ""))
                            send_new_device_login_email(
                                user,
                                browser=br,
                                device=dv,
                                ip=ip_addr or "",
                                location=approximate_location(ip_addr),
                            )
                        messages.success(request, f"Welcome back, {user.first_name or user.username}!")
                        safe_next = _safe_next_url_for_role(request, user, next_url)
                        if safe_next:
                            return redirect(safe_next)
                        return _redirect_for_role(user)

                    # Failed authentication
                    fail_count, locked_now = record_failed_login(identifier, ip_addr)
                    br, dv = parse_user_agent(request.META.get("HTTP_USER_AGENT", ""))
                    if locked_now:
                        locked_minutes = 15
                        record_login_event(request, matched_user, attempted_email=identifier, method=LoginHistory.METHOD_EMAIL, status=LoginHistory.STATUS_LOCKED)
                        if matched_user:
                            send_suspicious_login_email(
                                matched_user,
                                reason="Your account was temporarily locked for 15 minutes after 5 consecutive failed login attempts.",
                                ip=ip_addr or "",
                                browser=br,
                                device=dv,
                            )
                        messages.error(
                            request,
                            "Too many failed login attempts. Your account is temporarily locked for 15 minutes.",
                        )
                    else:
                        record_login_event(request, matched_user, attempted_email=identifier, method=LoginHistory.METHOD_EMAIL, status=LoginHistory.STATUS_FAILED)
                        if fail_count >= CAPTCHA_AFTER_FAILURES:
                            show_captcha = True
                            messages.error(request, "Invalid email address or password. Please complete the security challenge below.")
                        else:
                            messages.error(request, "Invalid email address or password. Please try again.")

    if show_captcha:
        captcha_prompt = generate_math_captcha(request)

    resp = render(
        request,
        "accountapp/login.html",
        {
            "active_nav": "login",
            "form_email": form_email,
            "remember_checked": remember_checked,
            "show_captcha": show_captcha,
            "captcha_prompt": captcha_prompt,
            "locked_minutes": locked_minutes,
            "already_signed_in": request.user.is_authenticated,
            **_clerk_context(),
        },
    )
    add_never_cache_headers(resp)
    return resp


@never_cache
def signup_view(request):
    """Always render the Signup page on GET — never auto-redirect already-signed-in tabs."""
    from adminapp.models import CompanyVerificationRecord, DirectoryCompany
    from companyapp.models import CompanyProfile

    industry_choices = [c[0] for c in DirectoryCompany.INDUSTRY_CHOICES]
    form_data = {
        "full_name": "",
        "email": "",
        "role": UserProfile.ROLE_STUDENT,
        "company_name": "",
        "company_email": "",
        "contact_number": "",
        "website_url": "",
        "company_location": "",
        "city": "",
        "state": "",
        "industry": "",
        "description": "",
    }

    if request.method == "POST":
        full_name = request.POST.get("full_name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        confirm_password = request.POST.get("confirm_password", "")
        requested_role = request.POST.get("role", UserProfile.ROLE_STUDENT).strip().lower()
        accepted_terms = request.POST.get("terms") == "on"

        company_name = request.POST.get("company_name", "").strip()
        company_email = (request.POST.get("company_email", "").strip() or email).lower()
        contact_number = request.POST.get("contact_number", "").strip()
        website_url = request.POST.get("website_url", "").strip()
        company_location = request.POST.get("company_location", "").strip()
        city = request.POST.get("city", "").strip()
        state = request.POST.get("state", "").strip()
        industry = request.POST.get("industry", "").strip()
        description = request.POST.get("description", "").strip()
        company_logo = request.FILES.get("company_logo")

        form_data = {
            "full_name": full_name,
            "email": email,
            "role": requested_role if requested_role in UserProfile.PUBLIC_ALLOWED_ROLES else UserProfile.ROLE_STUDENT,
            "company_name": company_name,
            "company_email": company_email,
            "contact_number": contact_number,
            "website_url": website_url,
            "company_location": company_location,
            "city": city,
            "state": state,
            "industry": industry,
            "description": description,
        }

        error_msg = None
        if requested_role not in UserProfile.PUBLIC_ALLOWED_ROLES:
            error_msg = "Invalid account role selected. Please choose Student or Recruiter."
        elif not full_name or len(full_name) < 2:
            error_msg = "Please enter your full name."
        else:
            try:
                validate_email(email)
            except ValidationError:
                error_msg = "Please enter a valid email address."

        if not error_msg:
            if len(password) < 8:
                error_msg = "Password must be at least 8 characters long."
            elif password != confirm_password:
                error_msg = "Password and Confirm Password do not match."
            elif not accepted_terms:
                error_msg = "Please accept the Terms & Conditions to create your account."
            elif User.objects.filter(email__iexact=email).exists():
                error_msg = "An account with this email already exists. Please log in instead."

        # Additional strict validation for Company / Recruiter signups
        if not error_msg and requested_role == UserProfile.ROLE_RECRUITER:
            if not company_name:
                error_msg = "Company Name is mandatory for company registration."
            elif CompanyProfile.objects.filter(company_name__iexact=company_name).exists():
                error_msg = f"A company named '{company_name}' is already registered. Duplicate registrations are not allowed."
            else:
                try:
                    validate_email(company_email)
                except ValidationError:
                    error_msg = "Please enter a valid Company Email address."

            if not error_msg and CompanyProfile.objects.filter(company_email__iexact=company_email).exists():
                error_msg = "A company with this Company Email is already registered."

            if not error_msg and website_url:
                if not website_url.startswith(("http://", "https://")):
                    website_url = f"https://{website_url}"
                try:
                    URLValidator()(website_url)
                except ValidationError:
                    error_msg = "Please enter a valid Company Website URL (e.g., https://example.com)."

            if not error_msg and company_logo:
                allowed_exts = (".png", ".jpg", ".jpeg", ".webp", ".gif")
                if not company_logo.name.lower().endswith(allowed_exts):
                    error_msg = "Company Logo must be a PNG, JPG, JPEG, WEBP, or GIF image."
                elif company_logo.size > 3 * 1024 * 1024:
                    error_msg = "Company Logo must be smaller than 3 MB."

        if error_msg:
            messages.error(request, error_msg)
        else:
            parts = full_name.split(" ", 1)
            username = _generate_unique_username(email)
            with transaction.atomic():
                user = User.objects.create_user(
                    username=username,
                    email=email,
                    password=password,
                    first_name=parts[0],
                    last_name=parts[1] if len(parts) > 1 else "",
                )
                combined_location = company_location or ", ".join(p for p in (city, state) if p)
                UserProfile.objects.create(
                    user=user,
                    role=requested_role,
                    full_name=full_name,
                    phone=contact_number if requested_role == UserProfile.ROLE_RECRUITER else "",
                    location=combined_location if requested_role == UserProfile.ROLE_RECRUITER else "",
                    company_name=company_name if requested_role == UserProfile.ROLE_RECRUITER else "",
                    registration_method=UserProfile.METHOD_EMAIL,
                    is_google_account=False,
                    email_verified=False,
                    accepted_terms=True,
                    profile_completed=(requested_role == UserProfile.ROLE_RECRUITER),
                )
                if requested_role == UserProfile.ROLE_RECRUITER:
                    cp = CompanyProfile.objects.create(
                        user=user,
                        company_name=company_name,
                        company_email=company_email,
                        contact_number=contact_number,
                        website_url=website_url,
                        location=combined_location,
                        city=city,
                        state=state,
                        industry=industry,
                        description=description,
                        logo=company_logo if company_logo else None,
                        profile_completed=True,
                        is_active=True,
                    )
                    CompanyVerificationRecord.objects.create(
                        company_profile=cp,
                        status=CompanyVerificationRecord.STATUS_PENDING,
                        notes="Awaiting admin approval after company signup.",
                    )

            login(request, user)
            from .auth_tracking import record_login_event, record_registration_event
            from .models import LoginHistory
            from .security import register_user_session
            register_user_session(request, user, login_method=LoginHistory.METHOD_EMAIL, remember_me=False)
            record_registration_event(user, method=UserProfile.METHOD_EMAIL, verified=False)
            record_login_event(request, user, attempted_email=email, method=LoginHistory.METHOD_EMAIL, status=LoginHistory.STATUS_SUCCESS)
            from .email_service import send_otp_verification_email, send_welcome_email
            send_welcome_email(user, requested_role)
            send_otp_verification_email(user, enforce_cooldown=False)
            if requested_role == UserProfile.ROLE_RECRUITER:
                messages.success(
                    request,
                    f"Company '{company_name}' registered successfully! Your profile is pending Admin approval before appearing on the public Home Page.",
                )
                return redirect("companyapp:dashboard")
            messages.success(request, f"Account created! Welcome to IntelliCareer, {user.first_name or user.username}.")
            return _redirect_for_role(user)

    return render(
        request,
        "accountapp/signup.html",
        {
            "active_nav": "signup",
            "form_data": form_data,
            "industry_choices": industry_choices,
            **_clerk_context(),
        },
    )


PENDING_GOOGLE_SESSION_KEY = "pending_google_oauth"
PENDING_GOOGLE_TTL_SECONDS = 900  # 15 minutes


def _get_valid_pending_google(request):
    """Return verified pending Google OAuth identity dict from session, or None if missing/expired."""
    import time

    pending = request.session.get(PENDING_GOOGLE_SESSION_KEY)
    if not isinstance(pending, dict):
        return None
    sub = (pending.get("sub") or "").strip()
    email = (pending.get("email") or "").strip().lower()
    verified = bool(pending.get("email_verified"))
    created_at = pending.get("created_at") or 0
    if not sub or not email or not verified:
        request.session.pop(PENDING_GOOGLE_SESSION_KEY, None)
        return None
    try:
        age = int(time.time()) - int(created_at)
    except (TypeError, ValueError):
        age = PENDING_GOOGLE_TTL_SECONDS + 1
    if age < 0 or age > PENDING_GOOGLE_TTL_SECONDS:
        request.session.pop(PENDING_GOOGLE_SESSION_KEY, None)
        return None
    return pending


def _verify_google_id_token_claims(id_token: str, expected_aud: str, expected_nonce: str) -> tuple[bool, str]:
    """Validate iss, aud, and nonce claims on an id_token received over TLS from Google's token endpoint."""
    import base64
    import hmac
    import json

    if not id_token:
        return True, ""
    try:
        parts = id_token.split(".")
        if len(parts) != 3:
            return False, "Malformed Google ID token."
        payload_b64 = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload_b64.encode("ascii")).decode("utf-8"))
    except Exception:
        return False, "Invalid Google ID token payload."

    iss = (claims.get("iss") or "").strip()
    if iss not in ("https://accounts.google.com", "accounts.google.com"):
        return False, "Invalid Google token issuer."
    aud = claims.get("aud")
    if expected_aud and aud != expected_aud:
        return False, "Google token audience mismatch."
    if expected_nonce:
        token_nonce = (claims.get("nonce") or "").strip()
        if not token_nonce or not hmac.compare_digest(expected_nonce, token_nonce):
            return False, "Invalid OAuth nonce. Please try signing in with Google again."
    return True, ""


def google_oauth_view(request):
    """Initiate Google OAuth 2.0 Authorization Code flow with cryptographic state and nonce checks.

    Never accepts or trusts a client-supplied role parameter. New users always
    select their role on a dedicated server-verified page after authentication.
    """
    import secrets
    from urllib.parse import urlencode

    client_id = getattr(settings, "GOOGLE_CLIENT_ID", "")
    client_secret = getattr(settings, "GOOGLE_CLIENT_SECRET", "")
    redirect_uri = getattr(settings, "GOOGLE_REDIRECT_URI", "")

    if not client_id or not client_secret or not redirect_uri:
        messages.error(
            request,
            "Google Login is not configured yet. Add GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and "
            "GOOGLE_REDIRECT_URI to your environment variables (.env) to enable Google OAuth 2.0.",
        )
        return redirect("accountapp:login")

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    request.session["google_oauth_state"] = state
    request.session["google_oauth_nonce"] = nonce
    # Clear any stale pending identity before starting a fresh OAuth attempt
    request.session.pop(PENDING_GOOGLE_SESSION_KEY, None)
    request.session.pop("google_oauth_role", None)

    next_url = request.GET.get("next", "").strip()
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        request.session["google_oauth_next"] = next_url
    else:
        request.session.pop("google_oauth_next", None)

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "access_type": "online",
        "prompt": "select_account",
    }
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}")


def google_oauth_callback_view(request):
    """Validate OAuth state/nonce, exchange code server-side, log in existing users, or start role selection."""
    import hmac
    import time
    import requests

    client_id = getattr(settings, "GOOGLE_CLIENT_ID", "")
    client_secret = getattr(settings, "GOOGLE_CLIENT_SECRET", "")
    redirect_uri = getattr(settings, "GOOGLE_REDIRECT_URI", "")

    if not client_id or not client_secret or not redirect_uri:
        messages.error(request, "Google OAuth 2.0 is not configured on this server.")
        return redirect("accountapp:login")

    oauth_err = request.GET.get("error", "").strip()
    if oauth_err:
        request.session.pop("google_oauth_state", None)
        request.session.pop("google_oauth_nonce", None)
        request.session.pop("google_oauth_next", None)
        if oauth_err == "access_denied":
            messages.info(request, "Google sign-in was cancelled. You can try again or log in with email and password.")
        else:
            messages.error(request, f"Google authentication failed ({oauth_err}). Please try again.")
        return redirect("accountapp:login")

    expected_state = request.session.pop("google_oauth_state", "")
    expected_nonce = request.session.pop("google_oauth_nonce", "")
    pending_next = request.session.pop("google_oauth_next", "")
    request.session.pop("google_oauth_role", None)
    received_state = request.GET.get("state", "")

    if not expected_state or not hmac.compare_digest(expected_state, received_state):
        messages.error(request, "Invalid OAuth state parameter. Please try signing in with Google again.")
        return redirect("accountapp:login")

    code = request.GET.get("code", "")
    if not code:
        messages.error(request, "Missing authorization code from Google.")
        return redirect("accountapp:login")

    try:
        token_resp = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=15,
        )
        token_data = token_resp.json()
        access_token = token_data.get("access_token")
        if not access_token:
            err_code = (token_data.get("error") or "").strip()
            if err_code == "invalid_client":
                messages.error(request, "Invalid Google OAuth credentials. Check GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env.")
            elif err_code == "redirect_uri_mismatch":
                messages.error(request, "Google OAuth redirect URI mismatch. Verify GOOGLE_REDIRECT_URI matches Google Cloud Console.")
            else:
                messages.error(request, "Could not complete Google token exchange. Please try again.")
            return redirect("accountapp:login")

        id_token = (token_data.get("id_token") or "").strip()
        ok_id, id_err = _verify_google_id_token_claims(id_token, client_id, expected_nonce)
        if not ok_id:
            messages.error(request, id_err)
            return redirect("accountapp:login")

        userinfo_resp = requests.get(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15,
        )
        info = userinfo_resp.json()
    except Exception:
        messages.error(request, "Unable to reach Google authentication servers right now.")
        return redirect("accountapp:login")

    from .auth_tracking import record_login_event, record_registration_event, upsert_google_social_account
    from .models import LoginHistory, SocialAccount

    email = (info.get("email") or "").strip().lower()
    google_sub = (info.get("sub") or "").strip()
    if not email or not info.get("email_verified") or not google_sub:
        record_login_event(request, None, attempted_email=email, method=LoginHistory.METHOD_GOOGLE, status=LoginHistory.STATUS_FAILED)
        messages.error(request, "Google account email is not verified.")
        return redirect("accountapp:login")

    picture_url = (info.get("picture") or "").strip()
    safe_picture = picture_url[:500] if picture_url.startswith("https://") else ""

    # 1. Identify existing user first by unique Google `sub`, then safely by verified email.
    #    Existing users keep their database role unchanged and NEVER see role selection again.
    social_match = SocialAccount.objects.select_related("user").filter(google_sub=google_sub).first()
    existing_user = social_match.user if social_match else User.objects.filter(email__iexact=email).first()
    if existing_user:
        if not existing_user.is_active:
            record_login_event(request, existing_user, attempted_email=email, method=LoginHistory.METHOD_GOOGLE, status=LoginHistory.STATUS_FAILED)
            messages.error(request, "This account is deactivated. Please contact support.")
            return redirect("accountapp:login")
        # Link/update SocialAccount without modifying role!
        upsert_google_social_account(existing_user, info)
        record_registration_event(existing_user, method=UserProfile.METHOD_GOOGLE, verified=True)
        from .auth_tracking import parse_user_agent
        from .email_service import send_new_device_login_email
        from .security import approximate_location, get_client_ip, is_new_device_for_user, register_user_session
        is_new_dev = is_new_device_for_user(existing_user, request)
        login(request, existing_user)
        register_user_session(request, existing_user, login_method=LoginHistory.METHOD_GOOGLE, remember_me=True)
        record_login_event(request, existing_user, attempted_email=email, method=LoginHistory.METHOD_GOOGLE, status=LoginHistory.STATUS_SUCCESS)
        if is_new_dev:
            br, dv = parse_user_agent(request.META.get("HTTP_USER_AGENT", ""))
            ip_addr = get_client_ip(request)
            send_new_device_login_email(existing_user, browser=br, device=dv, ip=ip_addr or "", location=approximate_location(ip_addr))
        if safe_picture:
            request.session["google_avatar_url"] = safe_picture
        request.session.pop(PENDING_GOOGLE_SESSION_KEY, None)
        messages.success(request, f"Signed in with Google as {existing_user.first_name or existing_user.username}.")
        safe_next = _safe_next_url_for_role(request, existing_user, pending_next)
        if safe_next:
            return redirect(safe_next)
        return _redirect_for_role(existing_user)

    # 2. NEW Google user: Do NOT create User/UserProfile yet!
    #    Store verified Google identity securely in server-side session and require explicit role selection.
    first_name = (info.get("given_name") or "").strip()[:150]
    last_name = (info.get("family_name") or "").strip()[:150]
    full_name = (info.get("name") or f"{first_name} {last_name}".strip() or email.split("@")[0]).strip()[:180]
    request.session[PENDING_GOOGLE_SESSION_KEY] = {
        "sub": google_sub,
        "email": email,
        "email_verified": True,
        "given_name": first_name,
        "family_name": last_name,
        "name": full_name,
        "picture": safe_picture,
        "next": pending_next,
        "created_at": int(time.time()),
    }
    request.session.modified = True
    return redirect("accountapp:google_select_role")


@never_cache
def google_oauth_cancel_view(request):
    """Clear pending Google OAuth registration state safely."""
    request.session.pop(PENDING_GOOGLE_SESSION_KEY, None)
    request.session.pop("google_oauth_state", None)
    request.session.pop("google_oauth_nonce", None)
    request.session.pop("google_oauth_next", None)
    messages.info(request, "Google registration cancelled. No account was created.")
    return redirect("accountapp:signup")


@never_cache
def google_select_role_view(request):
    """Step 2 for new Google users: explicitly choose Student or Company before account creation."""
    from .models import SocialAccount

    pending = _get_valid_pending_google(request)
    if not pending:
        messages.error(request, "Your Google verification session expired or is missing. Please continue with Google again.")
        return redirect("accountapp:signup")

    # Guard against race condition where account was already created in another tab
    if (
        SocialAccount.objects.filter(google_sub=pending["sub"]).exists()
        or User.objects.filter(email__iexact=pending["email"]).exists()
    ):
        request.session.pop(PENDING_GOOGLE_SESSION_KEY, None)
        messages.info(request, "An account with this Google identity already exists. Please sign in.")
        return redirect("accountapp:login")

    if request.method == "POST":
        selected = (request.POST.get("selected_role") or "").strip().lower()
        if selected == "student":
            return redirect("accountapp:google_register_student")
        if selected == "company":
            return redirect("accountapp:google_register_company")
        messages.error(request, "Please select either Student or Company to continue. Admin registration is not available publicly.")

    return render(
        request,
        "accountapp/google_role_select.html",
        {
            "active_nav": "signup",
            "google_profile": pending,
        },
    )


@never_cache
def google_register_student_view(request):
    """Complete Student registration for a new verified Google user (role strictly hardcoded server-side)."""
    from .auth_tracking import record_login_event, record_registration_event, upsert_google_social_account
    from .email_service import send_welcome_email
    from .models import LoginHistory, SocialAccount
    from studentapp.models import StudentDetails

    pending = _get_valid_pending_google(request)
    if not pending:
        messages.error(request, "Your Google verification session expired or is missing. Please continue with Google again.")
        return redirect("accountapp:signup")

    form_data = {
        "full_name": pending.get("name", ""),
        "phone": "",
        "college": "",
        "degree": "",
        "department": "",
        "graduation_year": "",
        "skills": "",
        "location": "",
    }

    if request.method == "POST":
        full_name = (request.POST.get("full_name") or pending.get("name") or "").strip()[:180]
        phone = (request.POST.get("phone") or "").strip()[:24]
        college = (request.POST.get("college") or "").strip()[:180]
        degree = (request.POST.get("degree") or "").strip()[:120]
        department = (request.POST.get("department") or "").strip()[:120]
        grad_year_raw = (request.POST.get("graduation_year") or "").strip()
        skills = (request.POST.get("skills") or "").strip()[:300]
        location = (request.POST.get("location") or "").strip()[:120]
        form_data = {
            "full_name": full_name,
            "phone": phone,
            "college": college,
            "degree": degree,
            "department": department,
            "graduation_year": grad_year_raw,
            "skills": skills,
            "location": location,
        }

        error_msg = ""
        passing_year = None
        if not full_name:
            error_msg = "Full Name is required."
        elif not phone:
            error_msg = "Mobile Number is required."
        elif not college:
            error_msg = "College / University is required."
        elif not degree:
            error_msg = "Course / Degree is required."
        elif not department:
            error_msg = "Department is required."
        elif not grad_year_raw:
            error_msg = "Graduation Year is required."
        else:
            try:
                passing_year = int(grad_year_raw)
                if passing_year < 1990 or passing_year > 2035:
                    error_msg = "Please enter a valid Graduation Year between 1990 and 2035."
            except ValueError:
                error_msg = "Graduation Year must be a 4-digit year (e.g., 2026)."
        if not error_msg and not skills:
            error_msg = "Please enter at least one skill."
        if not error_msg and not location:
            error_msg = "Location is required."

        if error_msg:
            messages.error(request, error_msg)
        else:
            email = pending["email"]
            google_sub = pending["sub"]
            picture_url = pending.get("picture", "")
            parts = full_name.split(" ", 1)
            first_name = parts[0][:150]
            last_name = (parts[1] if len(parts) > 1 else pending.get("family_name", ""))[:150]
            city = location.split(",")[0].strip()[:100]

            try:
                with transaction.atomic():
                    if (
                        SocialAccount.objects.select_for_update().filter(google_sub=google_sub).exists()
                        or User.objects.select_for_update().filter(email__iexact=email).exists()
                    ):
                        request.session.pop(PENDING_GOOGLE_SESSION_KEY, None)
                        messages.info(request, "An account with this Google email already exists. Please log in.")
                        return redirect("accountapp:login")

                    username = _generate_unique_username(email)
                    user = User.objects.create(
                        username=username,
                        email=email,
                        first_name=first_name,
                        last_name=last_name,
                        is_active=True,
                        is_staff=False,
                        is_superuser=False,
                    )
                    user.set_unusable_password()
                    user.save(update_fields=["password"])
                    UserProfile.objects.create(
                        user=user,
                        role=UserProfile.ROLE_STUDENT,
                        full_name=full_name,
                        phone=phone,
                        location=location,
                        college=college,
                        degree=degree,
                        skills=skills,
                        profile_picture_url=picture_url,
                        email_verified=True,
                        registration_method=UserProfile.METHOD_GOOGLE,
                        is_google_account=True,
                        accepted_terms=True,
                        profile_completed=True,
                    )
                    StudentDetails.objects.update_or_create(
                        user=user,
                        defaults={
                            "branch": department,
                            "passing_year": passing_year,
                            "city": city,
                            "address": location,
                        },
                    )
                    upsert_google_social_account(
                        user,
                        {**pending, "given_name": first_name, "family_name": last_name, "name": full_name},
                    )
                    record_registration_event(user, method=UserProfile.METHOD_GOOGLE, verified=True)
            except Exception:
                messages.error(request, "Could not complete your registration right now. Please try again.")
                return redirect("accountapp:google_register_student")

            pending_next = pending.get("next", "")
            request.session.pop(PENDING_GOOGLE_SESSION_KEY, None)
            from .security import register_user_session
            login(request, user)
            register_user_session(request, user, login_method=LoginHistory.METHOD_GOOGLE, remember_me=True)
            record_login_event(request, user, attempted_email=email, method=LoginHistory.METHOD_GOOGLE, status=LoginHistory.STATUS_SUCCESS)
            if picture_url:
                request.session["google_avatar_url"] = picture_url
            send_welcome_email(user, UserProfile.ROLE_STUDENT)
            messages.success(request, f"Welcome to IntelliCareer, {first_name}! Your student account is ready.")
            safe_next = _safe_next_url_for_role(request, user, pending_next)
            if safe_next:
                return redirect(safe_next)
            return redirect("studentapp:dashboard")

    return render(
        request,
        "accountapp/google_register_student.html",
        {
            "active_nav": "signup",
            "google_profile": pending,
            "form_data": form_data,
        },
    )


@never_cache
def google_register_company_view(request):
    """Complete Company registration for a new verified Google user (pending admin verification)."""
    from adminapp.models import CompanyVerificationRecord, DirectoryCompany
    from companyapp.models import CompanyProfile, CompanySettings
    from .auth_tracking import record_login_event, record_registration_event, upsert_google_social_account
    from .email_service import send_welcome_email
    from .models import LoginHistory, SocialAccount

    pending = _get_valid_pending_google(request)
    if not pending:
        messages.error(request, "Your Google verification session expired or is missing. Please continue with Google again.")
        return redirect("accountapp:signup")

    industry_choices = [c[0] for c in DirectoryCompany.INDUSTRY_CHOICES]
    size_choices = [c for c in CompanyProfile.SIZE_CHOICES if c[0]]

    form_data = {
        "company_name": "",
        "official_email": pending.get("email", ""),
        "phone": "",
        "recruiter_name": pending.get("name", ""),
        "website_url": "",
        "industry": "",
        "company_size": "",
        "address": "",
        "description": "",
    }

    if request.method == "POST":
        company_name = (request.POST.get("company_name") or "").strip()[:180]
        official_email = (request.POST.get("official_email") or "").strip().lower()[:254]
        phone = (request.POST.get("phone") or "").strip()[:24]
        recruiter_name = (request.POST.get("recruiter_name") or pending.get("name") or "").strip()[:180]
        website_url = (request.POST.get("website_url") or "").strip()
        industry = (request.POST.get("industry") or "").strip()[:120]
        company_size = (request.POST.get("company_size") or "").strip()[:24]
        address = (request.POST.get("address") or "").strip()[:255]
        description = (request.POST.get("description") or "").strip()
        company_logo = request.FILES.get("company_logo")

        form_data = {
            "company_name": company_name,
            "official_email": official_email,
            "phone": phone,
            "recruiter_name": recruiter_name,
            "website_url": website_url,
            "industry": industry,
            "company_size": company_size,
            "address": address,
            "description": description,
        }

        error_msg = ""
        if not company_name:
            error_msg = "Company Name is required."
        elif CompanyProfile.objects.filter(company_name__iexact=company_name).exists():
            error_msg = f"A company named '{company_name}' is already registered."
        elif not official_email:
            error_msg = "Official Email is required."
        else:
            try:
                validate_email(official_email)
            except ValidationError:
                error_msg = "Please enter a valid Official Email address."
        if not error_msg and CompanyProfile.objects.filter(company_email__iexact=official_email).exists():
            error_msg = "A company with this Official Email is already registered."
        if not error_msg and not phone:
            error_msg = "Mobile Number is required."
        if not error_msg and not recruiter_name:
            error_msg = "HR / Recruiter Name is required."
        if not error_msg and website_url:
            if not website_url.startswith(("http://", "https://")):
                website_url = f"https://{website_url}"
            try:
                URLValidator()(website_url)
            except ValidationError:
                error_msg = "Please enter a valid Company Website URL (e.g., https://example.com)."
        if not error_msg and not industry:
            error_msg = "Please select an Industry."
        if not error_msg and not company_size:
            error_msg = "Please select a Company Size."
        if not error_msg and not address:
            error_msg = "Company Address is required."
        if not error_msg and not description:
            error_msg = "Company Description is required."
        if not error_msg and company_logo:
            allowed_exts = (".png", ".jpg", ".jpeg", ".webp", ".gif")
            if not company_logo.name.lower().endswith(allowed_exts):
                error_msg = "Company Logo must be a PNG, JPG, JPEG, WEBP, or GIF image."
            elif company_logo.size > 3 * 1024 * 1024:
                error_msg = "Company Logo must be smaller than 3 MB."

        if error_msg:
            messages.error(request, error_msg)
        else:
            google_email = pending["email"]
            google_sub = pending["sub"]
            picture_url = pending.get("picture", "")
            parts = recruiter_name.split(" ", 1)
            first_name = parts[0][:150]
            last_name = (parts[1] if len(parts) > 1 else pending.get("family_name", ""))[:150]
            city = address.split(",")[-1].strip()[:100] if "," in address else address[:100]

            try:
                with transaction.atomic():
                    if (
                        SocialAccount.objects.select_for_update().filter(google_sub=google_sub).exists()
                        or User.objects.select_for_update().filter(email__iexact=google_email).exists()
                    ):
                        request.session.pop(PENDING_GOOGLE_SESSION_KEY, None)
                        messages.info(request, "An account with this Google email already exists. Please log in.")
                        return redirect("accountapp:login")

                    username = _generate_unique_username(google_email)
                    user = User.objects.create(
                        username=username,
                        email=google_email,
                        first_name=first_name,
                        last_name=last_name,
                        is_active=True,
                        is_staff=False,
                        is_superuser=False,
                    )
                    user.set_unusable_password()
                    user.save(update_fields=["password"])
                    UserProfile.objects.create(
                        user=user,
                        role=UserProfile.ROLE_RECRUITER,
                        full_name=recruiter_name,
                        company_name=company_name,
                        phone=phone,
                        location=address[:120],
                        profile_picture_url=picture_url,
                        email_verified=True,
                        registration_method=UserProfile.METHOD_GOOGLE,
                        is_google_account=True,
                        accepted_terms=True,
                        profile_completed=True,
                    )
                    cp = CompanyProfile.objects.create(
                        user=user,
                        company_name=company_name,
                        logo=company_logo,
                        company_email=official_email,
                        contact_number=phone,
                        website_url=website_url,
                        industry=industry,
                        company_size=company_size,
                        address=address,
                        location=address[:140],
                        city=city,
                        description=description,
                        profile_completed=True,
                        is_active=True,
                    )
                    CompanySettings.objects.get_or_create(user=user)
                    CompanyVerificationRecord.objects.create(
                        company_profile=cp,
                        status=CompanyVerificationRecord.STATUS_PENDING,
                    )
                    upsert_google_social_account(
                        user,
                        {**pending, "given_name": first_name, "family_name": last_name, "name": recruiter_name},
                    )
                    record_registration_event(user, method=UserProfile.METHOD_GOOGLE, verified=True)
            except Exception:
                messages.error(request, "Could not complete company registration right now. Please try again.")
                return redirect("accountapp:google_register_company")

            request.session.pop(PENDING_GOOGLE_SESSION_KEY, None)
            from .security import register_user_session
            login(request, user)
            register_user_session(request, user, login_method=LoginHistory.METHOD_GOOGLE, remember_me=True)
            record_login_event(request, user, attempted_email=google_email, method=LoginHistory.METHOD_GOOGLE, status=LoginHistory.STATUS_SUCCESS)
            if picture_url:
                request.session["google_avatar_url"] = picture_url
            send_welcome_email(user, UserProfile.ROLE_RECRUITER)
            messages.success(
                request,
                "Your company registration has been submitted successfully. Please wait for admin verification.",
            )
            return redirect("companyapp:dashboard")

    return render(
        request,
        "accountapp/google_register_company.html",
        {
            "active_nav": "signup",
            "google_profile": pending,
            "form_data": form_data,
            "industry_choices": industry_choices,
            "size_choices": size_choices,
        },
    )


def logout_view(request):
    from .security import deactivate_current_session
    deactivate_current_session(request, request.user)
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("accountapp:home")


# ---------------------------------------------------------------------------
# Advanced Security: Suspicious Login OTP, Forgot Password OTP, Sessions & Activity
# ---------------------------------------------------------------------------
@never_cache
def login_otp_verify_view(request):
    """Complete a flagged login after verifying a single-use 6-digit hashed email OTP."""
    import time
    from .auth_tracking import parse_user_agent, record_login_event
    from .email_service import send_new_device_login_email, verify_otp_code
    from .models import LoginHistory
    from .security import (
        PENDING_LOGIN_OTP_KEY,
        PENDING_LOGIN_OTP_TTL,
        approximate_location,
        get_client_ip,
        is_new_device_for_user,
        register_user_session,
    )

    pending = request.session.get(PENDING_LOGIN_OTP_KEY)
    if not isinstance(pending, dict) or (time.time() - int(pending.get("created_at") or 0)) > PENDING_LOGIN_OTP_TTL:
        request.session.pop(PENDING_LOGIN_OTP_KEY, None)
        messages.error(request, "Your login verification session expired. Please sign in again.")
        return redirect("accountapp:login")

    target_user = User.objects.filter(pk=pending.get("user_id"), is_active=True).first()
    if not target_user:
        request.session.pop(PENDING_LOGIN_OTP_KEY, None)
        return redirect("accountapp:login")

    if request.method == "POST":
        ok, msg = verify_otp_code(target_user, request.POST.get("otp_code", ""), purpose="suspicious_login")
        if ok:
            remember_me = bool(pending.get("remember_me"))
            next_url = pending.get("next", "")
            request.session.pop(PENDING_LOGIN_OTP_KEY, None)
            is_new_dev = is_new_device_for_user(target_user, request)
            login(request, target_user)
            register_user_session(request, target_user, login_method=LoginHistory.METHOD_OTP, remember_me=remember_me)
            record_login_event(request, target_user, attempted_email=target_user.email, method=LoginHistory.METHOD_OTP, status=LoginHistory.STATUS_SUCCESS)
            if is_new_dev:
                br, dv = parse_user_agent(request.META.get("HTTP_USER_AGENT", ""))
                ip_addr = get_client_ip(request)
                send_new_device_login_email(target_user, browser=br, device=dv, ip=ip_addr or "", location=approximate_location(ip_addr))
            messages.success(request, "Identity verified! Welcome back.")
            safe_next = _safe_next_url_for_role(request, target_user, next_url)
            if safe_next:
                return redirect(safe_next)
            return _redirect_for_role(target_user)
        messages.error(request, msg)

    masked_email = target_user.email
    if "@" in masked_email:
        local, domain = masked_email.split("@", 1)
        masked_email = f"{local[:2]}***@{domain}"
    return render(
        request,
        "accountapp/login_otp_verify.html",
        {"active_nav": "login", "masked_email": masked_email},
    )


@require_POST
def login_otp_resend_view(request):
    import time
    from .email_service import send_otp_verification_email
    from .security import PENDING_LOGIN_OTP_KEY, PENDING_LOGIN_OTP_TTL

    pending = request.session.get(PENDING_LOGIN_OTP_KEY)
    if not isinstance(pending, dict) or (time.time() - int(pending.get("created_at") or 0)) > PENDING_LOGIN_OTP_TTL:
        request.session.pop(PENDING_LOGIN_OTP_KEY, None)
        messages.error(request, "Your login verification session expired. Please sign in again.")
        return redirect("accountapp:login")

    target_user = User.objects.filter(pk=pending.get("user_id"), is_active=True).first()
    if not target_user:
        return redirect("accountapp:login")
    ok, msg = send_otp_verification_email(
        target_user,
        purpose="suspicious_login",
        enforce_cooldown=True,
        subject="IntelliCareer Suspicious Login Verification Code",
    )
    if ok:
        messages.success(request, msg)
    else:
        messages.error(request, msg)
    return redirect("accountapp:login_otp_verify")


@never_cache
def forgot_password_otp_view(request):
    """Reset password via 6-digit hashed Email OTP (complements Django's reset-link flow)."""
    from django.contrib.auth.password_validation import validate_password
    from .auth_tracking import parse_user_agent
    from .email_service import send_otp_verification_email, send_password_changed_email, verify_otp_code
    from .security import get_client_ip

    step = request.session.get("ic_fp_otp_step", "request")
    fp_email = request.session.get("ic_fp_otp_email", "")

    if request.method == "POST":
        action = request.POST.get("action", "request")
        if action == "cancel":
            request.session.pop("ic_fp_otp_step", None)
            request.session.pop("ic_fp_otp_email", None)
            return redirect("accountapp:login")

        if action == "request":
            email = (request.POST.get("email") or "").strip().lower()
            try:
                validate_email(email)
            except ValidationError:
                messages.error(request, "Please enter a valid email address.")
                return render(request, "accountapp/forgot_password_otp.html", {"active_nav": "login", "step": "request", "fp_email": email})
            target = User.objects.filter(email__iexact=email, is_active=True).first()
            if target:
                send_otp_verification_email(
                    target,
                    purpose="password_reset",
                    enforce_cooldown=True,
                    subject="IntelliCareer Password Reset Verification Code",
                )
            # Avoid email enumeration: always show generic success and move to verify step
            request.session["ic_fp_otp_step"] = "reset"
            request.session["ic_fp_otp_email"] = email
            messages.info(request, "If an active account matches that email, a 6-digit reset code has been sent.")
            return redirect("accountapp:forgot_password_otp")

        if action == "resend" and fp_email:
            target = User.objects.filter(email__iexact=fp_email, is_active=True).first()
            if target:
                ok, msg = send_otp_verification_email(
                    target,
                    purpose="password_reset",
                    enforce_cooldown=True,
                    subject="IntelliCareer Password Reset Verification Code",
                )
                if not ok:
                    messages.error(request, msg)
                else:
                    messages.success(request, msg)
            else:
                messages.info(request, "If an active account matches that email, a new code has been sent.")
            return redirect("accountapp:forgot_password_otp")

        if action == "reset":
            otp_code = (request.POST.get("otp_code") or "").strip()
            new_pw = request.POST.get("new_password", "")
            confirm_pw = request.POST.get("confirm_password", "")
            target = User.objects.filter(email__iexact=fp_email, is_active=True).first()
            if new_pw != confirm_pw:
                messages.error(request, "Passwords do not match.")
            elif not target:
                messages.error(request, "Invalid or expired verification code.")
            else:
                ok, msg = verify_otp_code(target, otp_code, purpose="password_reset")
                if not ok:
                    messages.error(request, msg)
                else:
                    try:
                        validate_password(new_pw, user=target)
                    except ValidationError as exc:
                        messages.error(request, " ".join(exc.messages))
                    else:
                        target.set_password(new_pw)
                        target.save(update_fields=["password"])
                        br, dv = parse_user_agent(request.META.get("HTTP_USER_AGENT", ""))
                        send_password_changed_email(target, browser=br, device=dv, ip=get_client_ip(request) or "")
                        request.session.pop("ic_fp_otp_step", None)
                        request.session.pop("ic_fp_otp_email", None)
                        messages.success(request, "Your password has been reset successfully! Please log in.")
                        return redirect("accountapp:login")

    return render(
        request,
        "accountapp/forgot_password_otp.html",
        {"active_nav": "login", "step": step, "fp_email": fp_email},
    )


@login_required
@never_cache
def security_center_view(request):
    """Unified Account Security, Active Sessions, and Login Activity Dashboard."""
    from .models import LoginHistory, UserSession
    from .security import hash_session_key

    current_hash = hash_session_key(request.session.session_key or "")
    sessions = list(UserSession.objects.filter(user=request.user, is_active=True).order_by("-last_active_at"))
    for s in sessions:
        s.is_current = (s.session_key_hash == current_hash)

    history = LoginHistory.objects.filter(user=request.user).order_by("-created_at")[:50]
    profile = _get_or_create_profile(request.user)
    if profile.role == UserProfile.ROLE_ADMIN or request.user.is_staff or request.user.is_superuser:
        back_url = reverse("adminapp:dashboard")
        back_label = "Back to Admin Dashboard"
    elif profile.role == UserProfile.ROLE_RECRUITER:
        back_url = reverse("companyapp:settings")
        back_label = "Back to Company Settings"
    else:
        back_url = reverse("studentapp:settings")
        back_label = "Back to Student Settings"

    return render(
        request,
        "accountapp/security_center.html",
        {
            "active_nav": "dashboard",
            "sessions": sessions,
            "login_history": history,
            "back_url": back_url,
            "back_label": back_label,
            "profile": profile,
        },
    )


@login_required
@require_POST
def terminate_session_view(request, session_id: int):
    from .security import hash_session_key, terminate_user_session

    current_hash = hash_session_key(request.session.session_key or "")
    from .models import UserSession
    target = UserSession.objects.filter(pk=session_id, user=request.user).first()
    is_current = bool(target and target.session_key_hash == current_hash)
    ok = terminate_user_session(request.user, session_id)
    if not ok:
        messages.error(request, "Session not found or already ended.")
        return redirect("accountapp:security_center")
    if is_current:
        logout(request)
        messages.info(request, "Your current session was terminated. Please sign in again.")
        return redirect("accountapp:login")
    messages.success(request, "Selected session has been terminated securely.")
    return redirect("accountapp:security_center")


@login_required
@require_POST
def logout_all_devices_view(request):
    from .auth_tracking import parse_user_agent, record_login_event
    from .email_service import send_logout_all_email
    from .models import LoginHistory
    from .security import get_client_ip, logout_all_user_sessions

    user = request.user
    br, dv = parse_user_agent(request.META.get("HTTP_USER_AGENT", ""))
    ip_addr = get_client_ip(request) or ""
    ended = logout_all_user_sessions(user)
    record_login_event(request, user, attempted_email=user.email, method=LoginHistory.METHOD_EMAIL, status=LoginHistory.STATUS_LOGOUT)
    send_logout_all_email(user, sessions_ended=ended, browser=br, device=dv, ip=ip_addr)
    logout(request)
    messages.success(request, f"Logged out from all devices ({ended} session(s) ended).")
    return redirect("accountapp:login")


@never_cache
def session_status_view(request):
    """Lightweight JSON endpoint powering the session-expiry warning modal."""
    from django.http import JsonResponse
    from .security import SESSION_WARNING_WINDOW_SECONDS, get_session_remaining_seconds

    if not request.user.is_authenticated:
        return JsonResponse({"authenticated": False, "expires_in_seconds": 0, "warn_seconds": SESSION_WARNING_WINDOW_SECONDS})
    remaining, remembered = get_session_remaining_seconds(request)
    return JsonResponse({
        "authenticated": True,
        "expires_in_seconds": remaining,
        "warn_seconds": SESSION_WARNING_WINDOW_SECONDS,
        "remembered": remembered,
    })


@login_required
@require_POST
def session_extend_view(request):
    """Extend the active session when the user clicks 'Continue Session'."""
    import time
    from datetime import timedelta
    from django.http import JsonResponse
    from django.utils import timezone
    from .models import UserSession
    from .security import (
        REMEMBER_ME_SECONDS,
        SESSION_IDLE_TIMEOUT_SECONDS,
        SESSION_LAST_ACTIVITY_KEY,
        SESSION_REMEMBERED_KEY,
        hash_session_key,
    )

    now_ts = int(time.time())
    remembered = bool(request.session.get(SESSION_REMEMBERED_KEY, False))
    ttl = REMEMBER_ME_SECONDS if remembered else SESSION_IDLE_TIMEOUT_SECONDS
    request.session[SESSION_LAST_ACTIVITY_KEY] = now_ts
    request.session.set_expiry(REMEMBER_ME_SECONDS if remembered else 0)
    if request.session.session_key:
        UserSession.objects.filter(session_key_hash=hash_session_key(request.session.session_key), is_active=True).update(
            last_active_at=timezone.now(),
            expires_at=timezone.now() + timedelta(seconds=ttl),
        )
    return JsonResponse({"ok": True, "expires_in_seconds": ttl})


@login_required
@never_cache
def verify_email_view(request):
    """Verify user email address using a hashed, single-use, expiring 6-digit OTP."""
    from .email_service import verify_otp_code

    if request.method == "POST":
        ok, msg = verify_otp_code(request.user, request.POST.get("otp_code", ""))
        if ok:
            request.session["email_otp_verified_uid"] = request.user.id
            from .auth_tracking import record_registration_event
            profile = _get_or_create_profile(request.user)
            profile.email_verified = True
            profile.save(update_fields=["email_verified", "updated_at"])
            record_registration_event(request.user, method=profile.registration_method, verified=True)
            messages.success(request, msg)
            return _redirect_for_role(request.user)
        messages.error(request, msg)

    return render(request, "accountapp/verify_email.html", {"active_nav": "dashboard"})


@login_required
@require_POST
def resend_otp_view(request):
    """Resend email OTP with a 60-second cooldown."""
    from .email_service import send_otp_verification_email

    ok, msg = send_otp_verification_email(request.user, enforce_cooldown=True)
    if ok:
        messages.success(request, msg)
    else:
        messages.error(request, msg)
    return redirect("accountapp:verify_email")


@login_required
def dashboard_redirect_view(request):
    return _redirect_for_role(request.user)


@login_required
def complete_profile_view(request):
    profile = _get_or_create_profile(request.user)
    if profile.role != UserProfile.ROLE_STUDENT:
        return _redirect_for_role(request.user)

    if request.method == "POST":
        headline = request.POST.get("headline", "").strip()
        college = request.POST.get("college", "").strip()
        degree = request.POST.get("degree", "").strip()
        skills = request.POST.get("skills", "").strip()
        location = request.POST.get("location", "").strip()
        phone = request.POST.get("phone", "").strip()

        if not college or not degree or not skills:
            messages.error(request, "Please fill in your College, Degree, and Key Skills to complete your profile.")
        else:
            profile.headline = headline
            profile.college = college
            profile.degree = degree
            profile.skills = skills
            profile.location = location
            profile.phone = phone
            profile.profile_completed = True
            profile.save()
            messages.success(request, "Profile completed! Welcome to your Student Dashboard.")
            return redirect("accountapp:student_dashboard")

    return render(
        request,
        "accountapp/complete_profile.html",
        {"active_nav": "dashboard", "profile": profile},
    )


@login_required
def student_dashboard_view(request):
    profile = _get_or_create_profile(request.user)
    if profile.role != UserProfile.ROLE_STUDENT:
        messages.error(request, "That dashboard is reserved for Student accounts.")
        return _redirect_for_role(request.user)
    return redirect("studentapp:dashboard")


@login_required
def recruiter_dashboard_view(request):
    profile = _get_or_create_profile(request.user)
    if profile.role != UserProfile.ROLE_RECRUITER:
        messages.error(request, "That dashboard is reserved for Company / Recruiter accounts.")
        return _redirect_for_role(request.user)
    return redirect("companyapp:dashboard")


@login_required
def admin_dashboard_view(request):
    profile = _get_or_create_profile(request.user)
    if profile.role != UserProfile.ROLE_ADMIN:
        messages.error(request, "Access denied: Admin privileges are required.")
        return _redirect_for_role(request.user)
    return redirect("adminapp:dashboard")
