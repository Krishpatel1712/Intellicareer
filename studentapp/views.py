"""Views for IntelliCareer Student Dashboard (studentapp).

Reuses accountapp's Opportunity, JobCategory, Application, SavedOpportunity,
UserProfile, and Resume models with strict student-only authorization.
"""

from __future__ import annotations

from functools import wraps
import re

from django.contrib import messages
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import add_never_cache_headers
from django.views.decorators.http import require_POST

from accountapp.models import (
    Application,
    JobCategory,
    Opportunity,
    Resume,
    SavedOpportunity,
    UserProfile,
)

from .guidance_data import (
    CAREER_TIPS,
    HR_INTERVIEW_QS,
    LEARNING_RESOURCES,
    ROADMAPS,
    TECHNICAL_INTERVIEW_QS,
)
from .models import (
    Assessment,
    AssessmentResult,
    Notification,
    StudentDetails,
    StudentResumeExtra,
    StudentSettings,
)
from .pdf_utils import build_resume_pdf_bytes


def _ensure_student_records(user: User):
    profile, _ = UserProfile.objects.get_or_create(
        user=user,
        defaults={
            "role": UserProfile.ROLE_ADMIN if (user.is_superuser or user.is_staff) else UserProfile.ROLE_STUDENT,
        },
    )
    details, _ = StudentDetails.objects.get_or_create(user=user)
    prefs, _ = StudentSettings.objects.get_or_create(user=user)
    return profile, details, prefs


def _no_cache_response(response):
    add_never_cache_headers(response)
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response["Pragma"] = "no-cache"
    response["Expires"] = "0"
    return response


def student_required(view_func):
    """Allow access only to authenticated users with verified Student role.

    Checks role BEFORE creating any StudentDetails / StudentSettings rows so
    Admin or Company users opening a /student/ URL never create phantom records.
    """

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.info(request, "Your session has ended or you are not signed in. Please log in to continue.")
            return _no_cache_response(redirect(f"{reverse('accountapp:login')}?next={request.path}"))

        profile = UserProfile.objects.filter(user=request.user).first()
        if not profile:
            profile = UserProfile.objects.create(
                user=request.user,
                role=UserProfile.ROLE_ADMIN if (request.user.is_superuser or request.user.is_staff) else UserProfile.ROLE_STUDENT,
            )
        is_admin = request.user.is_superuser or request.user.is_staff or profile.role == UserProfile.ROLE_ADMIN
        if is_admin:
            messages.info(request, "You are currently signed in as Admin. Showing the Admin Dashboard.")
            return _no_cache_response(redirect("adminapp:dashboard"))
        if profile.role != UserProfile.ROLE_STUDENT:
            messages.error(request, "Only Student accounts can access the Student Dashboard.")
            return _no_cache_response(redirect("companyapp:dashboard"))

        _ensure_student_records(request.user)
        return _no_cache_response(view_func(request, *args, **kwargs))

    return wrapper


def _base_context(request, active_menu: str) -> dict:
    from companyapp.models import DirectMessage

    profile, details, prefs = _ensure_student_records(request.user)
    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()
    unread_msgs = DirectMessage.objects.filter(recipient=request.user, is_read=False).count()
    return {
        "active_menu": active_menu,
        "user_profile": profile,
        "student_details": details,
        "student_settings": prefs,
        "unread_notifications_count": unread_count,
        "unread_messages_count": unread_msgs,
        "profile_completion": details.completion_percentage(profile),
    }


def _recommended_opportunities(profile: UserProfile, opp_type: str, limit: int = 3):
    qs = Opportunity.objects.filter(is_active=True, opportunity_type=opp_type)
    skills = profile.skill_list
    if skills:
        q = Q()
        for sk in skills[:6]:
            q |= Q(skills__icontains=sk) | Q(title__icontains=sk)
        matched = list(qs.filter(q)[:limit])
        if matched:
            return matched
    return list(qs[:limit])


