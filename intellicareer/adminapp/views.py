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
                    login(request, user)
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
            log_admin_action(request.user, "company_verification", "company", cp.id, cp.company_name, f"Set verification to '{new_status}'." + (f" Notes: {notes}" if notes else ""))
            notify_user(cp.user, f"Company Verification: {new_status}", f"'{cp.company_name}' review status: {new_status}." + (f" {notes}" if notes else ""), "status")
            from accountapp.email_service import send_company_verification_email
            send_company_verification_email(cp, new_status, notes)
            messages.success(request, f"Updated '{cp.company_name}' approval status to '{new_status}'.")
        return redirect("adminapp:companies")

    companies = (
        CompanyProfile.objects.select_related("user", "verification_record")
        .annotate(
            jobs_count_annotated=Count(
                "user__posted_opportunities",
                filter=Q(user__posted_opportunities__opportunity_type=Opportunity.TYPE_JOB),
                distinct=True,
            ),
            internships_count_annotated=Count(
                "user__posted_opportunities",
                filter=Q(user__posted_opportunities__opportunity_type=Opportunity.TYPE_INTERNSHIP),
                distinct=True,
            ),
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
    """Admin-only Gmail SMTP configuration status & live test email dashboard."""
    import smtplib

    from django.conf import settings
    from django.core.cache import cache
    from django.core.mail import EmailMultiAlternatives, get_connection

    ctx = _base_ctx(request, "email_settings")
    host = getattr(settings, "EMAIL_HOST", "smtp.gmail.com")
    port = getattr(settings, "EMAIL_PORT", 587)
    use_tls = getattr(settings, "EMAIL_USE_TLS", True)
    sender = getattr(settings, "EMAIL_HOST_USER", "") or getattr(settings, "DEFAULT_FROM_EMAIL", "")
    pw = getattr(settings, "EMAIL_HOST_PASSWORD", "")
    pw_configured = bool(pw and pw != "YOUR_NEW_GMAIL_APP_PASSWORD")
    config_status = "Configured" if (getattr(settings, "EMAIL_HOST_USER", "") and pw_configured) else "Missing App Password"
    google_configured = bool(
        getattr(settings, "GOOGLE_CLIENT_ID", "") and getattr(settings, "GOOGLE_CLIENT_SECRET", "")
    )
    last_result = cache.get("ic_admin_smtp_last_test")

    if request.method == "POST":
        if not getattr(settings, "EMAIL_HOST_USER", "") or not pw_configured:
            last_result = {
                "ok": False,
                "timestamp": timezone.now().strftime("%d %b %Y, %H:%M UTC"),
                "message": "EMAIL_HOST_USER or EMAIL_HOST_PASSWORD is missing or still set to a placeholder in .env.",
            }
            cache.set("ic_admin_smtp_last_test", last_result, timeout=86400 * 7)
            messages.error(request, last_result["message"])
        else:
            conn = get_connection(
                backend="django.core.mail.backends.smtp.EmailBackend",
                host=host,
                port=port,
                username=settings.EMAIL_HOST_USER,
                password=pw,
                use_tls=use_tls,
                timeout=getattr(settings, "EMAIL_TIMEOUT", 15),
            )
            try:
                conn.open()
                msg = EmailMultiAlternatives(
                    subject="IntelliCareer Admin SMTP Test Email",
                    body=f"Live Gmail SMTP test succeeded at {timezone.now():%d %b %Y, %H:%M UTC}.",
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    to=[sender],
                    connection=conn,
                )
                msg.attach_alternative(
                    f"<p>Your <strong>IntelliCareer</strong> Gmail SMTP connection succeeded at "
                    f"<strong>{timezone.now():%d %b %Y, %H:%M UTC}</strong>.</p>",
                    "text/html",
                )
                sent = msg.send(fail_silently=False)
                if sent:
                    last_result = {
                        "ok": True,
                        "timestamp": timezone.now().strftime("%d %b %Y, %H:%M UTC"),
                        "message": f"Real test email sent successfully to {sender}.",
                    }
                    messages.success(request, last_result["message"])
                    log_admin_action(request.user, "smtp_test_success", "email", None, sender, "Live SMTP test email succeeded.")
                else:
                    last_result = {
                        "ok": False,
                        "timestamp": timezone.now().strftime("%d %b %Y, %H:%M UTC"),
                        "message": "SMTP server did not confirm email delivery.",
                    }
                    messages.error(request, last_result["message"])
            except smtplib.SMTPAuthenticationError:
                last_result = {
                    "ok": False,
                    "timestamp": timezone.now().strftime("%d %b %Y, %H:%M UTC"),
                    "message": "SMTP authentication failed. Verify 2-Step Verification and your 16-char Google App Password in .env.",
                }
                messages.error(request, last_result["message"])
            except (smtplib.SMTPException, OSError) as exc:
                last_result = {
                    "ok": False,
                    "timestamp": timezone.now().strftime("%d %b %Y, %H:%M UTC"),
                    "message": f"SMTP connection failed ({exc.__class__.__name__}). Check host, port, TLS, and network access.",
                }
                messages.error(request, last_result["message"])
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
            cache.set("ic_admin_smtp_last_test", last_result, timeout=86400 * 7)
        return redirect("adminapp:email_settings")

    ctx.update({
        "smtp_host": host,
        "smtp_port": port,
        "smtp_tls": use_tls,
        "smtp_sender": sender or "Not configured",
        "smtp_backend": getattr(settings, "EMAIL_BACKEND", ""),
        "smtp_configured": config_status == "Configured",
        "config_status": config_status,
        "google_configured": google_configured,
        "last_result": last_result,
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
    if request.user.is_authenticated and is_admin_user(request.user):
        log_admin_action(request.user, "admin_logout", "user", request.user.id, request.user.username, "Admin signed out.")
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
            log_admin_action(request.user, f"directory_company_{verb}", "directory_company", obj.id, obj.company_name, f"{verb.title()} Ahmedabad directory record '{obj.company_name}'.")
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

