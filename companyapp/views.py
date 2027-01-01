"""Views for IntelliCareer Company / Recruiter Dashboard (companyapp)."""

from __future__ import annotations

from datetime import date, timedelta
from functools import wraps
import json
import re

from django.contrib import messages
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.functions import TruncMonth
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import add_never_cache_headers
from django.views.decorators.http import require_POST

from accountapp.models import Application, Opportunity, Resume, UserProfile
from studentapp.models import Notification as StudentNotification
from studentapp.models import StudentDetails, StudentResumeExtra, StudentSettings
from studentapp.pdf_utils import build_resume_pdf_bytes

from .forms import CompanyProfileForm, InternshipForm, InterviewForm, JobForm
from .models import CompanyNotification, CompanyProfile, CompanySettings, Interview


def _ensure_company_records(user: User):
    profile, _ = UserProfile.objects.get_or_create(
        user=user,
        defaults={
            "role": UserProfile.ROLE_ADMIN if (user.is_superuser or user.is_staff) else UserProfile.ROLE_RECRUITER,
        },
    )
    company, _ = CompanyProfile.objects.get_or_create(
        user=user,
        defaults={
            "company_name": profile.company_name or f"{user.first_name or user.username}'s Company",
            "company_email": user.email,
            "location": profile.location,
        },
    )
    prefs, _ = CompanySettings.objects.get_or_create(user=user)
    return profile, company, prefs


def _no_cache_response(response):
    add_never_cache_headers(response)
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response["Pragma"] = "no-cache"
    response["Expires"] = "0"
    return response