# ---------------------------------------------------------------------------
# 1. Dashboard Overview
# ---------------------------------------------------------------------------
@student_required
def dashboard_view(request):
    ctx = _base_context(request, "dashboard")
    profile = ctx["user_profile"]

    user_apps = Application.objects.filter(applicant=request.user).select_related("opportunity")
    total_applied_jobs = user_apps.filter(opportunity__opportunity_type=Opportunity.TYPE_JOB).count()
    total_applied_internships = user_apps.filter(opportunity__opportunity_type=Opportunity.TYPE_INTERNSHIP).count()
    total_saved = SavedOpportunity.objects.filter(user=request.user).count()
    total_interviews = user_apps.filter(status__icontains="Interview").count()
    total_shortlisted = user_apps.filter(status__in=["Shortlisted", "Interview Scheduled", "Selected"]).count()

    # Seed a single real welcome notification for brand-new students
    if not Notification.objects.filter(user=request.user).exists():
        Notification.objects.create(
            user=request.user,
            title="Welcome to IntelliCareer!",
            message="Complete your profile, take a skill assessment, and apply for jobs or internships tailored to you.",
            category=Notification.CATEGORY_SYSTEM,
            link_url=reverse("studentapp:my_profile"),
        )
        ctx["unread_notifications_count"] = Notification.objects.filter(user=request.user, is_read=False).count()

    from datetime import date
    from django.db.models import Count
    from adminapp.models import CompanyVerificationRecord
    from companyapp.models import CompanyProfile

    today = date.today()
    company_base = (
        CompanyProfile.objects.filter(
            is_active=True,
            user__is_active=True,
            verification_record__status=CompanyVerificationRecord.STATUS_APPROVED,
        )
        .annotate(
            active_jobs_count=Count(
                "opportunities",
                filter=Q(
                    opportunities__opportunity_type=Opportunity.TYPE_JOB,
                    opportunities__is_active=True,
                    opportunities__listing_status=Opportunity.STATUS_ACTIVE,
                )
                & (Q(opportunities__deadline__isnull=True) | Q(opportunities__deadline__gte=today)),
                distinct=True,
            ),
            active_internships_count=Count(
                "opportunities",
                filter=Q(
                    opportunities__opportunity_type=Opportunity.TYPE_INTERNSHIP,
                    opportunities__is_active=True,
                    opportunities__listing_status=Opportunity.STATUS_ACTIVE,
                )
                & (Q(opportunities__deadline__isnull=True) | Q(opportunities__deadline__gte=today)),
                distinct=True,
            ),
        )
        .order_by("company_name")
    )

    from companyapp.models import Interview
    upcoming_interviews = (
        Interview.objects.filter(student=request.user)
        .exclude(status=Interview.STATUS_CANCELLED)
        .select_related("opportunity", "company__company_profile")
        .order_by("interview_date", "interview_time")[:5]
    )

    ctx.update(
        {
            "total_applied_jobs": total_applied_jobs,
            "total_applied_internships": total_applied_internships,
            "total_saved": total_saved,
            "total_interviews": total_interviews,
            "total_shortlisted": total_shortlisted,
            "recent_applications": user_apps[:5],
            "upcoming_interviews": upcoming_interviews,
            "recommended_jobs": _recommended_opportunities(profile, Opportunity.TYPE_JOB, 3),
            "recommended_internships": _recommended_opportunities(profile, Opportunity.TYPE_INTERNSHIP, 2),
            "hiring_job_companies": company_base.filter(active_jobs_count__gt=0)[:6],
            "internship_companies": company_base.filter(active_internships_count__gt=0)[:6],
            "recent_notifications": Notification.objects.filter(user=request.user)[:4],
        }
    )
    return render(request, "studentapp/dashboard.html", ctx)


