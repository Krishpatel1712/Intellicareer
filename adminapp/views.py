"""Complete Admin & Platform Management HTML views (12 dedicated sidebar modules)."""

from __future__ import annotations

import csv
from functools import wraps
import io
import json

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import add_never_cache_headers, never_cache
from django.views.decorators.http import require_POST

from accountapp.models import Application, JobCategory, Opportunity, UserProfile
from companyapp.models import CompanyProfile
from studentapp.models import Certificate, Education, Experience, StudentDetails, UploadedResume

from .forms import AdminCompanyEditForm, AdminOpportunityForm, AdminStudentEditForm, DirectoryCompanyForm
from .models import (
    AdminActivityLog,
    AdminNotification,
    CertificateReviewRecord,
    CompanyVerificationRecord,
    ContentReport,
    DirectoryCompany,
    JobModerationRecord,
)
from .utils import (
    build_report_rows,
    compute_admin_metrics,
    is_admin_user,
    log_admin_action,
    notify_user,
    rows_to_csv_bytes,
    rows_to_pdf_bytes,
)


def admin_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.info(request, "Your session has ended or you are not signed in. Please sign in to AdminApp.")
            resp = redirect(f"/adminapp/?next={request.path}")
            add_never_cache_headers(resp)
            return resp
        if not is_admin_user(request.user):
            messages.error(request, "Admin access is required for Platform Management.")
            profile = UserProfile.objects.filter(user=request.user).first()
            if profile and profile.role == UserProfile.ROLE_RECRUITER:
                resp = redirect("companyapp:dashboard")
            else:
                resp = redirect("studentapp:dashboard")
            add_never_cache_headers(resp)
            return resp
        resp = view_func(request, *args, **kwargs)
        # Prevent browser back-button caching after logout
        add_never_cache_headers(resp)
        resp["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp["Pragma"] = "no-cache"
        resp["Expires"] = "0"
        return resp

    return _wrapped


@never_cache
def admin_login_view(request):
    """Dedicated secure AdminApp login page at /adminapp/.

    Never auto-redirects away on GET just because a session exists in another tab.
    """
    already_admin_signed_in = request.user.is_authenticated and is_admin_user(request.user)
    non_admin_signed_in = request.user.is_authenticated and not is_admin_user(request.user)
    identifier = ""
    next_url = request.GET.get("next", "") or request.POST.get("next", "")

    if request.method == "POST":
        identifier = (request.POST.get("email") or request.POST.get("username") or "").strip()
        password = request.POST.get("password", "")

        if not identifier or not password:
            messages.error(request, "Please enter both your email address and password.")
        else:
            email_valid = True
            if "@" in identifier:
                try:
                    validate_email(identifier)
                except ValidationError:
                    email_valid = False

            if not email_valid:
                messages.error(request, "Invalid email or password.")
            else:
                username_to_auth = identifier
                matched_user = User.objects.filter(email__iexact=identifier).first()
                if matched_user:
                    username_to_auth = matched_user.username

                user = authenticate(request, username=username_to_auth, password=password)
                from accountapp.auth_tracking import record_login_event
                from accountapp.models import LoginHistory
                if user is None:
                    record_login_event(request, matched_user, attempted_email=identifier, method=LoginHistory.METHOD_EMAIL, status=LoginHistory.STATUS_FAILED)
                    messages.error(request, "Invalid email or password.")
                elif not user.is_active:
                    record_login_event(request, user, attempted_email=identifier, method=LoginHistory.METHOD_EMAIL, status=LoginHistory.STATUS_FAILED)
                    messages.error(request, "This admin account is deactivated. Contact a superuser.")
                elif not is_admin_user(user):
                    record_login_event(request, user, attempted_email=identifier, method=LoginHistory.METHOD_EMAIL, status=LoginHistory.STATUS_FAILED)
                    messages.error(
                        request,
                        "Access denied: Only authorized Admin or Staff accounts can log in to AdminApp.",
                    )
                else:
                    from accountapp.security import register_user_session
                    remember_me = request.POST.get("remember_me") == "on"
                    login(request, user)
                    register_user_session(request, user, login_method=LoginHistory.METHOD_EMAIL, remember_me=remember_me)
                    record_login_event(request, user, attempted_email=identifier, method=LoginHistory.METHOD_EMAIL, status=LoginHistory.STATUS_SUCCESS)
                    log_admin_action(user, "admin_login", "user", user.id, user.username, "Admin signed in to AdminApp.")
                    if next_url and next_url.startswith("/adminapp/"):
                        return redirect(next_url)
                    return redirect("adminapp:dashboard")

    resp = render(
        request,
        "adminapp/login.html",
        {
            "identifier": identifier,
            "next_url": next_url,
            "already_admin_signed_in": already_admin_signed_in,
            "non_admin_signed_in": non_admin_signed_in,
        },
    )
    add_never_cache_headers(resp)
    return resp


def _base_ctx(request, active_menu: str) -> dict:
    return {
        "active_menu": active_menu,
        "admin_display_name": request.user.get_full_name() or request.user.username,
        "unread_admin_notifs": AdminNotification.objects.filter(is_read=False).count(),
        "pending_companies_count": max(
            0,
            CompanyProfile.objects.count()
            - CompanyVerificationRecord.objects.exclude(status=CompanyVerificationRecord.STATUS_PENDING).count(),
        ),
        "open_reports_count": ContentReport.objects.filter(
            status__in=[ContentReport.STATUS_OPEN, ContentReport.STATUS_REVIEW]
        ).count(),
        "pending_certs_count": max(
            0,
            Certificate.objects.count()
            - CertificateReviewRecord.objects.exclude(status=CertificateReviewRecord.STATUS_PENDING).count(),
        ),
    }


@admin_required
def dashboard_view(request):
    ctx = _base_ctx(request, "dashboard")
    preset = request.GET.get("preset", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    metrics = compute_admin_metrics(date_from, date_to, preset=preset)
    ctx.update({
        "metrics": metrics,
        "preset": preset,
        "charts_json": json.dumps(metrics["charts"]),
        "recent_students": UserProfile.objects.filter(role=UserProfile.ROLE_STUDENT).select_related("user").order_by("-user__date_joined")[:5],
        "recent_recruiters": UserProfile.objects.filter(role=UserProfile.ROLE_RECRUITER).select_related("user").order_by("-user__date_joined")[:5],
        "recent_jobs": Opportunity.objects.order_by("-created_at")[:5],
        "recent_apps": Application.objects.select_related("opportunity").order_by("-created_at")[:5],
        "recent_logs": AdminActivityLog.objects.select_related("admin_user")[:8],
    })
    return render(request, "adminapp/dashboard.html", ctx)


@admin_required
def students_view(request):
    ctx = _base_ctx(request, "students")
    if request.method == "POST":
        target = get_object_or_404(User, pk=request.POST.get("user_id"), profile__role=UserProfile.ROLE_STUDENT)
        action = request.POST.get("action", "toggle")
        if action == "activate":
            target.is_active = True
        elif action == "deactivate":
            target.is_active = False
        else:
            target.is_active = not target.is_active
        reason = request.POST.get("reason", "").strip()
        target.save(update_fields=["is_active"])
        st_lbl = "Activated" if target.is_active else "Deactivated"
        log_admin_action(request.user, f"student_{st_lbl.lower()}", "user", target.id, target.username, f"{st_lbl} student '{target.username}'." + (f" Reason: {reason}" if reason else ""))
        notify_user(target, f"Account {st_lbl}", f"Your student account was {st_lbl.lower()} by admin.")
        messages.success(request, f"{st_lbl} student '{target.username}'.")
        return redirect("adminapp:students")

    qs = User.objects.filter(profile__role=UserProfile.ROLE_STUDENT).select_related("profile", "student_details").order_by("-date_joined")
    q = request.GET.get("q", "").strip()
    active = request.GET.get("active", "").strip()
    course = request.GET.get("course", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    if q:
        qs = qs.filter(
            Q(username__icontains=q)
            | Q(email__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(profile__phone__icontains=q)
            | Q(profile__college__icontains=q)
            | Q(profile__degree__icontains=q)
            | Q(profile__skills__icontains=q)
        )
    if course:
        qs = qs.filter(Q(profile__degree__icontains=course) | Q(student_details__branch__icontains=course))
    if active == "1":
        qs = qs.filter(is_active=True)
    elif active == "0":
        qs = qs.filter(is_active=False)
    if date_from:
        qs = qs.filter(date_joined__date__gte=date_from)

    page_obj = Paginator(qs, 15).get_page(request.GET.get("page"))
    ctx.update({"page_obj": page_obj, "q": q, "course": course, "selected_active": active, "date_from": date_from})
    return render(request, "adminapp/students.html", ctx)


@admin_required
def student_detail_view(request, user_id: int):
    ctx = _base_ctx(request, "students")
    student = get_object_or_404(User.objects.select_related("profile"), pk=user_id, profile__role=UserProfile.ROLE_STUDENT)
    all_apps = Application.objects.filter(applicant=student).select_related("opportunity").order_by("-created_at")
    ctx.update({
        "student": student,
        "details": StudentDetails.objects.filter(user=student).first(),
        "educations": Education.objects.filter(user=student),
        "experiences": Experience.objects.filter(user=student),
        "resumes": UploadedResume.objects.filter(user=student)[:5],
        "applications": all_apps,
        "applied_jobs": all_apps.filter(opportunity__opportunity_type=Opportunity.TYPE_JOB),
        "applied_internships": all_apps.filter(opportunity__opportunity_type=Opportunity.TYPE_INTERNSHIP),
        "certificates": Certificate.objects.filter(user=student).select_related("verification", "admin_review")[:10],
    })
    return render(request, "adminapp/student_detail.html", ctx)


@admin_required
def recruiters_view(request):
    ctx = _base_ctx(request, "recruiters")
    if request.method == "POST":
        target = get_object_or_404(User, pk=request.POST.get("user_id"), profile__role=UserProfile.ROLE_RECRUITER)
        target.is_active = not target.is_active
        reason = request.POST.get("reason", "").strip()
        target.save(update_fields=["is_active"])
        st_lbl = "Activated" if target.is_active else "Deactivated"
        log_admin_action(request.user, f"recruiter_{st_lbl.lower()}", "user", target.id, target.username, f"{st_lbl} recruiter '{target.username}'." + (f" Reason: {reason}" if reason else ""))
        notify_user(target, f"Account {st_lbl}", f"Your recruiter account was {st_lbl.lower()} by admin.")
        messages.success(request, f"{st_lbl} recruiter '{target.username}'.")
        return redirect("adminapp:recruiters")

    qs = (
        User.objects.filter(profile__role=UserProfile.ROLE_RECRUITER)
        .select_related("profile", "company_profile", "company_profile__verification_record")
        .annotate(posted_jobs_cnt=Count("posted_opportunities", distinct=True))
        .order_by("-date_joined")
    )
    q = request.GET.get("q", "").strip()
    active = request.GET.get("active", "").strip()
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(email__icontains=q) | Q(first_name__icontains=q) | Q(profile__company_name__icontains=q))
    if active == "1":
        qs = qs.filter(is_active=True)
    elif active == "0":
        qs = qs.filter(is_active=False)

    page_obj = Paginator(qs, 15).get_page(request.GET.get("page"))
    ctx.update({"page_obj": page_obj, "q": q, "selected_active": active})
    return render(request, "adminapp/recruiters.html", ctx)


@admin_required
def users_view(request):
    """Complete database-backed User Management & Authentication History console."""
    from accountapp.models import LoginHistory, RegistrationHistory

    ctx = _base_ctx(request, "users")
    if request.method == "POST":
        target = get_object_or_404(User, pk=request.POST.get("user_id"))
        if target.id == request.user.id:
            messages.error(request, "You cannot deactivate your own active Admin account.")
        else:
            target.is_active = not target.is_active
            target.save(update_fields=["is_active"])
            st_lbl = "Activated" if target.is_active else "Deactivated"
            log_admin_action(request.user, f"user_{st_lbl.lower()}", "user", target.id, target.username, f"{st_lbl} user '{target.username}'.")
            messages.success(request, f"{st_lbl} user '{target.username}'.")
        return redirect("adminapp:users")

    all_users = User.objects.all()
    all_profiles = UserProfile.objects.all()
    stats = {
        "total_users": all_users.count(),
        "total_students": all_profiles.filter(role=UserProfile.ROLE_STUDENT).count(),
        "total_companies": CompanyProfile.objects.count(),
        "total_recruiters": all_profiles.filter(role=UserProfile.ROLE_RECRUITER).count(),
        "total_google_users": all_profiles.filter(is_google_account=True).count(),
        "google_students": all_profiles.filter(is_google_account=True, role=UserProfile.ROLE_STUDENT).count(),
        "google_companies": all_profiles.filter(is_google_account=True, role=UserProfile.ROLE_RECRUITER).count(),
        "total_email_users": all_profiles.filter(registration_method=UserProfile.METHOD_EMAIL).count(),
        "active_users": all_users.filter(is_active=True).count(),
        "inactive_users": all_users.filter(is_active=False).count(),
        "pending_companies": CompanyVerificationRecord.objects.filter(status=CompanyVerificationRecord.STATUS_PENDING).count(),
        "approved_companies": CompanyVerificationRecord.objects.filter(status=CompanyVerificationRecord.STATUS_APPROVED).count(),
        "rejected_companies": CompanyVerificationRecord.objects.filter(status=CompanyVerificationRecord.STATUS_REJECTED).count(),
    }

    qs = User.objects.select_related("profile", "registration_record").order_by("-date_joined")
    q = request.GET.get("q", "").strip()
    role_f = request.GET.get("role", "").strip().lower()
    method_f = request.GET.get("method", "").strip().lower()
    active_f = request.GET.get("active", "").strip()

    if q:
        qs = qs.filter(
            Q(username__icontains=q)
            | Q(email__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(profile__full_name__icontains=q)
            | Q(profile__phone__icontains=q)
        )
    if role_f in {UserProfile.ROLE_STUDENT, UserProfile.ROLE_RECRUITER, UserProfile.ROLE_ADMIN}:
        qs = qs.filter(profile__role=role_f)
    if method_f == UserProfile.METHOD_GOOGLE:
        qs = qs.filter(Q(profile__registration_method=UserProfile.METHOD_GOOGLE) | Q(profile__is_google_account=True))
    elif method_f == UserProfile.METHOD_EMAIL:
        qs = qs.filter(profile__registration_method=UserProfile.METHOD_EMAIL)
    if active_f == "1":
        qs = qs.filter(is_active=True)
    elif active_f == "0":
        qs = qs.filter(is_active=False)

    page_obj = Paginator(qs, 20).get_page(request.GET.get("page"))
    ctx.update({
        "stats": stats,
        "page_obj": page_obj,
        "recent_users": User.objects.select_related("profile").order_by("-date_joined")[:5],
        "recent_logins": LoginHistory.objects.select_related("user").order_by("-created_at")[:8],
        "q": q,
        "selected_role": role_f,
        "selected_method": method_f,
        "selected_active": active_f,
    })
    return render(request, "adminapp/users.html", ctx)


@admin_required
def user_detail_view(request, user_id: int):
    """Detailed view of a registered user, linked Google account, and LoginHistory (never shows secrets/passwords)."""
    from accountapp.models import LoginHistory, RegistrationHistory, SocialAccount

    ctx = _base_ctx(request, "users")
    target = get_object_or_404(User.objects.select_related("profile"), pk=user_id)
    profile = getattr(target, "profile", None)
    social_accounts = SocialAccount.objects.filter(user=target)
    reg_record = RegistrationHistory.objects.filter(user=target).first()
    login_history = LoginHistory.objects.filter(Q(user=target) | Q(attempted_email__iexact=target.email)).order_by("-created_at")[:50]

    ctx.update({
        "target_user": target,
        "profile": profile,
        "social_accounts": social_accounts,
        "reg_record": reg_record,
        "login_history": login_history,
        "company_profile": CompanyProfile.objects.filter(user=target).first(),
    })
    return render(request, "adminapp/user_detail.html", ctx)


@admin_required
def companies_view(request):
    ctx = _base_ctx(request, "companies")
    if request.method == "POST":
        cp = get_object_or_404(CompanyProfile.objects.select_related("user"), pk=request.POST.get("company_id"))
        new_status = request.POST.get("status", CompanyVerificationRecord.STATUS_PENDING)
        notes = request.POST.get("notes", "").strip()
        if new_status in {c[0] for c in CompanyVerificationRecord.STATUS_CHOICES}:
            CompanyVerificationRecord.objects.update_or_create(
                company_profile=cp,
                defaults={"status": new_status, "reviewed_by": request.user, "notes": notes},
            )
            from accountapp.auth_tracking import record_activity, record_company_join
            record_company_join(cp)
            record_activity(
                request.user,
                "Company Approval Updated",
                f"Set '{cp.company_name}' verification status to '{new_status}'.",
                role=UserProfile.ROLE_ADMIN,
                related_object_type="CompanyProfile",
                related_object_id=cp.id,
            )
            log_admin_action(request.user, "company_verification", "company", cp.id, cp.company_name, f"Set verification to '{new_status}'." + (f" Notes: {notes}" if notes else ""))
            notify_user(cp.user, f"Company Verification: {new_status}", f"'{cp.company_name}' review status: {new_status}." + (f" {notes}" if notes else ""), "status")
            if new_status == CompanyVerificationRecord.STATUS_APPROVED:
                from django.urls import reverse
                from studentapp.models import Notification as StudentNotification
                student_ids = list(
                    User.objects.filter(profile__role=UserProfile.ROLE_STUDENT, is_active=True).values_list("id", flat=True)
                )
                title = f"New Company Joined: {cp.company_name}"
                already = set(
                    StudentNotification.objects.filter(user_id__in=student_ids, title=title).values_list("user_id", flat=True)
                )
                comp_url = reverse("accountapp:company_detail", args=[cp.id])
                to_create = [
                    StudentNotification(
                        user_id=sid,
                        title=title,
                        message=f"{cp.company_name} ({cp.industry or 'Technology'}, {cp.display_location}) has joined IntelliCareer. Explore its profile and open roles!",
                        category=StudentNotification.CATEGORY_SYSTEM,
                        link_url=comp_url,
                    )
                    for sid in student_ids
                    if sid not in already
                ]
                if to_create:
                    StudentNotification.objects.bulk_create(to_create)
            from accountapp.email_service import send_company_verification_email
            send_company_verification_email(cp, new_status, notes)
            messages.success(request, f"Updated '{cp.company_name}' approval status to '{new_status}'.")
        return redirect("adminapp:companies")

    today = timezone.localdate()
    active_job_filter = (
        Q(opportunities__opportunity_type=Opportunity.TYPE_JOB)
        & Q(opportunities__is_active=True)
        & Q(opportunities__listing_status=Opportunity.STATUS_ACTIVE)
        & (Q(opportunities__deadline__isnull=True) | Q(opportunities__deadline__gte=today))
    )
    active_intern_filter = (
        Q(opportunities__opportunity_type=Opportunity.TYPE_INTERNSHIP)
        & Q(opportunities__is_active=True)
        & Q(opportunities__listing_status=Opportunity.STATUS_ACTIVE)
        & (Q(opportunities__deadline__isnull=True) | Q(opportunities__deadline__gte=today))
    )
    companies = (
        CompanyProfile.objects.select_related("user", "verification_record")
        .annotate(
            jobs_count_annotated=Count("opportunities", filter=active_job_filter, distinct=True),
            internships_count_annotated=Count("opportunities", filter=active_intern_filter, distinct=True),
        )
        .order_by("-created_at")
    )
    q = request.GET.get("q", "").strip()
    ver_filter = request.GET.get("status", "").strip()
    active_filter = request.GET.get("active", "").strip()
    city_filter = request.GET.get("city", "").strip()
    industry_filter = request.GET.get("industry", "").strip()

    if q:
        companies = companies.filter(
            Q(company_name__icontains=q)
            | Q(company_email__icontains=q)
            | Q(industry__icontains=q)
            | Q(city__icontains=q)
            | Q(location__icontains=q)
            | Q(user__email__icontains=q)
        )
    if ver_filter == "Pending":
        companies = companies.filter(Q(verification_record__isnull=True) | Q(verification_record__status="Pending"))
    elif ver_filter:
        companies = companies.filter(verification_record__status=ver_filter)
    if active_filter == "1":
        companies = companies.filter(is_active=True)
    elif active_filter == "0":
        companies = companies.filter(is_active=False)
    if city_filter:
        companies = companies.filter(Q(city__icontains=city_filter) | Q(location__icontains=city_filter))
    if industry_filter:
        companies = companies.filter(industry__iexact=industry_filter)

    rows = [
        {
            "obj": c,
            "jobs_count": c.jobs_count_annotated,
            "internships_count": c.internships_count_annotated,
            "ver_status": c.verification_record.status if hasattr(c, "verification_record") else "Pending",
            "ver_notes": c.verification_record.notes if hasattr(c, "verification_record") else "",
        }
        for c in companies
    ]
    ctx.update({
        "companies": rows,
        "q": q,
        "selected_status": ver_filter,
        "selected_active": active_filter,
        "selected_city": city_filter,
        "selected_industry": industry_filter,
        "statuses": [c[0] for c in CompanyVerificationRecord.STATUS_CHOICES],
        "industries": [c[0] for c in DirectoryCompany.INDUSTRY_CHOICES],
    })
    return render(request, "adminapp/companies.html", ctx)


@admin_required
def jobs_view(request):
    ctx = _base_ctx(request, "jobs")
    if request.method == "POST":
        opp = get_object_or_404(Opportunity, pk=request.POST.get("job_id"))
        new_status = request.POST.get("status", JobModerationRecord.STATUS_APPROVED)
        notes = request.POST.get("notes", "").strip()
        if new_status in {c[0] for c in JobModerationRecord.STATUS_CHOICES}:
            JobModerationRecord.objects.update_or_create(
                opportunity=opp,
                defaults={"status": new_status, "reviewed_by": request.user, "notes": notes},
            )
            if new_status == JobModerationRecord.STATUS_APPROVED:
                opp.is_active = True
                opp.listing_status = Opportunity.STATUS_ACTIVE
            elif new_status == JobModerationRecord.STATUS_CLOSED:
                opp.is_active = False
                opp.listing_status = Opportunity.STATUS_CLOSED
            else:
                opp.is_active = False
            opp.save(update_fields=["is_active", "listing_status", "updated_at"])
            log_admin_action(request.user, "job_moderation", "job", opp.id, opp.title, f"Set job moderation to '{new_status}'.")
            if opp.posted_by:
                notify_user(opp.posted_by, f"Job Moderation: {new_status}", f"Your posting '{opp.title}' is now '{new_status}'." + (f" {notes}" if notes else ""), "status")
            messages.success(request, f"Moderated '{opp.title}' → {new_status}.")
        return redirect("adminapp:jobs")

    qs = Opportunity.objects.select_related("category", "moderation_record").annotate(app_cnt=Count("applications", distinct=True)).order_by("-created_at")
    q = request.GET.get("q", "").strip()
    company_f = request.GET.get("company", "").strip()
    skills_f = request.GET.get("skills", "").strip()
    job_type_f = request.GET.get("job_type", "").strip()
    cat = request.GET.get("category", "").strip()
    loc = request.GET.get("location", "").strip()
    st = request.GET.get("status", "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(company__icontains=q))
    if company_f:
        qs = qs.filter(company__icontains=company_f)
    if skills_f:
        qs = qs.filter(skills__icontains=skills_f)
    if job_type_f:
        qs = qs.filter(job_type__icontains=job_type_f)
    if cat:
        qs = qs.filter(category__slug=cat)
    if loc:
        qs = qs.filter(location__icontains=loc)
    if st:
        qs = qs.filter(listing_status__iexact=st)
    ctx.update({
        "jobs": qs,
        "categories": JobCategory.objects.all(),
        "q": q,
        "selected_company": company_f,
        "selected_skills": skills_f,
        "selected_job_type": job_type_f,
        "selected_category": cat,
        "selected_location": loc,
        "selected_status": st,
        "mod_statuses": [c[0] for c in JobModerationRecord.STATUS_CHOICES],
    })
    return render(request, "adminapp/jobs.html", ctx)


@admin_required
def applications_view(request):
    ctx = _base_ctx(request, "applications")
    if request.method == "POST":
        app_obj = get_object_or_404(Application.objects.select_related("opportunity", "applicant"), pk=request.POST.get("app_id"))
        new_status = request.POST.get("status", "").strip()
        if new_status in {c[0] for c in Application.STATUS_CHOICES}:
            old_status = app_obj.status
            app_obj.status = new_status
            app_obj.save(update_fields=["status", "updated_at"])
            from accountapp.email_service import send_application_status_email
            send_application_status_email(app_obj)
            log_admin_action(request.user, "application_status", "application", app_obj.id, f"{app_obj.full_name} → {app_obj.opportunity.title}", f"Status '{old_status}' → '{new_status}'.")
            if app_obj.applicant:
                notify_user(app_obj.applicant, f"Application Update: {new_status}", f"Your application for '{app_obj.opportunity.title}' is now '{new_status}'.", "application")
            if app_obj.opportunity.posted_by:
                notify_user(app_obj.opportunity.posted_by, "Admin Application Status Update", f"Application by {app_obj.full_name} for '{app_obj.opportunity.title}' set to '{new_status}'.", "status")
            messages.success(request, f"Updated application status to '{new_status}'.")
        return redirect("adminapp:applications")

    qs = Application.objects.select_related("opportunity", "applicant").order_by("-created_at")
    q = request.GET.get("q", "").strip()
    st = request.GET.get("status", "").strip()
    if q:
        qs = qs.filter(Q(full_name__icontains=q) | Q(email__icontains=q) | Q(opportunity__title__icontains=q) | Q(opportunity__company__icontains=q))
    if st:
        qs = qs.filter(status__iexact=st)
    page_obj = Paginator(qs, 20).get_page(request.GET.get("page"))
    ctx.update({"page_obj": page_obj, "q": q, "selected_status": st, "statuses": [c[0] for c in Application.STATUS_CHOICES]})
    return render(request, "adminapp/applications.html", ctx)


@admin_required
def contact_messages_view(request):
    """View, update status, and delete public Contact Us submissions."""
    from accountapp.models import ContactMessage

    ctx = _base_ctx(request, "contact_messages")
    if request.method == "POST":
        msg = get_object_or_404(ContactMessage, pk=request.POST.get("msg_id"))
        action = request.POST.get("action", "status")
        if action == "delete":
            name = msg.name
            msg.delete()
            log_admin_action(request.user, "contact_deleted", "contact_message", None, name, f"Deleted contact message from '{name}'.")
            messages.success(request, f"Deleted message from {name}.")
        else:
            new_status = request.POST.get("status", ContactMessage.STATUS_REVIEWED)
            if new_status in dict(ContactMessage.STATUS_CHOICES):
                msg.status = new_status
                msg.save(update_fields=["status", "updated_at"])
                log_admin_action(request.user, "contact_status", "contact_message", msg.id, msg.name, f"Marked message as '{new_status}'.")
                messages.success(request, f"Updated message status to '{new_status}'.")
        return redirect("adminapp:contact_messages")

    qs = ContactMessage.objects.all().order_by("-created_at")
    q = request.GET.get("q", "").strip()
    st = request.GET.get("status", "").strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(email__icontains=q) | Q(subject__icontains=q) | Q(message__icontains=q))
    if st:
        qs = qs.filter(status__iexact=st)
    ctx.update({
        "messages_list": qs,
        "q": q,
        "selected_status": st,
        "statuses": [c[0] for c in ContactMessage.STATUS_CHOICES],
    })
    return render(request, "adminapp/contact_messages.html", ctx)


@admin_required
def certificates_view(request):
    ctx = _base_ctx(request, "certificates")
    if request.method == "POST":
        cert = get_object_or_404(Certificate.objects.select_related("user"), pk=request.POST.get("cert_id"))
        new_status = request.POST.get("status", CertificateReviewRecord.STATUS_PENDING)
        notes = request.POST.get("evidence_notes", "").strip()
        if new_status == CertificateReviewRecord.STATUS_APPROVED and not notes:
            messages.error(request, "Enter manual verification evidence notes before approving (OCR alone is insufficient).")
        elif new_status in {c[0] for c in CertificateReviewRecord.STATUS_CHOICES}:
            CertificateReviewRecord.objects.update_or_create(
                certificate=cert,
                defaults={"status": new_status, "reviewed_by": request.user, "evidence_notes": notes, "reviewed_at": timezone.now()},
            )
            log_admin_action(request.user, "certificate_review", "certificate", cert.id, cert.original_filename, f"Reviewed certificate as '{new_status}'.")
            notify_user(cert.user, f"Certificate Review: {new_status}", f"'{cert.original_filename}' status: {new_status}." + (f" {notes}" if notes else ""))
            messages.success(request, f"Certificate '{cert.original_filename}' updated to {new_status}.")
        return redirect("adminapp:certificates")

    certs = Certificate.objects.select_related("user", "verification", "admin_review").order_by("-uploaded_at")
    flt = request.GET.get("status", "").strip()
    if flt == "Pending":
        certs = certs.filter(Q(admin_review__isnull=True) | Q(admin_review__status="Pending"))
    elif flt:
        certs = certs.filter(Q(admin_review__status=flt) | Q(verification__status__iexact=flt))
    ctx.update({"certificates": certs, "selected_status": flt, "statuses": [c[0] for c in CertificateReviewRecord.STATUS_CHOICES]})
    return render(request, "adminapp/certificates.html", ctx)


@admin_required
def reports_view(request):
    ctx = _base_ctx(request, "reports")
    if request.method == "POST":
        rep = get_object_or_404(ContentReport, pk=request.POST.get("report_id"))
        new_status = request.POST.get("status", ContentReport.STATUS_REVIEW)
        rep.status = new_status
        rep.admin_notes = request.POST.get("admin_notes", "").strip()
        rep.resolved_by = request.user
        rep.save()
        log_admin_action(request.user, "report_updated", "report", rep.id, f"Report #{rep.id}", f"Resolved report as '{new_status}'.")
        messages.success(request, f"Report #{rep.id} updated to {new_status}.")
        return redirect("adminapp:reports")

    preset = request.GET.get("preset", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    metrics = compute_admin_metrics(date_from, date_to, preset=preset)
    ctx.update({
        "metrics": metrics,
        "preset": preset,
        "date_from": metrics["date_from"],
        "date_to": metrics["date_to"],
        "content_reports": ContentReport.objects.select_related("reported_by", "target_user", "target_opportunity"),
        "report_statuses": [c[0] for c in ContentReport.STATUS_CHOICES],
    })
    return render(request, "adminapp/reports.html", ctx)


@admin_required
def export_report_view(request):
    report_type = request.GET.get("type", "students").strip().lower()
    fmt = request.GET.get("format", "csv").strip().lower()
    preset = request.GET.get("preset", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    headers, rows = build_report_rows(report_type, date_from, date_to, preset=preset)
    if fmt == "pdf":
        data = rows_to_pdf_bytes(f"IntelliCareer Admin Report — {report_type.title()}", headers, rows)
        resp = HttpResponse(data, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="intellicareer_{report_type}.pdf"'
        return resp
    data = rows_to_csv_bytes(headers, rows)
    resp = HttpResponse(data, content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="intellicareer_{report_type}.csv"'
    return resp


@admin_required
def notifications_view(request):
    ctx = _base_ctx(request, "notifications")
    if request.method == "POST":
        action = request.POST.get("action", "mark_one")
        if action == "mark_all":
            AdminNotification.objects.filter(is_read=False).update(is_read=True)
            messages.success(request, "All notifications marked as read.")
        else:
            n = get_object_or_404(AdminNotification, pk=request.POST.get("notif_id"))
            n.is_read = True
            n.save(update_fields=["is_read"])
        return redirect("adminapp:notifications")

    flt = request.GET.get("filter", "").strip().lower()
    qs = AdminNotification.objects.all()
    if flt == "unread":
        qs = qs.filter(is_read=False)
    elif flt == "read":
        qs = qs.filter(is_read=True)
    ctx.update({"notifications": qs[:80], "selected_filter": flt})
    return render(request, "adminapp/notifications.html", ctx)


@admin_required
def email_settings_view(request):
    """Admin-only editable Gmail SMTP configuration (Fernet-encrypted) & live test email console."""
    import smtplib

    from django.conf import settings
    from django.core.cache import cache
    from django.core.exceptions import ValidationError
    from django.core.mail import EmailMultiAlternatives, get_connection
    from django.core.validators import validate_email
    from django.utils.html import escape

    from .email_config_service import (
        get_effective_smtp_settings,
        save_verified_smtp_config,
        test_smtp_connection,
        validate_smtp_fields,
    )
    from .models import EmailConfigurationHistory

    ctx = _base_ctx(request, "email_settings")
    eff = get_effective_smtp_settings()
    google_configured = bool(
        getattr(settings, "GOOGLE_CLIENT_ID", "") and getattr(settings, "GOOGLE_CLIENT_SECRET", "")
    )
    last_result = cache.get("ic_admin_smtp_last_test")
    open_edit_mode = False
    form_values = {
        "smtp_host": eff["host"],
        "smtp_port": eff["port"],
        "use_tls": eff["use_tls"],
        "sender_email": eff["sender_email"],
    }

    if request.method == "POST":
        action = (request.POST.get("action") or "send_test").strip().lower()

        if action == "save_config":
            new_host = (request.POST.get("smtp_host") or "").strip()
            new_port_raw = (request.POST.get("smtp_port") or "").strip()
            new_tls = request.POST.get("use_tls") == "on"
            new_sender = (request.POST.get("sender_email") or "").strip().lower()
            new_pw = request.POST.get("app_password") or ""
            # Only allow reusing stored password when keeping the SAME sender email
            same_sender = (new_sender == (eff["sender_email"] or "").strip().lower())
            allow_existing_pw = bool(same_sender and eff["password_configured"])

            form_values = {
                "smtp_host": new_host,
                "smtp_port": new_port_raw,
                "use_tls": new_tls,
                "sender_email": new_sender,
            }

            ok_valid, err_msg, parsed_port = validate_smtp_fields(
                host=new_host,
                port_raw=new_port_raw,
                sender_email=new_sender,
                password=new_pw,
                allow_existing_password=allow_existing_pw,
            )
            if not ok_valid:
                messages.error(request, err_msg)
                open_edit_mode = True
            else:
                pw_to_use = new_pw if new_pw else eff["password"]
                ok_conn, conn_msg = test_smtp_connection(
                    host=new_host,
                    port=parsed_port,
                    use_tls=new_tls,
                    sender_email=new_sender,
                    password=pw_to_use,
                    timeout=getattr(settings, "EMAIL_TIMEOUT", 15),
                )
                now_str = timezone.now().strftime("%d %b %Y, %H:%M UTC")
                if not ok_conn:
                    EmailConfigurationHistory.objects.create(
                        admin_user=request.user,
                        previous_sender_email=eff["sender_email"] or "",
                        new_sender_email=new_sender,
                        smtp_host=new_host,
                        smtp_port=parsed_port,
                        use_tls=new_tls,
                        test_status="Failed",
                        notes="Save blocked: SMTP test failed; previous config preserved.",
                    )
                    last_result = {"ok": False, "timestamp": now_str, "message": conn_msg}
                    cache.set("ic_admin_smtp_last_test", last_result, timeout=86400 * 7)
                    messages.error(request, f"{conn_msg} Previous active configuration was preserved.")
                    open_edit_mode = True
                else:
                    save_verified_smtp_config(
                        admin_user=request.user,
                        host=new_host,
                        port=parsed_port,
                        use_tls=new_tls,
                        sender_email=new_sender,
                        password=pw_to_use,
                        test_message=conn_msg,
                    )
                    last_result = {"ok": True, "timestamp": now_str, "message": conn_msg}
                    cache.set("ic_admin_smtp_last_test", last_result, timeout=86400 * 7)
                    log_admin_action(
                        request.user,
                        "smtp_config_updated",
                        "email",
                        None,
                        new_sender,
                        f"Updated active SMTP sender from '{eff['sender_email'] or 'env'}' to '{new_sender}'.",
                    )
                    messages.success(request, f"SMTP configuration verified, saved, and activated for {new_sender}.")
                    return redirect("adminapp:email_settings")

        elif action == "test_connection":
            # Support testing either active saved config OR newly typed form values (never saves invalid settings!)
            use_form = request.POST.get("from_edit_form") == "1"
            t_host = (request.POST.get("smtp_host") or eff["host"]).strip() if use_form else eff["host"]
            t_port_raw = (request.POST.get("smtp_port") or str(eff["port"])).strip() if use_form else str(eff["port"])
            t_tls = (request.POST.get("use_tls") == "on") if use_form else eff["use_tls"]
            t_sender = (request.POST.get("sender_email") or eff["sender_email"]).strip().lower() if use_form else eff["sender_email"]
            t_new_pw = (request.POST.get("app_password") or "") if use_form else ""
            same_sender = (t_sender == (eff["sender_email"] or "").strip().lower())
            allow_existing_pw = bool(same_sender and eff["password_configured"])

            if use_form:
                form_values = {
                    "smtp_host": t_host,
                    "smtp_port": t_port_raw,
                    "use_tls": t_tls,
                    "sender_email": t_sender,
                }
                open_edit_mode = True

            ok_valid, err_msg, parsed_port = validate_smtp_fields(
                host=t_host,
                port_raw=t_port_raw,
                sender_email=t_sender,
                password=t_new_pw,
                allow_existing_password=allow_existing_pw,
            )
            now_str = timezone.now().strftime("%d %b %Y, %H:%M UTC")
            if not ok_valid:
                last_result = {"ok": False, "timestamp": now_str, "message": err_msg}
                messages.error(request, err_msg)
            else:
                pw_to_test = t_new_pw if t_new_pw else eff["password"]
                ok_conn, conn_msg = test_smtp_connection(
                    host=t_host,
                    port=parsed_port,
                    use_tls=t_tls,
                    sender_email=t_sender,
                    password=pw_to_test,
                    timeout=getattr(settings, "EMAIL_TIMEOUT", 15),
                )
                last_result = {"ok": ok_conn, "timestamp": now_str, "message": conn_msg}
                cache.set("ic_admin_smtp_last_test", last_result, timeout=86400 * 7)
                if eff["obj"] and not use_form:
                    eff["obj"].last_test_at = timezone.now()
                    eff["obj"].last_test_status = "Success" if ok_conn else "Failed"
                    eff["obj"].last_test_message = conn_msg[:255]
                    eff["obj"].save(update_fields=["last_test_at", "last_test_status", "last_test_message", "updated_at"])
                if ok_conn:
                    messages.success(request, conn_msg)
                else:
                    messages.error(request, conn_msg)
                if not use_form:
                    return redirect("adminapp:email_settings")

        else:
            # Send Test Email using active configuration
            recipient = (request.POST.get("recipient_email") or eff["sender_email"] or "").strip().lower()
            subject = (request.POST.get("test_subject") or "IntelliCareer SMTP Configuration Test").strip()[:180]
            body_text = (
                request.POST.get("test_message")
                or "Your IntelliCareer Gmail SMTP configuration is working successfully."
            ).strip()
            now_str = timezone.now().strftime("%d %b %Y, %H:%M UTC")

            try:
                validate_email(recipient)
                recipient_ok = True
            except ValidationError:
                recipient_ok = False

            if not recipient_ok:
                messages.error(request, "Please enter a valid Recipient Email Address.")
            elif not eff["sender_email"] or not eff["password_configured"]:
                last_result = {
                    "ok": False,
                    "timestamp": now_str,
                    "message": "SMTP sender email or App Password is missing. Click Edit Email Configuration to set up Gmail SMTP.",
                }
                cache.set("ic_admin_smtp_last_test", last_result, timeout=86400 * 7)
                messages.error(request, last_result["message"])
            else:
                conn = get_connection(
                    backend="django.core.mail.backends.smtp.EmailBackend",
                    host=eff["host"],
                    port=eff["port"],
                    username=eff["sender_email"],
                    password=eff["password"],
                    use_tls=eff["use_tls"],
                    timeout=getattr(settings, "EMAIL_TIMEOUT", 15),
                )
                try:
                    conn.open()
                    msg = EmailMultiAlternatives(
                        subject=subject,
                        body=body_text,
                        from_email=eff["sender_email"],
                        to=[recipient],
                        connection=conn,
                    )
                    msg.attach_alternative(
                        f"<p>{escape(body_text)}</p><p style='color:#64748b;font-size:12px;'>Sent from IntelliCareer Admin at {now_str}.</p>",
                        "text/html",
                    )
                    sent = msg.send(fail_silently=False)
                    if sent:
                        last_result = {
                            "ok": True,
                            "timestamp": now_str,
                            "message": f"Real test email sent successfully to {recipient}.",
                        }
                        messages.success(request, last_result["message"])
                        log_admin_action(request.user, "smtp_test_success", "email", None, recipient, "Live SMTP test email succeeded.")
                    else:
                        last_result = {"ok": False, "timestamp": now_str, "message": "SMTP server did not confirm email delivery."}
                        messages.error(request, last_result["message"])
                except smtplib.SMTPAuthenticationError:
                    last_result = {
                        "ok": False,
                        "timestamp": now_str,
                        "message": "SMTP authentication failed. Verify 2-Step Verification and your 16-char Google App Password.",
                    }
                    messages.error(request, last_result["message"])
                except (smtplib.SMTPException, OSError) as exc:
                    last_result = {
                        "ok": False,
                        "timestamp": now_str,
                        "message": f"SMTP connection failed ({exc.__class__.__name__}). Check host, port, TLS, and network access.",
                    }
                    messages.error(request, last_result["message"])
                finally:
                    try:
                        conn.close()
                    except Exception:
                        pass
                cache.set("ic_admin_smtp_last_test", last_result, timeout=86400 * 7)
                if eff["obj"]:
                    eff["obj"].last_test_at = timezone.now()
                    eff["obj"].last_test_status = "Success" if last_result["ok"] else "Failed"
                    eff["obj"].last_test_message = last_result["message"][:255]
                    eff["obj"].save(update_fields=["last_test_at", "last_test_status", "last_test_message", "updated_at"])
            return redirect("adminapp:email_settings")

    config_status = "Configured" if (eff["sender_email"] and eff["password_configured"]) else "Missing App Password"
    if last_result and not last_result.get("ok") and config_status == "Configured":
        config_status = "Error"

    ctx.update({
        "smtp_host": eff["host"],
        "smtp_port": eff["port"],
        "smtp_tls": eff["use_tls"],
        "smtp_sender": eff["sender_email"] or "Not configured",
        "smtp_sender_raw": eff["sender_email"] or "",
        "smtp_backend": eff["backend"],
        "smtp_source": "Encrypted Database" if eff["source"] == "database" else "Environment (.env)",
        "smtp_configured": bool(eff["sender_email"] and eff["password_configured"]),
        "config_status": config_status,
        "google_configured": google_configured,
        "last_result": last_result,
        "last_test_at": eff["last_test_at"],
        "last_test_status": eff["last_test_status"],
        "open_edit_mode": open_edit_mode,
        "form_values": form_values,
        "config_history": EmailConfigurationHistory.objects.select_related("admin_user")[:20],
    })
    return render(request, "adminapp/email_settings.html", ctx)


@admin_required
def activity_logs_view(request):
    ctx = _base_ctx(request, "logs")
    ctx["logs"] = AdminActivityLog.objects.select_related("admin_user")[:150]
    return render(request, "adminapp/activity_logs.html", ctx)


@admin_required
def profile_view(request):
    ctx = _base_ctx(request, "profile")
    pw_form = PasswordChangeForm(request.user)
    if request.method == "POST":
        action = request.POST.get("action", "profile")
        if action == "password":
            pw_form = PasswordChangeForm(request.user, request.POST)
            if pw_form.is_valid():
                user = pw_form.save()
                update_session_auth_hash(request, user)
                from accountapp.auth_tracking import parse_user_agent
                from accountapp.email_service import send_password_changed_email
                from accountapp.security import get_client_ip
                br, dv = parse_user_agent(request.META.get("HTTP_USER_AGENT", ""))
                send_password_changed_email(user, browser=br, device=dv, ip=get_client_ip(request) or "")
                log_admin_action(request.user, "admin_password_change", "user", request.user.id, request.user.username, "Admin changed account password.")
                messages.success(request, "Password updated securely.")
                return redirect("adminapp:profile")
        else:
            request.user.first_name = request.POST.get("first_name", "").strip()
            request.user.last_name = request.POST.get("last_name", "").strip()
            request.user.email = request.POST.get("email", "").strip() or request.user.email
            request.user.save(update_fields=["first_name", "last_name", "email"])
            log_admin_action(request.user, "admin_profile_update", "user", request.user.id, request.user.username, "Updated admin profile details.")
            messages.success(request, "Admin profile updated.")
            return redirect("adminapp:profile")
    ctx["pw_form"] = pw_form
    return render(request, "adminapp/profile.html", ctx)


@require_POST
def admin_logout_view(request):
    from accountapp.security import deactivate_current_session
    if request.user.is_authenticated and is_admin_user(request.user):
        log_admin_action(request.user, "admin_logout", "user", request.user.id, request.user.username, "Admin signed out.")
    deactivate_current_session(request, request.user)
    logout(request)
    messages.success(request, "You have been logged out safely.")
    return redirect("adminapp:login")


# ---------------------------------------------------------------------------
# Full CRUD Views (Students Edit/Delete, Company Detail/Edit/Delete, Jobs/Internships)
# ---------------------------------------------------------------------------
@admin_required
def student_edit_view(request, user_id: int):
    ctx = _base_ctx(request, "students")
    student = get_object_or_404(User.objects.select_related("profile"), pk=user_id, profile__role=UserProfile.ROLE_STUDENT)
    profile = UserProfile.objects.filter(user=student).first()
    if request.method == "POST":
        form = AdminStudentEditForm(request.POST, instance=student, profile=profile)
        if form.is_valid():
            form.save()
            log_admin_action(request.user, "student_updated", "user", student.id, student.username, f"Updated student profile '{student.username}'.")
            messages.success(request, f"Updated student '{student.username}'.")
            return redirect("adminapp:student_detail", user_id=student.id)
    else:
        form = AdminStudentEditForm(instance=student, profile=profile)
    ctx.update({"student": student, "form": form})
    return render(request, "adminapp/student_form.html", ctx)


@admin_required
@require_POST
def student_delete_view(request, user_id: int):
    student = get_object_or_404(User, pk=user_id, profile__role=UserProfile.ROLE_STUDENT)
    uname = student.username
    with transaction.atomic():
        app_count = Application.objects.filter(applicant=student).count()
        # Application.applicant uses on_delete=SET_NULL, preserving unrelated Company & Opportunity records.
        student.delete()
    log_admin_action(
        request.user,
        "student_deleted",
        "user",
        user_id,
        uname,
        f"Deleted student account '{uname}' ({app_count} related application records safely detached).",
    )
    messages.success(request, f"Deleted student '{uname}'. Related company and job records remain untouched.")
    return redirect("adminapp:students")


@admin_required
def company_detail_view(request, company_id: int):
    ctx = _base_ctx(request, "companies")
    cp = get_object_or_404(CompanyProfile.objects.select_related("user", "verification_record"), pk=company_id)
    if request.method == "POST":
        form = AdminCompanyEditForm(request.POST, request.FILES, instance=cp)
        if form.is_valid():
            saved = form.save()
            if hasattr(cp.user, "profile"):
                cp.user.profile.company_name = saved.company_name
                cp.user.profile.save(update_fields=["company_name", "updated_at"])
            log_admin_action(request.user, "company_updated", "company", cp.id, cp.company_name, f"Edited company '{cp.company_name}'.")
            messages.success(request, f"Updated company '{cp.company_name}'.")
            return redirect("adminapp:company_detail", company_id=cp.id)
    else:
        form = AdminCompanyEditForm(instance=cp)
    postings = Opportunity.objects.filter(posted_by=cp.user).order_by("-created_at")
    ctx.update({
        "company": cp,
        "form": form,
        "ver_status": cp.verification_record.status if hasattr(cp, "verification_record") else "Pending",
        "postings": postings,
        "company_jobs": postings.filter(opportunity_type=Opportunity.TYPE_JOB),
        "company_internships": postings.filter(opportunity_type=Opportunity.TYPE_INTERNSHIP),
        "company_applications": Application.objects.filter(opportunity__posted_by=cp.user).select_related("opportunity", "applicant").order_by("-created_at"),
    })
    return render(request, "adminapp/company_detail.html", ctx)


@admin_required
@require_POST
def company_toggle_active_view(request, company_id: int):
    cp = get_object_or_404(CompanyProfile, pk=company_id)
    cp.is_active = not cp.is_active
    cp.save(update_fields=["is_active", "updated_at"])
    state = "Activated" if cp.is_active else "Deactivated"
    log_admin_action(request.user, f"company_{state.lower()}", "company", cp.id, cp.company_name, f"{state} company '{cp.company_name}'.")
    messages.success(request, f"{state} company '{cp.company_name}'.")
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    if next_url and "/adminapp/" in next_url:
        return redirect(next_url)
    return redirect("adminapp:companies")


@admin_required
@require_POST
def company_delete_view(request, company_id: int):
    cp = get_object_or_404(CompanyProfile, pk=company_id)
    name = cp.company_name
    with transaction.atomic():
        cp.delete()
    log_admin_action(request.user, "company_deleted", "company", company_id, name, f"Deleted company profile '{name}'.")
    messages.success(request, f"Deleted company '{name}'.")
    return redirect("adminapp:companies")


@admin_required
def companies_import_csv_view(request):
    """Upload, validate, preview, and confirm CSV bulk import of CompanyProfile records."""
    import time
    from .csv_company_import import (
        build_error_report_csv,
        execute_companies_import,
        parse_and_validate_companies_csv,
    )

    PREVIEW_KEY = "admin_csv_company_preview"
    ERRORS_KEY = "admin_csv_company_errors_csv"
    PREVIEW_TTL_SECONDS = 1800  # 30 minutes

    ctx = _base_ctx(request, "companies")
    stage = "upload"

    if request.method == "POST":
        action = (request.POST.get("action") or "upload").strip().lower()

        if action == "cancel":
            request.session.pop(PREVIEW_KEY, None)
            messages.info(request, "CSV import cancelled. No companies were imported.")
            return redirect("adminapp:companies_import_csv")

        if action == "confirm":
            stored = request.session.pop(PREVIEW_KEY, None)
            if not isinstance(stored, dict) or (time.time() - int(stored.get("created_at") or 0)) > PREVIEW_TTL_SECONDS:
                messages.error(request, "Your CSV preview session expired. Please upload the file again.")
                return redirect("adminapp:companies_import_csv")
            rows = stored.get("rows") or []
            import_summary, error_rows = execute_companies_import(rows, request.user)
            if error_rows:
                request.session[ERRORS_KEY] = build_error_report_csv(error_rows)
                has_error_report = True
            else:
                request.session.pop(ERRORS_KEY, None)
                has_error_report = False

            log_admin_action(
                request.user,
                "companies_csv_import",
                "company",
                None,
                stored.get("filename", "companies.csv"),
                f"CSV import: {import_summary['imported_count']} imported, {import_summary['skipped_duplicates']} duplicates skipped, {import_summary['failed_count']} failed.",
            )
            messages.success(
                request,
                f"Import finished: {import_summary['imported_count']} imported, "
                f"{import_summary['skipped_duplicates']} duplicate(s) skipped, {import_summary['failed_count']} failed.",
            )
            ctx.update({
                "stage": "results",
                "import_summary": import_summary,
                "has_error_report": has_error_report,
            })
            return render(request, "adminapp/companies_import_csv.html", ctx)

        # Default action: upload -> validate -> preview (NO DB writes!)
        uploaded = request.FILES.get("csv_file")
        fatal_err, summary, rows = parse_and_validate_companies_csv(uploaded)
        if fatal_err:
            request.session.pop(PREVIEW_KEY, None)
            messages.error(request, fatal_err)
            ctx["stage"] = "upload"
            return render(request, "adminapp/companies_import_csv.html", ctx)

        request.session[PREVIEW_KEY] = {
            "filename": uploaded.name[:120],
            "summary": summary,
            "rows": rows,
            "created_at": int(time.time()),
        }
        request.session.modified = True
        ctx.update({
            "stage": "preview",
            "preview_filename": uploaded.name,
            "preview_summary": summary,
            "preview_rows": rows,
        })
        return render(request, "adminapp/companies_import_csv.html", ctx)

    # Clear any stale preview on fresh GET
    request.session.pop(PREVIEW_KEY, None)
    ctx["stage"] = stage
    return render(request, "adminapp/companies_import_csv.html", ctx)


@admin_required
def companies_sample_csv_view(request):
    """Download sample CSV matching the exact supported columns."""
    from .csv_company_import import build_sample_csv

    resp = HttpResponse(build_sample_csv(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = 'attachment; filename="intellicareer_companies_sample.csv"'
    return resp


@admin_required
def companies_import_errors_csv_view(request):
    """Download formula-injection-safe error report CSV from the most recent import."""
    csv_text = request.session.get("admin_csv_company_errors_csv")
    if not csv_text:
        messages.info(request, "No error report is available right now.")
        return redirect("adminapp:companies_import_csv")
    resp = HttpResponse(csv_text, content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = 'attachment; filename="companies_import_errors.csv"'
    return resp


# ---------------------------------------------------------------------------
# Ahmedabad IT Company Directory (Separate from Registered CompanyProfiles)
# ---------------------------------------------------------------------------
@admin_required
def ahmedabad_companies_view(request):
    ctx = _base_ctx(request, "ahmedabad_companies")
    edit_id = request.GET.get("edit") or request.POST.get("edit_id")
    editing_obj = DirectoryCompany.objects.filter(pk=edit_id).first() if edit_id and str(edit_id).isdigit() else None

    if request.method == "POST":
        form = DirectoryCompanyForm(request.POST, request.FILES, instance=editing_obj)
        if form.is_valid():
            obj = form.save()
            verb = "updated" if editing_obj else "added"
            log_admin_action(request.user, f"directory_company_{verb}", "directory_company", obj.id, obj.company_name, f"{verb.title()} directory company record '{obj.company_name}'.")
            messages.success(request, f"Directory company '{obj.company_name}' {verb} successfully.")
            return redirect("adminapp:ahmedabad_companies")
        messages.error(request, "Please correct the highlighted errors in the company directory form.")
    else:
        form = DirectoryCompanyForm(instance=editing_obj) if editing_obj else DirectoryCompanyForm()

    qs = DirectoryCompany.objects.all()
    q = request.GET.get("q", "").strip()
    industry = request.GET.get("industry", "").strip()
    has_jobs = request.GET.get("has_jobs", "").strip()
    has_internships = request.GET.get("has_internships", "").strip()
    approved = request.GET.get("approved", "").strip()

    if q:
        qs = qs.filter(Q(company_name__icontains=q) | Q(location__icontains=q) | Q(description__icontains=q))
    if industry:
        qs = qs.filter(industry__iexact=industry)
    if has_jobs == "1":
        qs = qs.filter(has_jobs=True)
    if has_internships == "1":
        qs = qs.filter(has_internships=True)
    if approved == "1":
        qs = qs.filter(is_approved=True)
    elif approved == "0":
        qs = qs.filter(is_approved=False)

    ctx.update({
        "companies": qs,
        "form": form,
        "editing_obj": editing_obj,
        "industries": [c[0] for c in DirectoryCompany.INDUSTRY_CHOICES],
        "q": q,
        "selected_industry": industry,
        "has_jobs": has_jobs,
        "has_internships": has_internships,
        "selected_approved": approved,
    })
    return render(request, "adminapp/ahmedabad_companies.html", ctx)


@admin_required
@require_POST
def ahmedabad_companies_import_view(request):
    csv_file = request.FILES.get("csv_file")
    if not csv_file or not csv_file.name.lower().endswith(".csv"):
        messages.error(request, "Please upload a valid .csv file.")
        return redirect("adminapp:ahmedabad_companies")

    try:
        decoded = csv_file.read().decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(decoded))
    except Exception:
        messages.error(request, "Could not read CSV file. Ensure it is UTF-8 encoded.")
        return redirect("adminapp:ahmedabad_companies")

    valid_industries = {c[0] for c in DirectoryCompany.INDUSTRY_CHOICES}
    created_cnt = 0
    skipped_cnt = 0
    for row in reader:
        name = (row.get("company_name") or "").strip()
        if not name or DirectoryCompany.objects.filter(company_name__iexact=name).exists():
            skipped_cnt += 1
            continue
        ind = (row.get("industry") or DirectoryCompany.INDUSTRY_SOFTWARE).strip()
        if ind not in valid_industries:
            ind = DirectoryCompany.INDUSTRY_OTHER
        DirectoryCompany.objects.create(
            company_name=name[:180],
            website_url=(row.get("website_url") or "").strip()[:200],
            location=(row.get("location") or "Ahmedabad, Gujarat").strip()[:180],
            city=(row.get("city") or "Ahmedabad").strip()[:100],
            state=(row.get("state") or "Gujarat").strip()[:100],
            industry=ind,
            description=(row.get("description") or "").strip(),
            has_jobs=str(row.get("has_jobs", "1")).strip().lower() in ("1", "true", "yes"),
            has_internships=str(row.get("has_internships", "0")).strip().lower() in ("1", "true", "yes"),
            source_url=(row.get("source_url") or "").strip()[:200],
            is_approved=False,
            is_active=True,
        )
        created_cnt += 1

    log_admin_action(request.user, "directory_csv_import", "directory_company", None, csv_file.name, f"Imported {created_cnt} directory records ({skipped_cnt} duplicates/empty skipped). Pending admin approval.")
    messages.success(request, f"Imported {created_cnt} companies (skipped {skipped_cnt} duplicates/empty). New imports await approval.")
    return redirect("adminapp:ahmedabad_companies")


@admin_required
@require_POST
def ahmedabad_company_toggle_view(request, pk: int):
    obj = get_object_or_404(DirectoryCompany, pk=pk)
    field = request.POST.get("field", "is_approved")
    if field == "is_active":
        obj.is_active = not obj.is_active
        obj.save(update_fields=["is_active", "updated_at"])
        lbl = "Activated" if obj.is_active else "Deactivated"
    else:
        obj.is_approved = not obj.is_approved
        obj.save(update_fields=["is_approved", "updated_at"])
        lbl = "Approved" if obj.is_approved else "Unapproved"
    log_admin_action(request.user, f"directory_company_{lbl.lower()}", "directory_company", obj.id, obj.company_name, f"{lbl} '{obj.company_name}'.")
    messages.success(request, f"{lbl} directory company '{obj.company_name}'.")
    return redirect("adminapp:ahmedabad_companies")


@admin_required
@require_POST
def ahmedabad_company_delete_view(request, pk: int):
    obj = get_object_or_404(DirectoryCompany, pk=pk)
    name = obj.company_name
    obj.delete()
    log_admin_action(request.user, "directory_company_deleted", "directory_company", pk, name, f"Deleted directory company '{name}'.")
    messages.success(request, f"Removed '{name}' from Ahmedabad directory.")
    return redirect("adminapp:ahmedabad_companies")


# ---------------------------------------------------------------------------
# Internship Companies (Registered + Ahmedabad Directory)
# ---------------------------------------------------------------------------
INTERNSHIP_TRACKS = [
    "Python Development",
    "Django Development",
    "Java Development",
    "Web Development",
    "React Development",
    "Full Stack Development",
    "Blockchain Development",
    "Data Analytics",
    "UI/UX Design",
    "Software Testing",
]


@admin_required
def internship_companies_view(request):
    ctx = _base_ctx(request, "internship_companies")
    q = request.GET.get("q", "").strip()
    track = request.GET.get("track", "").strip()

    internships_qs = (
        Opportunity.objects.filter(
            opportunity_type=Opportunity.TYPE_INTERNSHIP,
            is_active=True,
            listing_status=Opportunity.STATUS_ACTIVE,
        )
        .filter(Q(moderation_record__isnull=True) | Q(moderation_record__status=JobModerationRecord.STATUS_APPROVED))
        .select_related("category", "moderation_record", "posted_by")
        .order_by("-created_at")
    )
    if q:
        internships_qs = internships_qs.filter(Q(title__icontains=q) | Q(company__icontains=q) | Q(location__icontains=q) | Q(skills__icontains=q))
    if track:
        keyword = track.replace(" Development", "").replace(" Design", "").strip()
        internships_qs = internships_qs.filter(
            Q(title__icontains=keyword) | Q(skills__icontains=keyword) | Q(description__icontains=keyword) | Q(category__title__icontains=keyword)
        )

    dir_intern_companies = DirectoryCompany.objects.filter(is_approved=True, is_active=True, has_internships=True)
    if q:
        dir_intern_companies = dir_intern_companies.filter(Q(company_name__icontains=q) | Q(industry__icontains=q) | Q(description__icontains=q))

    ctx.update({
        "internships": internships_qs,
        "directory_intern_companies": dir_intern_companies,
        "tracks": INTERNSHIP_TRACKS,
        "selected_track": track,
        "q": q,
    })
    return render(request, "adminapp/internship_companies.html", ctx)


@admin_required
def internships_view(request):
    ctx = _base_ctx(request, "internships")
    if request.method == "POST":
        opp = get_object_or_404(Opportunity, pk=request.POST.get("opp_id"), opportunity_type=Opportunity.TYPE_INTERNSHIP)
        new_status = request.POST.get("status", JobModerationRecord.STATUS_APPROVED)
        if new_status in {c[0] for c in JobModerationRecord.STATUS_CHOICES}:
            JobModerationRecord.objects.update_or_create(
                opportunity=opp,
                defaults={"status": new_status, "reviewed_by": request.user},
            )
            opp.is_active = new_status == JobModerationRecord.STATUS_APPROVED
            if new_status == JobModerationRecord.STATUS_CLOSED:
                opp.listing_status = Opportunity.STATUS_CLOSED
            elif opp.is_active:
                opp.listing_status = Opportunity.STATUS_ACTIVE
            opp.save(update_fields=["is_active", "listing_status", "updated_at"])
            log_admin_action(request.user, "internship_moderation", "internship", opp.id, opp.title, f"Set internship status to '{new_status}'.")
            messages.success(request, f"Updated internship '{opp.title}' → {new_status}.")
        return redirect("adminapp:internships")

    qs = (
        Opportunity.objects.filter(opportunity_type=Opportunity.TYPE_INTERNSHIP)
        .select_related("category", "moderation_record")
        .annotate(app_cnt=Count("applications", distinct=True))
        .order_by("-created_at")
    )
    q = request.GET.get("q", "").strip()
    cat = request.GET.get("category", "").strip()
    st = request.GET.get("status", "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(company__icontains=q))
    if cat:
        qs = qs.filter(category__slug=cat)
    if st:
        qs = qs.filter(listing_status__iexact=st)
    page_obj = Paginator(qs, 15).get_page(request.GET.get("page"))
    ctx.update({
        "page_obj": page_obj,
        "categories": JobCategory.objects.all(),
        "q": q,
        "selected_category": cat,
        "selected_status": st,
        "mod_statuses": [c[0] for c in JobModerationRecord.STATUS_CHOICES],
    })
    return render(request, "adminapp/internships.html", ctx)


@admin_required
def opportunity_add_view(request, opp_type: str):
    if opp_type not in (Opportunity.TYPE_JOB, Opportunity.TYPE_INTERNSHIP):
        return redirect("adminapp:jobs")
    ctx = _base_ctx(request, "internships" if opp_type == Opportunity.TYPE_INTERNSHIP else "jobs")
    if request.method == "POST":
        form = AdminOpportunityForm(request.POST)
        if form.is_valid():
            opp = form.save(commit=False)
            opp.opportunity_type = opp_type
            opp.posted_by = request.user
            opp.is_sample = False
            opp.save()
            log_admin_action(request.user, f"{opp_type}_created", opp_type, opp.id, opp.title, f"Created {opp_type} '{opp.title}'.")
            messages.success(request, f"Created {opp_type} '{opp.title}'.")
            return redirect("adminapp:internships" if opp_type == Opportunity.TYPE_INTERNSHIP else "adminapp:jobs")
    else:
        form = AdminOpportunityForm(initial={"listing_status": Opportunity.STATUS_ACTIVE, "is_active": True})
    ctx.update({"form": form, "opp_type": opp_type, "page_title": f"Add New {opp_type.title()}"})
    return render(request, "adminapp/opportunity_form.html", ctx)


@admin_required
def opportunity_edit_view(request, opp_id: int):
    opp = get_object_or_404(Opportunity, pk=opp_id)
    opp_type = opp.opportunity_type
    ctx = _base_ctx(request, "internships" if opp_type == Opportunity.TYPE_INTERNSHIP else "jobs")
    if request.method == "POST":
        form = AdminOpportunityForm(request.POST, instance=opp)
        if form.is_valid():
            form.save()
            log_admin_action(request.user, f"{opp_type}_updated", opp_type, opp.id, opp.title, f"Updated {opp_type} '{opp.title}'.")
            messages.success(request, f"Updated '{opp.title}'.")
            return redirect("adminapp:internships" if opp_type == Opportunity.TYPE_INTERNSHIP else "adminapp:jobs")
    else:
        form = AdminOpportunityForm(instance=opp)
    ctx.update({"form": form, "opp_type": opp_type, "page_title": f"Edit {opp_type.title()}: {opp.title}"})
    return render(request, "adminapp/opportunity_form.html", ctx)


@admin_required
@require_POST
def opportunity_delete_view(request, opp_id: int):
    opp = get_object_or_404(Opportunity, pk=opp_id)
    opp_type = opp.opportunity_type
    title = opp.title
    opp.delete()
    log_admin_action(request.user, f"{opp_type}_deleted", opp_type, opp_id, title, f"Deleted {opp_type} '{title}'.")
    messages.success(request, f"Deleted '{title}'.")
    return redirect("adminapp:internships" if opp_type == Opportunity.TYPE_INTERNSHIP else "adminapp:jobs")