def company_required(view_func):
    """Restrict access strictly to authenticated Company / Recruiter accounts.

    Checks role BEFORE creating any CompanyProfile / CompanySettings rows so
    Admin or Student users opening a /company/ URL never create phantom records.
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
        if profile.role != UserProfile.ROLE_RECRUITER:
            messages.error(request, "Only Company / Recruiter accounts can access the Company Dashboard.")
            return _no_cache_response(redirect("studentapp:dashboard"))

        _ensure_company_records(request.user)
        return _no_cache_response(view_func(request, *args, **kwargs))

    return wrapper


def _get_company_verification_status(company: CompanyProfile) -> str:
    """Return current admin verification status for a company (fail-closed to Pending)."""
    from adminapp.models import CompanyVerificationRecord

    ver = CompanyVerificationRecord.objects.filter(company_profile=company).first()
    if ver:
        return ver.status
    return CompanyVerificationRecord.STATUS_PENDING


def _base_context(request, active_menu: str) -> dict:
    from adminapp.models import CompanyVerificationRecord
    from .models import DirectMessage

    profile, company, prefs = _ensure_company_records(request.user)
    notifs_qs = CompanyNotification.objects.filter(company=request.user)
    ver_status = _get_company_verification_status(company)
    unread_msgs = DirectMessage.objects.filter(recipient=request.user, is_read=False).count()
    return {
        "active_menu": active_menu,
        "user_profile": profile,
        "company": company,
        "company_settings": prefs,
        "company_verification_status": ver_status,
        "company_is_approved": (ver_status == CompanyVerificationRecord.STATUS_APPROVED),
        "unread_notifications_count": notifs_qs.filter(is_read=False).count(),
        "unread_messages_count": unread_msgs,
        "dropdown_notifications": notifs_qs[:4],
    }


def _sync_deadline_notifications(user: User):
    """Create non-duplicate deadline reminder notifications for listings closing within 3 days."""
    today = date.today()
    soon = today + timedelta(days=3)
    upcoming = Opportunity.objects.filter(
        posted_by=user,
        listing_status=Opportunity.STATUS_ACTIVE,
        deadline__range=(today, soon),
    )
    for opp in upcoming:
        title = f"Deadline Soon: {opp.title}"
        if not CompanyNotification.objects.filter(company=user, title=title).exists():
            CompanyNotification.objects.create(
                company=user,
                title=title,
                message=f"Applications for {opp.title} close on {opp.deadline.strftime('%d %b %Y')}.",
                category=CompanyNotification.CATEGORY_DEADLINE,
                link_url=reverse("companyapp:listing_detail", args=[opp.slug]),
            )


def _visible_student_users_qs():
    """Return Student users whose privacy settings allow recruiter discovery."""
    hidden_ids = StudentSettings.objects.filter(profile_visible_to_recruiters=False).values_list("user_id", flat=True)
    return User.objects.filter(profile__role=UserProfile.ROLE_STUDENT, is_active=True).exclude(id__in=hidden_ids)


def _chart_data_for_company(user: User) -> dict:
    apps = Application.objects.filter(opportunity__posted_by=user)
    status_counts = {
        "Pending / Applied": apps.filter(status__in=["Pending", "Applied", "Submitted"]).count(),
        "Under Review": apps.filter(status="Under Review").count(),
        "Shortlisted": apps.filter(status="Shortlisted").count(),
        "Interview": apps.filter(status="Interview Scheduled").count(),
        "Selected": apps.filter(status="Selected").count(),
        "Rejected": apps.filter(status="Rejected").count(),
    }

    monthly_qs = (
        apps.annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(total=Count("id"))
        .order_by("month")
    )
    monthly_labels = [row["month"].strftime("%b %Y") for row in monthly_qs if row["month"]]
    monthly_values = [row["total"] for row in monthly_qs if row["month"]]
    if not monthly_labels:
        monthly_labels = [date.today().strftime("%b %Y")]
        monthly_values = [0]

    job_wise_qs = (
        Opportunity.objects.filter(posted_by=user)
        .annotate(app_count=Count("applications"))
        .order_by("-app_count")[:8]
    )
    job_labels = [o.title[:22] for o in job_wise_qs]
    job_values = [o.app_count for o in job_wise_qs]

    return {
        "status_labels_json": json.dumps(list(status_counts.keys())),
        "status_values_json": json.dumps(list(status_counts.values())),
        "monthly_labels_json": json.dumps(monthly_labels),
        "monthly_values_json": json.dumps(monthly_values),
        "job_labels_json": json.dumps(job_labels),
        "job_values_json": json.dumps(job_values),
    }


# ---------------------------------------------------------------------------
# 1. Dashboard Overview
# ---------------------------------------------------------------------------
@company_required
def dashboard_view(request):
    from adminapp.models import JobModerationRecord

    _sync_deadline_notifications(request.user)
    ctx = _base_context(request, "dashboard")
    company: CompanyProfile = ctx["company"]
    today = date.today()

    # Strictly scoped to the logged-in company's centralized CompanyProfile FK / user
    my_opps = Opportunity.objects.filter(Q(company_profile=company) | Q(posted_by=request.user)).distinct()
    my_jobs = my_opps.filter(opportunity_type=Opportunity.TYPE_JOB)
    my_interns = my_opps.filter(opportunity_type=Opportunity.TYPE_INTERNSHIP)

    excluded_mod = [
        JobModerationRecord.STATUS_PENDING,
        JobModerationRecord.STATUS_REJECTED,
        JobModerationRecord.STATUS_DEACTIVATED,
        JobModerationRecord.STATUS_CLOSED,
    ]
    active_job_qs = (
        my_jobs.filter(listing_status=Opportunity.STATUS_ACTIVE, is_active=True)
        .filter(Q(deadline__isnull=True) | Q(deadline__gte=today))
        .exclude(moderation_record__status__in=excluded_mod)
        .order_by("-created_at")
    )
    active_internship_qs = (
        my_interns.filter(listing_status=Opportunity.STATUS_ACTIVE, is_active=True)
        .filter(Q(deadline__isnull=True) | Q(deadline__gte=today))
        .exclude(moderation_record__status__in=excluded_mod)
        .order_by("-created_at")
    )
    my_apps = Application.objects.filter(
        Q(opportunity__company_profile=company) | Q(opportunity__posted_by=request.user)
    ).select_related("opportunity").distinct()

    ctx.update(
        {
            "total_jobs": my_jobs.count(),
            "active_jobs": active_job_qs.count(),
            "active_job_list": active_job_qs[:10],
            "draft_jobs": my_jobs.filter(listing_status=Opportunity.STATUS_DRAFT).count(),
            "total_internships": my_interns.count(),
            "active_internships": active_internship_qs.count(),
            "active_internship_list": active_internship_qs[:10],
            "total_applications": my_apps.count(),
            "pending_applications": my_apps.filter(status__in=["Pending", "Applied", "Submitted", "Under Review"]).count(),
            "shortlisted_candidates": my_apps.filter(status__in=["Shortlisted", "Interview Scheduled"]).count(),
            "selected_candidates": my_apps.filter(status="Selected").count(),
            "rejected_applications": my_apps.filter(status="Rejected").count(),
            "recent_jobs": my_opps.order_by("-created_at")[:5],
            "recent_applications": my_apps.order_by("-created_at")[:5],
            "latest_notifications": CompanyNotification.objects.filter(company=request.user)[:5],
            **_chart_data_for_company(request.user),
        }
    )
    return render(request, "companyapp/dashboard.html", ctx)


# ---------------------------------------------------------------------------
# 2. Company Profile (View & Edit)
# ---------------------------------------------------------------------------
@company_required
def company_profile_view(request):
    ctx = _base_context(request, "company_profile")
    ctx["total_posted"] = Opportunity.objects.filter(posted_by=request.user).count()
    return render(request, "companyapp/company_profile.html", ctx)


@company_required
def edit_company_profile_view(request):
    ctx = _base_context(request, "company_profile")
    company: CompanyProfile = ctx["company"]
    profile: UserProfile = ctx["user_profile"]

    if request.method == "POST":
        form = CompanyProfileForm(request.POST, request.FILES, instance=company)
        if form.is_valid():
            saved = form.save(commit=False)
            saved.profile_completed = True
            saved.save()
            # Keep UserProfile summary & all linked Opportunity company names in sync automatically
            profile.company_name = saved.company_name
            profile.location = saved.location
            profile.profile_completed = True
            profile.save(update_fields=["company_name", "location", "profile_completed", "updated_at"])
            Opportunity.objects.filter(Q(company_profile=saved) | Q(posted_by=request.user)).update(
                company_profile=saved,
                company=saved.company_name,
            )
            messages.success(request, "Company profile saved successfully!")
            return redirect("companyapp:dashboard")
        messages.error(request, "Please correct the highlighted errors.")
    else:
        form = CompanyProfileForm(instance=company)

    ctx["form"] = form
    return render(request, "companyapp/edit_company_profile.html", ctx)


# ---------------------------------------------------------------------------
# 3 & 4. Post / Edit Jobs & Internships
# ---------------------------------------------------------------------------
@company_required
def post_job_view(request):
    ctx = _base_context(request, "post_job")
    company: CompanyProfile = ctx["company"]
    if not ctx["company_is_approved"]:
        messages.error(
            request,
            f"Your company account status is '{ctx['company_verification_status']}'. "
            "You can publish jobs once an administrator approves your company.",
        )
        return redirect("companyapp:dashboard")

    if request.method == "POST":
        form = JobForm(request.POST)
        if form.is_valid():
            opp = form.save(commit=False)
            opp.opportunity_type = Opportunity.TYPE_JOB
            opp.company_profile = company
            opp.company = company.company_name
            opp.posted_by = request.user
            opp.is_sample = False
            opp.is_active = (opp.listing_status == Opportunity.STATUS_ACTIVE)
            opp.save()
            from accountapp.auth_tracking import record_activity
            record_activity(
                request.user,
                "Job Posted",
                f"Posted job '{opp.title}' ({opp.listing_status}).",
                role=UserProfile.ROLE_RECRUITER,
                related_object_type="Opportunity",
                related_object_id=opp.id,
            )
            from accountapp.email_service import send_job_posted_email
            send_job_posted_email(opp)
            messages.success(request, f"Job '{opp.title}' saved as {opp.listing_status}.")
            return redirect("companyapp:manage_jobs")
        messages.error(request, "Please fix the errors below.")
    else:
        form = JobForm(initial={"location": company.location, "listing_status": Opportunity.STATUS_ACTIVE})

    ctx.update({"form": form, "is_edit": False})
    return render(request, "companyapp/post_job.html", ctx)


@company_required
def edit_job_view(request, slug: str):
    opp = get_object_or_404(Opportunity, slug=slug, posted_by=request.user, opportunity_type=Opportunity.TYPE_JOB)
    ctx = _base_context(request, "manage_jobs")

    if request.method == "POST":
        form = JobForm(request.POST, instance=opp)
        if form.is_valid():
            saved = form.save(commit=False)
            saved.is_active = (saved.listing_status == Opportunity.STATUS_ACTIVE)
            saved.save()
            from accountapp.auth_tracking import record_activity
            record_activity(
                request.user,
                "Job Updated",
                f"Updated job '{saved.title}' ({saved.listing_status}).",
                role=UserProfile.ROLE_RECRUITER,
                related_object_type="Opportunity",
                related_object_id=saved.id,
            )
            messages.success(request, f"Updated job '{saved.title}'.")
            return redirect("companyapp:manage_jobs")
        messages.error(request, "Please fix the errors below.")
    else:
        form = JobForm(instance=opp)

    ctx.update({"form": form, "is_edit": True, "opportunity": opp})
    return render(request, "companyapp/post_job.html", ctx)


@company_required
def post_internship_view(request):
    ctx = _base_context(request, "post_internship")
    company: CompanyProfile = ctx["company"]
    if not ctx["company_is_approved"]:
        messages.error(
            request,
            f"Your company account status is '{ctx['company_verification_status']}'. "
            "You can publish internships once an administrator approves your company.",
        )
        return redirect("companyapp:dashboard")

    if request.method == "POST":
        form = InternshipForm(request.POST)
        if form.is_valid():
            opp = form.save(commit=False)
            opp.opportunity_type = Opportunity.TYPE_INTERNSHIP
            opp.company_profile = company
            opp.company = company.company_name
            opp.posted_by = request.user
            opp.is_sample = False
            opp.is_active = (opp.listing_status == Opportunity.STATUS_ACTIVE)
            opp.save()
            from accountapp.auth_tracking import record_activity
            record_activity(
                request.user,
                "Internship Posted",
                f"Posted internship '{opp.title}' ({opp.listing_status}).",
                role=UserProfile.ROLE_RECRUITER,
                related_object_type="Opportunity",
                related_object_id=opp.id,
            )
            from accountapp.email_service import send_job_posted_email
            send_job_posted_email(opp)
            messages.success(request, f"Internship '{opp.title}' saved as {opp.listing_status}.")
            return redirect("companyapp:manage_internships")
        messages.error(request, "Please fix the errors below.")
    else:
        form = InternshipForm(initial={"location": company.location, "listing_status": Opportunity.STATUS_ACTIVE})

    ctx.update({"form": form, "is_edit": False})
    return render(request, "companyapp/post_internship.html", ctx)


@company_required
def edit_internship_view(request, slug: str):
    opp = get_object_or_404(Opportunity, slug=slug, posted_by=request.user, opportunity_type=Opportunity.TYPE_INTERNSHIP)
    ctx = _base_context(request, "manage_internships")

    if request.method == "POST":
        form = InternshipForm(request.POST, instance=opp)
        if form.is_valid():
            saved = form.save(commit=False)
            saved.is_active = (saved.listing_status == Opportunity.STATUS_ACTIVE)
            saved.save()
            from accountapp.auth_tracking import record_activity
            record_activity(
                request.user,
                "Internship Updated",
                f"Updated internship '{saved.title}' ({saved.listing_status}).",
                role=UserProfile.ROLE_RECRUITER,
                related_object_type="Opportunity",
                related_object_id=saved.id,
            )
            messages.success(request, f"Updated internship '{saved.title}'.")
            return redirect("companyapp:manage_internships")
        messages.error(request, "Please fix the errors below.")
    else:
        form = InternshipForm(instance=opp)

    ctx.update({"form": form, "is_edit": True, "opportunity": opp})
    return render(request, "companyapp/post_internship.html", ctx)


# ---------------------------------------------------------------------------
# 5 & 6. Manage Jobs & Manage Internships (Search, Filter, Pagination, Actions)
# ---------------------------------------------------------------------------
def _manage_listings(request, opp_type: str, active_menu: str, template: str):
    ctx = _base_context(request, active_menu)
    qs = (
        Opportunity.objects.filter(posted_by=request.user, opportunity_type=opp_type)
        .annotate(applicant_count=Count("applications"))
        .order_by("-created_at")
    )
    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(location__icontains=q) | Q(skills__icontains=q))
    if status_filter:
        qs = qs.filter(listing_status=status_filter)

    paginator = Paginator(qs, 8)
    page_obj = paginator.get_page(request.GET.get("page"))
    ctx.update({"page_obj": page_obj, "q": q, "status_filter": status_filter})
    return render(request, template, ctx)


@company_required
def manage_jobs_view(request):
    return _manage_listings(request, Opportunity.TYPE_JOB, "manage_jobs", "companyapp/manage_jobs.html")


@company_required
def manage_internships_view(request):
    return _manage_listings(request, Opportunity.TYPE_INTERNSHIP, "manage_internships", "companyapp/manage_internships.html")


@company_required
def listing_detail_view(request, slug: str):
    opp = get_object_or_404(Opportunity, slug=slug, posted_by=request.user)
    ctx = _base_context(request, "manage_jobs" if opp.opportunity_type == "job" else "manage_internships")
    ctx.update({
        "opportunity": opp,
        "applications": opp.applications.order_by("-created_at"),
    })
    return render(request, "companyapp/listing_detail.html", ctx)


@company_required
@require_POST
def update_listing_status_view(request, slug: str):
    opp = get_object_or_404(Opportunity, slug=slug, posted_by=request.user)
    new_status = request.POST.get("status", "").strip()
    if new_status in (Opportunity.STATUS_ACTIVE, Opportunity.STATUS_DRAFT, Opportunity.STATUS_CLOSED):
        opp.listing_status = new_status
        opp.is_active = (new_status == Opportunity.STATUS_ACTIVE)
        opp.save(update_fields=["listing_status", "is_active", "updated_at"])
        messages.success(request, f"'{opp.title}' status changed to {new_status}.")
    return redirect("companyapp:manage_jobs" if opp.opportunity_type == "job" else "companyapp:manage_internships")


@company_required
@require_POST
def delete_listing_view(request, slug: str):
    opp = get_object_or_404(Opportunity, slug=slug, posted_by=request.user)
    opp_type = opp.opportunity_type
    title = opp.title
    opp.delete()
    messages.success(request, f"Deleted '{title}'.")
    return redirect("companyapp:manage_jobs" if opp_type == "job" else "companyapp:manage_internships")


# ---------------------------------------------------------------------------
# 7. Applications / Applicants
# ---------------------------------------------------------------------------
@company_required
def applications_view(request):
    ctx = _base_context(request, "applications")
    company: CompanyProfile = ctx["company"]
    qs = (
        Application.objects.filter(
            Q(opportunity__company_profile=company) | Q(opportunity__posted_by=request.user)
        )
        .select_related("opportunity", "applicant", "applicant__profile")
        .distinct()
        .order_by("-created_at")
    )
    q = request.GET.get("q", "").strip()
    job_slug = request.GET.get("job", "").strip()
    status_filter = request.GET.get("status", "").strip()
    date_filter = request.GET.get("date", "").strip()

    if q:
        qs = qs.filter(Q(full_name__icontains=q) | Q(email__icontains=q) | Q(opportunity__title__icontains=q))
    if job_slug:
        qs = qs.filter(opportunity__slug=job_slug)
    if status_filter:
        qs = qs.filter(status__iexact=status_filter)
    if date_filter:
        qs = qs.filter(created_at__date=date_filter)

    paginator = Paginator(qs, 10)
    page_obj = paginator.get_page(request.GET.get("page"))

    ctx.update(
        {
            "page_obj": page_obj,
            "my_listings": Opportunity.objects.filter(posted_by=request.user),
            "statuses": [s[0] for s in Application.STATUS_CHOICES],
            "q": q,
            "job_slug": job_slug,
            "status_filter": status_filter,
            "date_filter": date_filter,
        }
    )
    return render(request, "companyapp/applications.html", ctx)


@company_required
def application_detail_view(request, pk: int):
    ctx = _base_context(request, "applications")
    company: CompanyProfile = ctx["company"]
    app_obj = get_object_or_404(
        Application.objects.select_related("opportunity", "applicant").filter(
            Q(opportunity__company_profile=company) | Q(opportunity__posted_by=request.user)
        ).distinct(),
        pk=pk,
    )
    student_profile = UserProfile.objects.filter(user=app_obj.applicant).first() if app_obj.applicant else None
    student_details = StudentDetails.objects.filter(user=app_obj.applicant).first() if app_obj.applicant else None
    student_resume = Resume.objects.filter(user=app_obj.applicant).first() if app_obj.applicant else None
    ctx.update(
        {
            "application": app_obj,
            "student_profile": student_profile,
            "student_details": student_details,
            "student_resume": student_resume,
            "statuses": [s[0] for s in Application.STATUS_CHOICES],
        }
    )
    return render(request, "companyapp/application_detail.html", ctx)


@company_required
@require_POST
def update_application_status_view(request, pk: int):
    company = CompanyProfile.objects.filter(user=request.user).first()
    app_obj = get_object_or_404(
        Application.objects.select_related("opportunity", "applicant").filter(
            Q(opportunity__company_profile=company) | Q(opportunity__posted_by=request.user)
        ).distinct(),
        pk=pk,
    )
    new_status = request.POST.get("status", "").strip()
    if new_status in dict(Application.STATUS_CHOICES):
        app_obj.status = new_status
        app_obj.save(update_fields=["status", "updated_at"])
        from accountapp.auth_tracking import record_activity
        record_activity(
            request.user,
            "Application Status Updated",
            f"Updated {app_obj.full_name}'s status to '{new_status}' for '{app_obj.opportunity.title}'.",
            role=UserProfile.ROLE_RECRUITER,
            related_object_type="Application",
            related_object_id=app_obj.pk,
        )
        from accountapp.email_service import send_application_status_email
        send_application_status_email(app_obj)
        if app_obj.applicant:
            StudentNotification.objects.create(
                user=app_obj.applicant,
                title=f"Application Update: {app_obj.opportunity.title}",
                message=f"Your application status at {app_obj.opportunity.company} is now '{new_status}'.",
                category=StudentNotification.CATEGORY_APPLICATION,
                link_url=reverse("studentapp:my_applications"),
            )
        CompanyNotification.objects.create(
            company=request.user,
            title=f"Status Updated: {app_obj.full_name}",
            message=f"Moved {app_obj.full_name} to '{new_status}' for {app_obj.opportunity.title}.",
            category=CompanyNotification.CATEGORY_STATUS,
            link_url=reverse("companyapp:application_detail", args=[app_obj.pk]),
        )
        messages.success(request, f"Updated {app_obj.full_name}'s status to '{new_status}'.")
    return redirect(request.POST.get("next") or reverse("companyapp:application_detail", args=[app_obj.pk]))


# ---------------------------------------------------------------------------
# 8. Find Candidates & Resume Download
# ---------------------------------------------------------------------------
@company_required
def find_candidates_view(request):
    ctx = _base_context(request, "find_candidates")
    students = _visible_student_users_qs().select_related("profile", "student_details", "resume")

    q = request.GET.get("q", "").strip()
    skills = request.GET.get("skills", "").strip()
    qualification = request.GET.get("qualification", "").strip()
    location = request.GET.get("location", "").strip()

    if q:
        students = students.filter(
            Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(username__icontains=q) | Q(email__icontains=q)
        )
    if skills:
        students = students.filter(Q(profile__skills__icontains=skills) | Q(student_details__soft_skills__icontains=skills))
    if qualification:
        students = students.filter(Q(profile__degree__icontains=qualification) | Q(student_details__branch__icontains=qualification))
    if location:
        students = students.filter(Q(profile__location__icontains=location) | Q(student_details__city__icontains=location))

    paginator = Paginator(students.order_by("first_name", "username"), 9)
    ctx.update(
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "q": q,
            "skills": skills,
            "qualification": qualification,
            "location": location,
        }
    )
    return render(request, "companyapp/find_candidates.html", ctx)


@company_required
def candidate_detail_view(request, user_id: int):
    ctx = _base_context(request, "find_candidates")
    applied_to_me = Application.objects.filter(
        opportunity__posted_by=request.user, applicant_id=user_id
    ).exists()
    allowed_qs = _visible_student_users_qs()
    if applied_to_me:
        student = get_object_or_404(User, pk=user_id, profile__role=UserProfile.ROLE_STUDENT)
    else:
        student = get_object_or_404(allowed_qs, pk=user_id)

    from studentapp.models import Certificate, MockInterviewSession
    can_view_mock = not StudentSettings.objects.filter(user=student, profile_visible_to_recruiters=False).exists()
    shared_certs = (
        Certificate.objects.filter(user=student).select_related("verification", "admin_review")[:6]
        if can_view_mock
        else []
    )
    ctx.update(
        {
            "student": student,
            "student_profile": UserProfile.objects.filter(user=student).first(),
            "student_details": StudentDetails.objects.filter(user=student).first(),
            "student_resume": Resume.objects.filter(user=student).first(),
            "recruiter_notes": student.notes_from_recruiters.filter(company=request.user),
            "mock_sessions": MockInterviewSession.objects.filter(user=student, status="completed")[:3] if can_view_mock else [],
            "shared_certificates": shared_certs,
        }
    )
    return render(request, "companyapp/candidate_detail.html", ctx)


@company_required
def download_candidate_resume_view(request, user_id: int):
    applied_to_me = Application.objects.filter(
        opportunity__posted_by=request.user, applicant_id=user_id
    ).exists()
    if applied_to_me:
        student = get_object_or_404(User, pk=user_id, profile__role=UserProfile.ROLE_STUDENT)
    else:
        student = get_object_or_404(_visible_student_users_qs(), pk=user_id)

    resume = Resume.objects.filter(user=student).first()
    if not resume:
        messages.error(request, "This candidate has not saved a resume yet.")
        return redirect("companyapp:candidate_detail", user_id=user_id)

    extra = StudentResumeExtra.objects.filter(resume=resume).first()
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
    safe_name = re.sub(r"[^A-Za-z0-9_-]", "_", resume.full_name or student.username)
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{safe_name}_Resume.pdf"'
    return response


# ---------------------------------------------------------------------------
# 9. Interview Management
# ---------------------------------------------------------------------------
@company_required
def interviews_view(request):
    ctx = _base_context(request, "interviews")
    interviews = Interview.objects.filter(company=request.user).select_related("student", "opportunity")
    ctx.update(
        {
            "interviews": interviews,
            "statuses": [s[0] for s in Interview.STATUS_CHOICES],
        }
    )
    return render(request, "companyapp/interviews.html", ctx)


@company_required
def schedule_interview_view(request):
    ctx = _base_context(request, "interviews")
    student_qs = User.objects.filter(profile__role=UserProfile.ROLE_STUDENT, is_active=True)

    initial = {}
    app_id = request.GET.get("application")
    linked_app = None
    if app_id and app_id.isdigit():
        linked_app = Application.objects.filter(pk=int(app_id), opportunity__posted_by=request.user).first()
        if linked_app and linked_app.applicant:
            initial = {"student": linked_app.applicant, "opportunity": linked_app.opportunity}

    if request.method == "POST":
        form = InterviewForm(request.POST, company_user=request.user, student_qs=student_qs)
        if form.is_valid():
            iv = form.save(commit=False)
            iv.company = request.user
            matching_app = Application.objects.filter(opportunity=iv.opportunity, applicant=iv.student).first()
            iv.application = matching_app
            iv.save()
            room_url = reverse("companyapp:video_room", args=[iv.room_token])
            if iv.mode == Interview.MODE_ONLINE and not iv.meeting_link:
                iv.meeting_link = request.build_absolute_uri(room_url)
                iv.save(update_fields=["meeting_link", "updated_at"])
            from accountapp.email_service import send_interview_scheduled_email
            send_interview_scheduled_email(iv)
            if matching_app:
                matching_app.status = Application.STATUS_INTERVIEW
                matching_app.save(update_fields=["status", "updated_at"])
            StudentNotification.objects.create(
                user=iv.student,
                title=f"Interview Scheduled: {iv.opportunity.title}",
                message=(
                    f"{ctx['company'].company_name} scheduled a {iv.mode} interview on "
                    f"{iv.interview_date.strftime('%d %b %Y')} at {iv.interview_time.strftime('%H:%M')}."
                ),
                category=StudentNotification.CATEGORY_INTERVIEW,
                link_url=room_url if iv.mode == Interview.MODE_ONLINE else reverse("studentapp:my_applications"),
            )
            messages.success(request, f"Interview scheduled for {iv.student.get_full_name() or iv.student.username}!")
            return redirect("companyapp:interviews")
        messages.error(request, "Please fix the interview details below.")
    else:
        form = InterviewForm(company_user=request.user, student_qs=student_qs, initial=initial)

    ctx.update({"form": form, "is_edit": False})
    return render(request, "companyapp/schedule_interview.html", ctx)


@company_required
def edit_interview_view(request, pk: int):
    iv = get_object_or_404(Interview, pk=pk, company=request.user)
    ctx = _base_context(request, "interviews")
    student_qs = User.objects.filter(profile__role=UserProfile.ROLE_STUDENT, is_active=True)

    if request.method == "POST":
        form = InterviewForm(request.POST, instance=iv, company_user=request.user, student_qs=student_qs)
        if form.is_valid():
            saved = form.save()
            room_url = reverse("companyapp:video_room", args=[saved.room_token])
            if saved.mode == Interview.MODE_ONLINE and not saved.meeting_link:
                saved.meeting_link = request.build_absolute_uri(room_url)
                saved.save(update_fields=["meeting_link", "updated_at"])
            StudentNotification.objects.create(
                user=saved.student,
                title=f"Interview Updated: {saved.opportunity.title}",
                message=(
                    f"Your interview for {saved.opportunity.title} is updated to "
                    f"{saved.interview_date.strftime('%d %b %Y')} at {saved.interview_time.strftime('%H:%M')} ({saved.status})."
                ),
                category=StudentNotification.CATEGORY_INTERVIEW,
                link_url=room_url if saved.mode == Interview.MODE_ONLINE else reverse("studentapp:my_applications"),
            )
            messages.success(request, "Interview updated and student notified.")
            return redirect("companyapp:interviews")
    else:
        form = InterviewForm(instance=iv, company_user=request.user, student_qs=student_qs)

    ctx.update({"form": form, "is_edit": True, "interview": iv})
    return render(request, "companyapp/schedule_interview.html", ctx)


@company_required
@require_POST
def update_interview_status_view(request, pk: int):
    iv = get_object_or_404(Interview, pk=pk, company=request.user)
    new_status = request.POST.get("status", "").strip()
    if new_status in dict(Interview.STATUS_CHOICES):
        iv.status = new_status
        iv.save(update_fields=["status", "updated_at"])
        StudentNotification.objects.create(
            user=iv.student,
            title=f"Interview Status: {iv.opportunity.title}",
            message=f"Your interview status is now '{new_status}'.",
            category=StudentNotification.CATEGORY_INTERVIEW,
            link_url=reverse("studentapp:my_applications"),
        )
        messages.success(request, f"Interview marked as '{new_status}'.")
    return redirect("companyapp:interviews")


@company_required
@require_POST
def cancel_interview_view(request, pk: int):
    iv = get_object_or_404(Interview, pk=pk, company=request.user)
    iv.status = Interview.STATUS_CANCELLED
    iv.save(update_fields=["status", "updated_at"])
    StudentNotification.objects.create(
        user=iv.student,
        title=f"Interview Cancelled: {iv.opportunity.title}",
        message=f"Your interview with {iv.opportunity.company} on {iv.interview_date.strftime('%d %b %Y')} was cancelled.",
        category=StudentNotification.CATEGORY_INTERVIEW,
        link_url=reverse("studentapp:my_applications"),
    )
    messages.info(request, "Interview cancelled and student notified.")
    return redirect("companyapp:interviews")


# ---------------------------------------------------------------------------
# 10. Reports & Analytics
# ---------------------------------------------------------------------------
@company_required
def reports_view(request):
    ctx = _base_context(request, "reports")
    my_opps = Opportunity.objects.filter(posted_by=request.user)
    my_apps = Application.objects.filter(opportunity__posted_by=request.user)
    total_apps = my_apps.count()
    shortlisted = my_apps.filter(status__in=["Shortlisted", "Interview Scheduled"]).count()
    selected = my_apps.filter(status="Selected").count()
    rejected = my_apps.filter(status="Rejected").count()

    ctx.update(
        {
            "total_jobs": my_opps.filter(opportunity_type=Opportunity.TYPE_JOB).count(),
            "total_internships": my_opps.filter(opportunity_type=Opportunity.TYPE_INTERNSHIP).count(),
            "total_applications": total_apps,
            "shortlisted": shortlisted,
            "selected": selected,
            "rejected": rejected,
            "shortlist_rate": round((shortlisted / total_apps) * 100, 1) if total_apps else 0,
            "hire_rate": round((selected / total_apps) * 100, 1) if total_apps else 0,
            **_chart_data_for_company(request.user),
        }
    )
    return render(request, "companyapp/reports.html", ctx)


# ---------------------------------------------------------------------------
# 11. Notifications
# ---------------------------------------------------------------------------
@company_required
def notifications_view(request):
    ctx = _base_context(request, "notifications")
    ctx["notifications"] = CompanyNotification.objects.filter(company=request.user)
    return render(request, "companyapp/notifications.html", ctx)


@company_required
@require_POST
def notification_mark_read_view(request, pk: int):
    notif = get_object_or_404(CompanyNotification, pk=pk, company=request.user)
    notif.is_read = True
    notif.save(update_fields=["is_read"])
    return redirect("companyapp:notifications")


@company_required
@require_POST
def notifications_mark_all_read_view(request):
    CompanyNotification.objects.filter(company=request.user, is_read=False).update(is_read=True)
    messages.success(request, "All notifications marked as read.")
    return redirect("companyapp:notifications")


# ---------------------------------------------------------------------------
# 12. Settings & Logout
# ---------------------------------------------------------------------------
@company_required
def settings_view(request):
    ctx = _base_context(request, "settings")
    prefs: CompanySettings = ctx["company_settings"]
    pw_form = PasswordChangeForm(user=request.user)

    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "account":
            first_name = request.POST.get("first_name", "").strip()
            last_name = request.POST.get("last_name", "").strip()
            new_email = request.POST.get("email", "").strip().lower()
            if not first_name or "@" not in new_email:
                messages.error(request, "Please provide a valid name and email address.")
            elif User.objects.filter(email__iexact=new_email).exclude(pk=request.user.pk).exists():
                messages.error(request, "Email is already registered to another account.")
            else:
                request.user.first_name = first_name
                request.user.last_name = last_name
                request.user.email = new_email
                request.user.save(update_fields=["first_name", "last_name", "email"])
                messages.success(request, "Account details updated.")
                return redirect("companyapp:settings")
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
                return redirect("companyapp:settings")
            messages.error(request, "Please fix the password errors below.")
        elif action == "preferences":
            prefs.email_on_application = request.POST.get("email_on_application") == "on"
            prefs.interview_alerts = request.POST.get("interview_alerts") == "on"
            prefs.deadline_reminders = request.POST.get("deadline_reminders") == "on"
            prefs.save()
            messages.success(request, "Notification preferences updated.")
            return redirect("companyapp:settings")

    ctx["pw_form"] = pw_form
    return render(request, "companyapp/settings.html", ctx)


@require_POST
def company_logout_view(request):
    from accountapp.security import deactivate_current_session
    deactivate_current_session(request, request.user)
    logout(request)
    messages.info(request, "You have been logged out securely.")
    return redirect("accountapp:home")