# ---------------------------------------------------------------------------
# 2. My Profile
# ---------------------------------------------------------------------------
@student_required
def my_profile_view(request):
    ctx = _base_context(request, "my_profile")
    profile: UserProfile = ctx["user_profile"]
    details: StudentDetails = ctx["student_details"]

    if request.method == "POST":
        full_name = request.POST.get("full_name", "").strip()
        phone = request.POST.get("phone", "").strip()
        dob = request.POST.get("date_of_birth", "").strip() or None
        gender = request.POST.get("gender", "").strip()
        address = request.POST.get("address", "").strip()
        city = request.POST.get("city", "").strip()
        state = request.POST.get("state", "").strip()
        college = request.POST.get("college", "").strip()
        degree = request.POST.get("degree", "").strip()
        branch = request.POST.get("branch", "").strip()
        passing_year_raw = request.POST.get("passing_year", "").strip()
        cgpa = request.POST.get("cgpa", "").strip()
        experience_summary = request.POST.get("experience_summary", "").strip()
        skills = request.POST.get("skills", "").strip()
        soft_skills = request.POST.get("soft_skills", "").strip()
        projects = request.POST.get("projects", "").strip()
        linkedin_url = request.POST.get("linkedin_url", "").strip()
        github_url = request.POST.get("github_url", "").strip()
        photo = request.FILES.get("profile_photo")
        resume_upload = request.FILES.get("resume_file")

        if not full_name:
            messages.error(request, "Full Name is required.")
        elif passing_year_raw and (not passing_year_raw.isdigit() or not (1990 <= int(passing_year_raw) <= 2035)):
            messages.error(request, "Passing Year must be a valid year between 1990 and 2035.")
        elif photo and photo.size > 3 * 1024 * 1024:
            messages.error(request, "Profile photo must be smaller than 3 MB.")
        elif resume_upload and not resume_upload.name.lower().endswith((".pdf", ".docx")):
            messages.error(request, "Resume must be a PDF or DOCX file.")
        elif resume_upload and resume_upload.size > 5 * 1024 * 1024:
            messages.error(request, "Resume file must be smaller than 5 MB.")
        else:
            parts = full_name.split(" ", 1)
            request.user.first_name = parts[0]
            request.user.last_name = parts[1] if len(parts) > 1 else ""
            request.user.save(update_fields=["first_name", "last_name"])

            profile.phone = phone
            profile.college = college
            profile.degree = degree
            profile.skills = skills
            profile.location = ", ".join(x for x in [city, state] if x) or profile.location
            if college and degree and skills:
                profile.profile_completed = True
            profile.save()

            details.date_of_birth = dob
            details.gender = gender
            details.address = address
            details.city = city
            details.state = state
            details.branch = branch
            details.passing_year = int(passing_year_raw) if passing_year_raw else None
            details.cgpa = cgpa
            details.experience_summary = experience_summary
            details.soft_skills = soft_skills
            details.projects = projects
            details.linkedin_url = linkedin_url
            details.github_url = github_url
            if photo:
                details.profile_photo = photo
            details.save()

            if resume_upload:
                from .models import UploadedResume
                UploadedResume.objects.filter(user=request.user, is_current=True).update(is_current=False)
                ext = resume_upload.name.rsplit(".", 1)[-1].lower()
                UploadedResume.objects.create(
                    user=request.user,
                    file=resume_upload,
                    original_filename=resume_upload.name[:200],
                    file_type=ext,
                    file_size_bytes=resume_upload.size,
                    is_current=True,
                )

            messages.success(request, "Profile updated successfully!")
            from accountapp.auth_tracking import record_activity
            record_activity(
                request.user,
                "Profile Updated",
                f"Updated student profile for {request.user.get_full_name() or request.user.username}.",
                role=UserProfile.ROLE_STUDENT,
                related_object_type="StudentDetails",
                related_object_id=details.id,
            )
            return redirect("studentapp:my_profile")

    from .models import UploadedResume
    ctx["current_resume"] = UploadedResume.objects.filter(user=request.user, is_current=True).first()
    return render(request, "studentapp/my_profile.html", ctx)


