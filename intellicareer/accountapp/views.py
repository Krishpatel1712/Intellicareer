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
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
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
        return redirect("accountapp:admin_dashboard")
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
def home_view(request):
    """Render the 9-section IntelliCareer Home Page (index.html) using live DB records."""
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

    return render(
        request,
        "accountapp/index.html",
        {
            "active_nav": "home",
            "categories": categories,
            "featured_jobs": featured_jobs,
            "internships": internships,
            "steps": HOW_IT_WORKS_STEPS,
            "features": WHY_CHOOSE_FEATURES,
            "guidance_cards": CAREER_GUIDANCE_CARDS,
            "saved_ids": _saved_ids_for_user(request.user),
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
    already_applied = (
        request.user.is_authenticated
        and Application.objects.filter(opportunity=opportunity, applicant=request.user).exists()
    )
    applied = already_applied

    if request.method == "POST":
        full_name = request.POST.get("full_name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        note = request.POST.get("note", "").strip()

        if already_applied:
            messages.info(request, f"You have already applied for {opportunity.title}.")
        elif not full_name or len(full_name) < 2:
            messages.error(request, "Please enter your full name.")
        elif not email or "@" not in email or "." not in email.split("@")[-1]:
            messages.error(request, "Please enter a valid email address.")
        else:
            Application.objects.create(
                opportunity=opportunity,
                applicant=request.user if request.user.is_authenticated else None,
                full_name=full_name,
                email=email,
                note=note,
            )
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
            "is_saved": is_saved,
            "related": related,
        },
    )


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
    """Persist Contact Us submissions into ContactMessage table."""
    sent = False
    form_data = {"name": "", "email": "", "subject": "General Inquiry", "message": ""}
    if request.user.is_authenticated:
        form_data["name"] = request.user.get_full_name() or request.user.username
        form_data["email"] = request.user.email

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        subject = request.POST.get("subject", "General Inquiry").strip() or "General Inquiry"
        message_text = request.POST.get("message", "").strip()
        form_data = {"name": name, "email": email, "subject": subject, "message": message_text}

        if not name or "@" not in email or "." not in email.split("@")[-1]:
            messages.error(request, "Please provide your name and a valid email address.")
        elif len(message_text) < 10:
            messages.error(request, "Please enter a message of at least 10 characters.")
        else:
            ContactMessage.objects.create(
                user=request.user if request.user.is_authenticated else None,
                name=name,
                email=email,
                subject=subject,
                message=message_text,
            )
            sent = True
            form_data["message"] = ""
            messages.success(request, "Thank you for reaching out! Your message has been saved and received.")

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
@never_cache
def login_view(request):
    if request.user.is_authenticated:
        return _redirect_for_role(request.user)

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
                if next_url and next_url.startswith("/"):
                    return redirect(next_url)
                return _redirect_for_role(user)
            messages.error(request, "Invalid email address or password. Please try again.")

    return render(
        request,
        "accountapp/login.html",
        {"active_nav": "login", "form_email": form_email, **_clerk_context()},
    )


@never_cache
def signup_view(request):
    if request.user.is_authenticated:
        return _redirect_for_role(request.user)

    form_data = {"full_name": "", "email": "", "role": UserProfile.ROLE_STUDENT}

    if request.method == "POST":
        full_name = request.POST.get("full_name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        confirm_password = request.POST.get("confirm_password", "")
        requested_role = request.POST.get("role", UserProfile.ROLE_STUDENT).strip().lower()
        accepted_terms = request.POST.get("terms") == "on"

        form_data = {
            "full_name": full_name,
            "email": email,
            "role": requested_role if requested_role in UserProfile.PUBLIC_ALLOWED_ROLES else UserProfile.ROLE_STUDENT,
        }

        if requested_role not in UserProfile.PUBLIC_ALLOWED_ROLES:
            messages.error(request, "Invalid account role selected. Please choose Student or Recruiter.")
        elif not full_name or len(full_name) < 2:
            messages.error(request, "Please enter your full name.")
        elif not email or "@" not in email or "." not in email.split("@")[-1]:
            messages.error(request, "Please enter a valid email address.")
        elif len(password) < 8:
            messages.error(request, "Password must be at least 8 characters long.")
        elif password != confirm_password:
            messages.error(request, "Password and Confirm Password do not match.")
        elif not accepted_terms:
            messages.error(request, "Please accept the Terms & Conditions to create your account.")
        elif User.objects.filter(email__iexact=email).exists():
            messages.error(request, "An account with this email already exists. Please log in instead.")
        else:
            parts = full_name.split(" ", 1)
            username = _generate_unique_username(email)
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=parts[0],
                last_name=parts[1] if len(parts) > 1 else "",
            )
            UserProfile.objects.create(
                user=user,
                role=requested_role,
                accepted_terms=True,
                profile_completed=(requested_role == UserProfile.ROLE_RECRUITER),
            )
            login(request, user)
            messages.success(request, f"Account created! Welcome to IntelliCareer, {user.first_name or user.username}.")
            return _redirect_for_role(user)

    return render(
        request,
        "accountapp/signup.html",
        {"active_nav": "signup", "form_data": form_data, **_clerk_context()},
    )


def google_oauth_view(request):
    ctx = _clerk_context()
    if not ctx["clerk_configured"]:
        messages.info(
            request,
            "Google OAuth via Clerk is not configured yet in this Django project. "
            "Set CLERK_PUBLISHABLE_KEY and CLERK_SECRET_KEY in your environment to enable Google Sign-In, "
            "or continue with Email & Password below.",
        )
        return redirect("accountapp:login")
    messages.info(request, "Use the Clerk Google Sign-In widget to authenticate.")
    return redirect("accountapp:login")


def logout_view(request):
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("accountapp:home")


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

    return render(
        request,
        "accountapp/dashboard_admin.html",
        {
            "active_nav": "dashboard",
            "profile": profile,
            "total_users": User.objects.count(),
            "student_count": UserProfile.objects.filter(role=UserProfile.ROLE_STUDENT).count(),
            "recruiter_count": UserProfile.objects.filter(role=UserProfile.ROLE_RECRUITER).count(),
            "opportunity_count": Opportunity.objects.count(),
            "application_count": Application.objects.count(),
            "contact_count": ContactMessage.objects.filter(status=ContactMessage.STATUS_NEW).count(),
            "recent_profiles": UserProfile.objects.select_related("user")[:10],
            "recent_messages": ContactMessage.objects.all()[:10],
            "recent_opportunities": Opportunity.objects.select_related("category")[:10],
            "message_statuses": [s[0] for s in ContactMessage.STATUS_CHOICES],
        },
    )
