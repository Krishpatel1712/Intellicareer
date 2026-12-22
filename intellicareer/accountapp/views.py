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


def _clerk_context() -> dict:
    pub_key = getattr(settings, "CLERK_PUBLISHABLE_KEY", "")
    sec_key = getattr(settings, "CLERK_SECRET_KEY", "")
    return {
        "clerk_configured": bool(pub_key and sec_key),
        "clerk_publishable_key": pub_key if (pub_key and sec_key) else "",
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


def _query_opportunities(opp_type: str, query: str, location: str, category: str, work_mode: str):
    qs = Opportunity.objects.filter(is_active=True, opportunity_type=opp_type).select_related("category")
    q = query.strip()
    loc = location.strip()
    cat = category.strip()
    wm = work_mode.strip()

    if q:
        qs = qs.filter(
            Q(title__icontains=q)
            | Q(company__icontains=q)
            | Q(description__icontains=q)
            | Q(skills__icontains=q)
        )
    if loc:
        qs = qs.filter(Q(location__icontains=loc) | Q(work_mode__icontains=loc))
    if cat:
        qs = qs.filter(category__slug=cat)
    if wm:
        qs = qs.filter(work_mode__iexact=wm)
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
    """Render the IntelliCareer Home Page (index.html) using live DB records."""
    from adminapp.models import DirectoryCompany

    categories = JobCategory.objects.all()
    featured_jobs = Opportunity.objects.filter(
        is_active=True, opportunity_type=Opportunity.TYPE_JOB, is_featured=True
    )[:4]
    if not featured_jobs:
        featured_jobs = Opportunity.objects.filter(
            is_active=True, opportunity_type=Opportunity.TYPE_JOB
        )[:4]
    internships = Opportunity.objects.filter(
        is_active=True, opportunity_type=Opportunity.TYPE_INTERNSHIP
    )[:4]
    featured_companies, company_filters = _featured_companies_queryset(request)
    directory_count = DirectoryCompany.objects.filter(is_approved=True, is_active=True).count()

    return render(
        request,
        "accountapp/index.html",
        {
            "active_nav": "home",
            "categories": categories,
            "featured_jobs": featured_jobs,
            "internships": internships,
            "featured_companies": featured_companies,
            "directory_count": directory_count,
            "steps": HOW_IT_WORKS_STEPS,
            "features": WHY_CHOOSE_FEATURES,
            "guidance_cards": CAREER_GUIDANCE_CARDS,
            "saved_ids": _saved_ids_for_user(request.user),
            **company_filters,
        },
    )


def company_public_detail_view(request, company_id: int):
    """Public profile page for an approved and active registered company."""
    from companyapp.models import CompanyProfile
    from adminapp.models import CompanyVerificationRecord

    company = get_object_or_404(
        CompanyProfile.objects.select_related("user", "verification_record"),
        pk=company_id,
        is_active=True,
        user__is_active=True,
        verification_record__status=CompanyVerificationRecord.STATUS_APPROVED,
    )
    jobs = Opportunity.objects.filter(
        posted_by=company.user,
        opportunity_type=Opportunity.TYPE_JOB,
        is_active=True,
        listing_status=Opportunity.STATUS_ACTIVE,
    ).order_by("-created_at")
    internships = Opportunity.objects.filter(
        posted_by=company.user,
        opportunity_type=Opportunity.TYPE_INTERNSHIP,
        is_active=True,
        listing_status=Opportunity.STATUS_ACTIVE,
    ).order_by("-created_at")
    return render(
        request,
        "accountapp/company_detail.html",
        {
            "active_nav": "jobs",
            "company": company,
            "jobs": jobs,
            "internships": internships,
        },
    )


def ahmedabad_directory_public_view(request):
    """Public curated directory of verified Ahmedabad IT companies."""
    from adminapp.models import DirectoryCompany

    qs = DirectoryCompany.objects.filter(is_approved=True, is_active=True)
    q = request.GET.get("q", "").strip()
    industry = request.GET.get("industry", "").strip()
    has_jobs = request.GET.get("has_jobs", "").strip()
    has_internships = request.GET.get("has_internships", "").strip()

    if q:
        qs = qs.filter(Q(company_name__icontains=q) | Q(location__icontains=q) | Q(description__icontains=q))
    if industry:
        qs = qs.filter(industry__iexact=industry)
    if has_jobs == "1":
        qs = qs.filter(has_jobs=True)
    if has_internships == "1":
        qs = qs.filter(has_internships=True)

    return render(
        request,
        "accountapp/ahmedabad_directory.html",
        {
            "active_nav": "jobs",
            "companies": qs,
            "industries": [c[0] for c in DirectoryCompany.INDUSTRY_CHOICES if c[0] != "Other"],
            "q": q,
            "selected_industry": industry,
            "has_jobs": has_jobs,
            "has_internships": has_internships,
        },
    )


def jobs_view(request):
    query = request.GET.get("q", "")
    location = request.GET.get("location", "")
    category = request.GET.get("category", "")
    work_mode = request.GET.get("mode", "")

    jobs = _query_opportunities(Opportunity.TYPE_JOB, query, location, category, work_mode)
    return render(
        request,
        "accountapp/jobs.html",
        {
            "active_nav": "jobs",
            "jobs": jobs,
            "total_count": jobs.count(),
            "categories": JobCategory.objects.all(),
            "query": query,
            "location": location,
            "selected_category": category,
            "selected_mode": work_mode,
            "saved_ids": _saved_ids_for_user(request.user),
        },
    )


def internships_view(request):
    query = request.GET.get("q", "")
    location = request.GET.get("location", "")
    category = request.GET.get("category", "")
    work_mode = request.GET.get("mode", "")

    internships = _query_opportunities(Opportunity.TYPE_INTERNSHIP, query, location, category, work_mode)
    return render(
        request,
        "accountapp/internships.html",
        {
            "active_nav": "internships",
            "internships": internships,
            "total_count": internships.count(),
            "categories": JobCategory.objects.all(),
            "query": query,
            "location": location,
            "selected_category": category,
            "selected_mode": work_mode,
            "saved_ids": _saved_ids_for_user(request.user),
        },
    )


def _handle_opportunity_detail(request, slug: str, opp_type: str):
    opportunity = get_object_or_404(
        Opportunity.objects.select_related("category"),
        slug=slug,
        opportunity_type=opp_type,
        is_active=True,
    )
    user_role = "anonymous"
    if request.user.is_authenticated:
        profile = _get_or_create_profile(request.user)
        user_role = profile.role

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

        full_name = request.POST.get("full_name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        note = request.POST.get("note", "").strip()

        if already_applied:
            messages.info(request, f"You have already applied for {opportunity.title}.")
        elif not full_name or len(full_name) < 2:
            messages.error(request, "Please enter your full name.")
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
                    note=note,
                )
                from .email_service import (
                    send_application_confirmation_email,
                    send_new_application_company_email,
                )
                send_application_confirmation_email(app_obj)
                send_new_application_company_email(app_obj)
                applied = True
                already_applied = True
                messages.success(
                    request,
                    f"Application submitted for {opportunity.title} and saved to the database!",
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
            "kind": opp_type,
            "applied": applied,
            "already_applied": already_applied,
            "can_apply": is_student,
            "user_role": user_role,
            "is_saved": is_saved,
            "related": related,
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
    return render(
        request,
        "accountapp/career_guidance.html",
        {
            "active_nav": "guidance",
            "guidance_cards": CAREER_GUIDANCE_CARDS,
            "categories": JobCategory.objects.all(),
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
    """Always render the Login page on GET — never auto-redirect already-signed-in tabs."""
    form_email = ""
    if request.method == "POST":
        identifier = request.POST.get("email", "").strip()
        form_email = identifier
        password = request.POST.get("password", "")
        remember_me = request.POST.get("remember_me") == "on"

        if not identifier or not password:
            messages.error(request, "Please enter both your email address and password.")
        else:
            username_to_auth = identifier
            matched_user = User.objects.filter(email__iexact=identifier).first()
            if matched_user:
                username_to_auth = matched_user.username

            user = authenticate(request, username=username_to_auth, password=password)
            if user is not None:
                login(request, user)
                request.session.set_expiry(14 * 24 * 60 * 60 if remember_me else 0)
                messages.success(request, f"Welcome back, {user.first_name or user.username}!")
                next_url = request.GET.get("next") or request.POST.get("next")
                safe_next = _safe_next_url_for_role(request, user, next_url)
                if safe_next:
                    return redirect(safe_next)
                return _redirect_for_role(user)
            messages.error(request, "Invalid email address or password. Please try again.")

    resp = render(
        request,
        "accountapp/login.html",
        {
            "active_nav": "login",
            "form_email": form_email,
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
                    phone=contact_number if requested_role == UserProfile.ROLE_RECRUITER else "",
                    location=combined_location if requested_role == UserProfile.ROLE_RECRUITER else "",
                    company_name=company_name if requested_role == UserProfile.ROLE_RECRUITER else "",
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


def google_oauth_view(request):
    """Initiate Google OAuth 2.0 Authorization Code flow with cryptographic state check."""
    import secrets
    from urllib.parse import urlencode

    client_id = getattr(settings, "GOOGLE_CLIENT_ID", "")
    client_secret = getattr(settings, "GOOGLE_CLIENT_SECRET", "")
    redirect_uri = getattr(settings, "GOOGLE_REDIRECT_URI", "")

    if not client_id or not client_secret:
        messages.info(
            request,
            "Google Login is not configured yet. Add GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and "
            "GOOGLE_REDIRECT_URI to your local .env file to enable Google OAuth 2.0.",
        )
        return redirect("accountapp:login")

    requested_role = request.GET.get("role", UserProfile.ROLE_STUDENT).strip().lower()
    if requested_role not in UserProfile.PUBLIC_ALLOWED_ROLES:
        requested_role = UserProfile.ROLE_STUDENT

    state = secrets.token_urlsafe(32)
    request.session["google_oauth_state"] = state
    request.session["google_oauth_role"] = requested_role

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}")


def google_oauth_callback_view(request):
    """Validate OAuth state, exchange authorization code server-side, and link/create user safely."""
    import hmac
    import requests

    client_id = getattr(settings, "GOOGLE_CLIENT_ID", "")
    client_secret = getattr(settings, "GOOGLE_CLIENT_SECRET", "")
    redirect_uri = getattr(settings, "GOOGLE_REDIRECT_URI", "")

    if not client_id or not client_secret:
        messages.error(request, "Google OAuth 2.0 is not configured on this server.")
        return redirect("accountapp:login")

    if request.GET.get("error"):
        messages.error(request, "Google authentication was cancelled or denied.")
        return redirect("accountapp:login")

    expected_state = request.session.pop("google_oauth_state", "")
    received_state = request.GET.get("state", "")
    requested_role = request.session.pop("google_oauth_role", UserProfile.ROLE_STUDENT)
    if requested_role not in UserProfile.PUBLIC_ALLOWED_ROLES:
        requested_role = UserProfile.ROLE_STUDENT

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
            messages.error(request, "Could not complete Google token exchange.")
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

    email = (info.get("email") or "").strip().lower()
    if not email or not info.get("email_verified"):
        messages.error(request, "Google account email is not verified.")
        return redirect("accountapp:login")

    existing_user = User.objects.filter(email__iexact=email).first()
    if existing_user:
        if not existing_user.is_active:
            messages.error(request, "This account is deactivated. Please contact support.")
            return redirect("accountapp:login")
        user = existing_user
        login(request, user)
        messages.success(request, f"Signed in with Google as {user.first_name or user.username}.")
        return _redirect_for_role(user)

    # New user: NEVER grant Admin privileges via Google OAuth
    username = _generate_unique_username(email)
    first_name = (info.get("given_name") or info.get("name") or username)[:150]
    last_name = (info.get("family_name") or "")[:150]
    with transaction.atomic():
        user = User.objects.create(
            username=username,
            email=email,
            first_name=first_name,
            last_name=last_name,
            is_active=True,
        )
        user.set_unusable_password()
        user.save(update_fields=["password"])
        UserProfile.objects.create(
            user=user,
            role=requested_role,
            accepted_terms=True,
            profile_completed=False,
        )
    login(request, user)
    from .email_service import send_welcome_email
    send_welcome_email(user, requested_role)
    messages.success(request, f"Welcome to IntelliCareer, {user.first_name or user.username}! Please complete your profile.")
    return _redirect_for_role(user)


def logout_view(request):
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("accountapp:home")


@login_required
@never_cache
def verify_email_view(request):
    """Verify user email address using a hashed, single-use, expiring 6-digit OTP."""
    from .email_service import verify_otp_code

    if request.method == "POST":
        ok, msg = verify_otp_code(request.user, request.POST.get("otp_code", ""))
        if ok:
            request.session["email_otp_verified_uid"] = request.user.id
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