# ---------------------------------------------------------------------------
# 3 & 4. Find Jobs & Find Internships
# ---------------------------------------------------------------------------
def _filter_list(request, opp_type: str):
    qs = Opportunity.objects.filter(
        is_active=True,
        listing_status=Opportunity.STATUS_ACTIVE,
        opportunity_type=opp_type,
    ).select_related("category", "company_profile")
    q = request.GET.get("q", "").strip()
    company = request.GET.get("company", "").strip()
    location = request.GET.get("location", "").strip()
    skills = request.GET.get("skills", "").strip()
    qualification = request.GET.get("qualification", "").strip()
    experience = request.GET.get("experience", "").strip()
    job_type = request.GET.get("job_type", "").strip()
    work_mode = request.GET.get("work_mode", "").strip()
    salary_min = request.GET.get("salary", "").strip()
    stipend = request.GET.get("stipend", "").strip()
    duration = request.GET.get("duration", "").strip()

    if q:
        qs = qs.filter(
            Q(title__icontains=q)
            | Q(company__icontains=q)
            | Q(company_profile__company_name__icontains=q)
            | Q(skills__icontains=q)
            | Q(description__icontains=q)
        )
    if company:
        qs = qs.filter(Q(company__icontains=company) | Q(company_profile__company_name__icontains=company))
    if location:
        qs = qs.filter(Q(location__icontains=location) | Q(work_mode__icontains=location))
    if skills:
        qs = qs.filter(skills__icontains=skills)
    if qualification:
        qs = qs.filter(Q(qualification__icontains=qualification) | Q(requirements__icontains=qualification))
    if experience:
        qs = qs.filter(experience__icontains=experience)
    if job_type:
        qs = qs.filter(Q(job_type__icontains=job_type) | Q(work_mode__iexact=job_type))
    if work_mode:
        qs = qs.filter(work_mode__iexact=work_mode)
    if duration:
        qs = qs.filter(duration__icontains=duration)
    if stipend:
        qs = qs.filter(stipend__icontains=stipend)

    items = list(qs.order_by("-is_featured", "-created_at"))
    if salary_min and salary_min.isdigit():
        min_lpa = int(salary_min)
        filtered_items = []
        for it in items:
            nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", it.salary or "")]
            if nums and max(nums) >= min_lpa:
                filtered_items.append(it)
        items = filtered_items

    return items, {
        "q": q,
        "company": company,
        "location": location,
        "skills": skills,
        "qualification": qualification,
        "experience": experience,
        "job_type": job_type,
        "work_mode": work_mode,
        "salary": salary_min,
        "stipend": stipend,
        "duration": duration,
    }


@student_required
def find_jobs_view(request):
    from django.core.paginator import Paginator

    ctx = _base_context(request, "find_jobs")
    jobs, filters = _filter_list(request, Opportunity.TYPE_JOB)
    paginator = Paginator(jobs, 8)
    page_obj = paginator.get_page(request.GET.get("page"))
    applied_map = {
        a.opportunity_id: a.status
        for a in Application.objects.filter(applicant=request.user)
    }
    saved_ids = set(SavedOpportunity.objects.filter(user=request.user).values_list("opportunity_id", flat=True))
    ctx.update(
        {
            "jobs": page_obj,
            "page_obj": page_obj,
            "total_results": len(jobs),
            "filters": filters,
            "applied_map": applied_map,
            "saved_ids": saved_ids,
            "categories": JobCategory.objects.all(),
            "recommended_jobs": _recommended_opportunities(ctx["user_profile"], Opportunity.TYPE_JOB, limit=3),
        }
    )
    return render(request, "studentapp/find_jobs.html", ctx)


@student_required
def find_internships_view(request):
    from django.core.paginator import Paginator

    ctx = _base_context(request, "find_internships")
    internships, filters = _filter_list(request, Opportunity.TYPE_INTERNSHIP)
    paginator = Paginator(internships, 8)
    page_obj = paginator.get_page(request.GET.get("page"))
    applied_map = {
        a.opportunity_id: a.status
        for a in Application.objects.filter(applicant=request.user)
    }
    saved_ids = set(SavedOpportunity.objects.filter(user=request.user).values_list("opportunity_id", flat=True))
    ctx.update(
        {
            "internships": page_obj,
            "page_obj": page_obj,
            "total_results": len(internships),
            "filters": filters,
            "applied_map": applied_map,
            "saved_ids": saved_ids,
            "recommended_internships": _recommended_opportunities(ctx["user_profile"], Opportunity.TYPE_INTERNSHIP, limit=3),
        }
    )
    return render(request, "studentapp/find_internships.html", ctx)


@student_required
def opportunity_detail_view(request, slug: str, opp_type: str):
    opp = get_object_or_404(Opportunity, slug=slug, opportunity_type=opp_type, is_active=True)
    ctx = _base_context(request, "find_jobs" if opp_type == "job" else "find_internships")
    existing_app = Application.objects.filter(opportunity=opp, applicant=request.user).first()
    is_saved = SavedOpportunity.objects.filter(user=request.user, opportunity=opp).exists()
    ctx.update(
        {
            "opportunity": opp,
            "kind": opp_type,
            "existing_app": existing_app,
            "is_saved": is_saved,
        }
    )
    return render(request, "studentapp/opportunity_detail.html", ctx)


@student_required
@require_POST
def apply_opportunity_view(request, slug: str):
    opp = get_object_or_404(Opportunity, slug=slug, is_active=True)
    if opp.is_expired:
        messages.error(request, "This opportunity has expired and is no longer accepting applications.")
    elif Application.objects.filter(opportunity=opp, applicant=request.user).exists():
        messages.info(request, f"You have already applied for {opp.title}.")
    else:
        note = request.POST.get("note", "").strip()
        profile = UserProfile.objects.filter(user=request.user).first()
        app_obj = Application.objects.create(
            opportunity=opp,
            applicant=request.user,
            full_name=request.user.get_full_name() or request.user.username,
            email=request.user.email,
            phone=profile.phone if profile else "",
            qualification=profile.degree if profile else "",
            skills=profile.skills if profile else "",
            note=note,
            status=Application.STATUS_PENDING,
        )
        from accountapp.auth_tracking import record_activity
        record_activity(
            request.user,
            "Internship Application Submitted" if opp.opportunity_type == Opportunity.TYPE_INTERNSHIP else "Job Application Submitted",
            f"Applied for {opp.get_opportunity_type_display().lower()} '{opp.title}' at {opp.company}.",
            role=UserProfile.ROLE_STUDENT,
            related_object_type="Application",
            related_object_id=app_obj.pk,
        )
        from accountapp.email_service import (
            send_application_confirmation_email,
            send_new_application_company_email,
        )
        send_application_confirmation_email(app_obj)
        send_new_application_company_email(app_obj)
        Notification.objects.create(
            user=request.user,
            title=f"Application Submitted: {opp.title}",
            message=f"Your application to {opp.company} for {opp.title} has been recorded (Status: Pending).",
            category=Notification.CATEGORY_APPLICATION,
            link_url=reverse("studentapp:my_applications"),
        )
        company_owner = opp.posted_by or (opp.company_profile.user if opp.company_profile else None)
        if company_owner:
            from companyapp.models import CompanyNotification
            CompanyNotification.objects.create(
                company=company_owner,
                title=f"New Application: {opp.title}",
                message=f"{request.user.get_full_name() or request.user.username} applied for {opp.title}.",
                category=CompanyNotification.CATEGORY_APPLICATION,
                link_url=reverse("companyapp:application_detail", args=[app_obj.pk]),
            )
        messages.success(
            request,
            f"Your application has been submitted successfully through IntelliCareer. Application ID: {app_obj.application_code}",
        )

    return redirect(request.POST.get("next") or ("studentapp:find_jobs" if opp.opportunity_type == "job" else "studentapp:find_internships"))


@student_required
@require_POST
def toggle_saved_view(request, slug: str):
    opp = get_object_or_404(Opportunity, slug=slug, is_active=True)
    obj, created = SavedOpportunity.objects.get_or_create(user=request.user, opportunity=opp)
    if not created:
        obj.delete()
        messages.success(request, f"Removed '{opp.title}' from Saved Jobs.")
    else:
        messages.success(request, f"Saved '{opp.title}' to Saved Jobs!")
    return redirect(request.POST.get("next") or "studentapp:saved_jobs")


# ---------------------------------------------------------------------------
# 5. My Applications
# ---------------------------------------------------------------------------
@student_required
def my_applications_view(request):
    from django.core.paginator import Paginator

    ctx = _base_context(request, "my_applications")
    qs = Application.objects.filter(applicant=request.user).select_related("opportunity", "opportunity__company_profile")
    q = request.GET.get("q", "").strip()
    company_filter = request.GET.get("company", "").strip()
    status_filter = request.GET.get("status", "").strip()
    type_filter = request.GET.get("type", "").strip()
    date_filter = request.GET.get("date", "").strip()

    if q:
        qs = qs.filter(Q(opportunity__title__icontains=q) | Q(opportunity__company__icontains=q))
    if company_filter:
        qs = qs.filter(Q(opportunity__company__icontains=company_filter) | Q(opportunity__company_profile__company_name__icontains=company_filter))
    if status_filter:
        qs = qs.filter(status__iexact=status_filter)
    if type_filter in ("job", "internship"):
        qs = qs.filter(opportunity__opportunity_type=type_filter)
    if date_filter:
        qs = qs.filter(created_at__date=date_filter)

    paginator = Paginator(qs.order_by("-created_at"), 10)
    page_obj = paginator.get_page(request.GET.get("page"))

    ctx.update(
        {
            "applications": page_obj,
            "page_obj": page_obj,
            "q": q,
            "company_filter": company_filter,
            "status_filter": status_filter,
            "type_filter": type_filter,
            "date_filter": date_filter,
            "status_options": [
                "Pending", "Applied", "Submitted", "Under Review", "Shortlisted",
                "Interview Scheduled", "Selected", "Rejected",
            ],
        }
    )
    return render(request, "studentapp/my_applications.html", ctx)


@student_required
@require_POST
def withdraw_application_view(request, pk: int):
    app_obj = get_object_or_404(Application, pk=pk, applicant=request.user)
    title = app_obj.opportunity.title
    app_obj.delete()
    messages.success(request, f"Withdrew your application for {title}.")
    return redirect("studentapp:my_applications")


# ---------------------------------------------------------------------------
# 6. Saved Jobs & Internships
# ---------------------------------------------------------------------------
@student_required
def saved_jobs_view(request):
    ctx = _base_context(request, "saved_jobs")
    saved_items = SavedOpportunity.objects.filter(user=request.user).select_related("opportunity")
    applied_ids = set(Application.objects.filter(applicant=request.user).values_list("opportunity_id", flat=True))
    ctx.update({"saved_items": saved_items, "applied_ids": applied_ids})
    return render(request, "studentapp/saved_jobs.html", ctx)


# ---------------------------------------------------------------------------
# 7. Resume Builder + Real PDF Download
# ---------------------------------------------------------------------------
def _get_resume_bundle(user: User):
    resume = Resume.objects.filter(user=user).first()
    extra = StudentResumeExtra.objects.filter(resume=resume).first() if resume else None
    return resume, extra


@student_required
def resume_builder_view(request):
    ctx = _base_context(request, "resume_builder")
    resume, extra = _get_resume_bundle(request.user)

    if request.method == "POST":
        full_name = request.POST.get("full_name", "").strip()
        if not full_name:
            messages.error(request, "Full Name is required to save your resume.")
        else:
            resume, _ = Resume.objects.update_or_create(
                user=request.user,
                defaults={
                    "full_name": full_name,
                    "headline": request.POST.get("headline", "").strip(),
                    "contact_info": request.POST.get("contact_info", "").strip(),
                    "summary": request.POST.get("summary", "").strip(),
                    "education": request.POST.get("education", "").strip(),
                    "skills": request.POST.get("skills", "").strip(),
                    "projects": request.POST.get("projects", "").strip(),
                },
            )
            StudentResumeExtra.objects.update_or_create(
                resume=resume,
                defaults={
                    "soft_skills": request.POST.get("soft_skills", "").strip(),
                    "experience": request.POST.get("experience", "").strip(),
                    "certifications": request.POST.get("certifications", "").strip(),
                    "achievements": request.POST.get("achievements", "").strip(),
                    "linkedin_url": request.POST.get("linkedin_url", "").strip(),
                    "github_url": request.POST.get("github_url", "").strip(),
                },
            )
            messages.success(request, "Resume saved successfully! You can now download it as PDF.")
            return redirect("studentapp:resume_builder")

    ctx.update({"resume": resume, "extra": extra})
    return render(request, "studentapp/resume_builder.html", ctx)


@student_required
def resume_download_pdf_view(request):
    resume, extra = _get_resume_bundle(request.user)
    if not resume:
        messages.error(request, "Please save your resume first before downloading as PDF.")
        return redirect("studentapp:resume_builder")

    pdf_bytes = build_resume_pdf_bytes(
        {
            "full_name": resume.full_name,
            "headline": resume.headline,
            "contact_info": resume.contact_info,
            "summary": resume.summary,
            "education": resume.education,
            "skills": resume.skills,
            "soft_skills": extra.soft_skills if extra else "",
            "projects": resume.projects,
            "experience": extra.experience if extra else "",
            "certifications": extra.certifications if extra else "",
            "achievements": extra.achievements if extra else "",
            "linkedin_url": extra.linkedin_url if extra else "",
            "github_url": extra.github_url if extra else "",
        }
    )
    safe_name = re.sub(r"[^A-Za-z0-9_-]", "_", resume.full_name or request.user.username)
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{safe_name}_Resume.pdf"'
    return response


# ---------------------------------------------------------------------------
# 8. Career Guidance
# ---------------------------------------------------------------------------
@student_required
def career_guidance_view(request):
    ctx = _base_context(request, "career_guidance")
    ctx.update(
        {
            "roadmaps": ROADMAPS,
            "tech_qs": TECHNICAL_INTERVIEW_QS,
            "hr_qs": HR_INTERVIEW_QS,
            "tips": CAREER_TIPS,
            "resources": LEARNING_RESOURCES,
        }
    )
    return render(request, "studentapp/career_guidance.html", ctx)


# ---------------------------------------------------------------------------
# 9. Skill Assessment (Real MCQ Engine & History)
# ---------------------------------------------------------------------------
@student_required
def skill_assessment_view(request):
    ctx = _base_context(request, "skill_assessment")
    ctx.update(
        {
            "assessments": Assessment.objects.prefetch_related("questions"),
            "results": AssessmentResult.objects.filter(user=request.user).select_related("assessment"),
        }
    )
    return render(request, "studentapp/skill_assessment.html", ctx)


@student_required
def take_assessment_view(request, slug: str):
    ctx = _base_context(request, "skill_assessment")
    assessment = get_object_or_404(Assessment, slug=slug)
    questions = list(assessment.questions.all())
    review_items = None
    result_obj = None

    if request.method == "POST" and questions:
        score = 0
        answers_map = {}
        review_items = []
        for q in questions:
            picked = request.POST.get(f"q_{q.id}", "").strip().upper()
            is_correct = picked == q.correct_option
            if is_correct:
                score += 1
            answers_map[str(q.id)] = picked
            review_items.append(
                {
                    "question": q,
                    "picked": picked,
                    "picked_text": q.get_option_text(picked) if picked else "Not answered",
                    "correct_text": q.get_option_text(q.correct_option),
                    "is_correct": is_correct,
                }
            )
        total = len(questions)
        pct = round((score / total) * 100.0, 1)
        result_obj = AssessmentResult.objects.create(
            user=request.user,
            assessment=assessment,
            score=score,
            total_questions=total,
            percentage=pct,
            answers_json=answers_map,
        )
        Notification.objects.create(
            user=request.user,
            title=f"Assessment Complete: {assessment.title}",
            message=f"You scored {score}/{total} ({pct}%) on {assessment.title}.",
            category=Notification.CATEGORY_SYSTEM,
            link_url=reverse("studentapp:skill_assessment"),
        )
        messages.success(request, f"Assessment submitted! You scored {score}/{total} ({pct}%).")
        ctx["unread_notifications_count"] = Notification.objects.filter(user=request.user, is_read=False).count()

    ctx.update(
        {
            "assessment": assessment,
            "questions": questions,
            "review_items": review_items,
            "result_obj": result_obj,
        }
    )
    return render(request, "studentapp/take_assessment.html", ctx)


# ---------------------------------------------------------------------------
# 10. Notifications
# ---------------------------------------------------------------------------
@student_required
def notifications_view(request):
    ctx = _base_context(request, "notifications")
    ctx["notifications"] = Notification.objects.filter(user=request.user)
    return render(request, "studentapp/notifications.html", ctx)


@student_required
@require_POST
def notification_mark_read_view(request, pk: int):
    notif = get_object_or_404(Notification, pk=pk, user=request.user)
    notif.is_read = True
    notif.save(update_fields=["is_read"])
    return redirect("studentapp:notifications")


@student_required
@require_POST
def notifications_mark_all_read_view(request):
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    messages.success(request, "All notifications marked as read.")
    return redirect("studentapp:notifications")


# ---------------------------------------------------------------------------
# 11. Settings (Account, Password Change, Preferences, Deactivation)
# ---------------------------------------------------------------------------
@student_required
def settings_view(request):
    ctx = _base_context(request, "settings")
    prefs: StudentSettings = ctx["student_settings"]
    pw_form = PasswordChangeForm(user=request.user)

    if request.method == "POST":
        action = request.POST.get("action", "")

        if action == "account":
            first_name = request.POST.get("first_name", "").strip()
            last_name = request.POST.get("last_name", "").strip()
            new_email = request.POST.get("email", "").strip().lower()
            if not first_name or "@" not in new_email:
                messages.error(request, "Please provide a valid first name and email address.")
            elif User.objects.filter(email__iexact=new_email).exclude(pk=request.user.pk).exists():
                messages.error(request, "That email address is already registered to another account.")
            else:
                request.user.first_name = first_name
                request.user.last_name = last_name
                request.user.email = new_email
                request.user.save(update_fields=["first_name", "last_name", "email"])
                messages.success(request, "Account information updated.")
                return redirect("studentapp:settings")

        elif action == "password":
            pw_form = PasswordChangeForm(user=request.user, data=request.POST)
            if pw_form.is_valid():
                user = pw_form.save()
                update_session_auth_hash(request, user)
                from accountapp.auth_tracking import parse_user_agent
                from accountapp.email_service import send_password_changed_email
                from accountapp.security import get_client_ip
                br, dv = parse_user_agent(request.META.get("HTTP_USER_AGENT", ""))
                send_password_changed_email(user, browser=br, device=dv, ip=get_client_ip(request) or "")
                messages.success(request, "Password changed successfully!")
                return redirect("studentapp:settings")
            messages.error(request, "Please fix the password errors below.")

        elif action == "preferences":
            prefs.email_notifications = request.POST.get("email_notifications") == "on"
            prefs.job_alerts = request.POST.get("job_alerts") == "on"
            prefs.interview_reminders = request.POST.get("interview_reminders") == "on"
            prefs.profile_visible_to_recruiters = request.POST.get("profile_visible_to_recruiters") == "on"
            prefs.save()
            messages.success(request, "Notification and privacy preferences saved.")
            return redirect("studentapp:settings")

        elif action == "deactivate":
            confirm_text = request.POST.get("confirm_text", "").strip()
            if confirm_text != "DEACTIVATE":
                messages.error(request, "Type DEACTIVATE in uppercase to confirm account deactivation.")
            else:
                request.user.is_active = False
                request.user.save(update_fields=["is_active"])
                logout(request)
                messages.info(request, "Your account has been deactivated.")
                return redirect("accountapp:home")

    ctx["pw_form"] = pw_form
    return render(request, "studentapp/settings.html", ctx)


# ---------------------------------------------------------------------------
# 12. Logout (POST-only, CSRF-protected)
# ---------------------------------------------------------------------------
@require_POST
def student_logout_view(request):
    from accountapp.security import deactivate_current_session
    deactivate_current_session(request, request.user)
    logout(request)
    messages.info(request, "You have been logged out securely.")
    return redirect("accountapp:home")
