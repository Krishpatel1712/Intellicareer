"""Complete Admin & Platform Management HTML views (12 dedicated sidebar modules)."""

from __future__ import annotations

from functools import wraps
import json

from django.contrib import messages
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accountapp.models import Application, JobCategory, Opportunity, UserProfile
from companyapp.models import CompanyProfile
from studentapp.models import Certificate, Education, Experience, StudentDetails, UploadedResume

from .forms import AdminCompanyEditForm, AdminOpportunityForm, AdminStudentEditForm
from .models import (
    AdminActivityLog,
    AdminNotification,
    CertificateReviewRecord,
    CompanyVerificationRecord,
    ContentReport,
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
            return redirect("accountapp:login")
        if not is_admin_user(request.user):
            messages.error(request, "Admin access is required for Platform Management.")
            return redirect("accountapp:dashboard_redirect")
        return view_func(request, *args, **kwargs)

    return _wrapped


def _base_ctx(request, active_menu: str) -> dict:
    return {
        "active_menu": active_menu,
        "admin_display_name": request.user.get_full_name() or request.user.username,
        "unread_admin_notifs": AdminNotification.objects.filter(is_read=False).count(),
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
        target.is_active = not target.is_active
        reason = request.POST.get("reason", "").strip()
        target.save(update_fields=["is_active"])
        st_lbl = "Activated" if target.is_active else "Deactivated"
        log_admin_action(request.user, f"student_{st_lbl.lower()}", "user", target.id, target.username, f"{st_lbl} student '{target.username}'." + (f" Reason: {reason}" if reason else ""))
        notify_user(target, f"Account {st_lbl}", f"Your student account was {st_lbl.lower()} by admin.")
        messages.success(request, f"{st_lbl} student '{target.username}'.")
        return redirect("adminapp:students")

    qs = User.objects.filter(profile__role=UserProfile.ROLE_STUDENT).select_related("profile").order_by("-date_joined")
    q = request.GET.get("q", "").strip()
    active = request.GET.get("active", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(profile__skills__icontains=q))
    if active == "1":
        qs = qs.filter(is_active=True)
    elif active == "0":
        qs = qs.filter(is_active=False)
    if date_from:
        qs = qs.filter(date_joined__date__gte=date_from)

    page_obj = Paginator(qs, 15).get_page(request.GET.get("page"))
    ctx.update({"page_obj": page_obj, "q": q, "selected_active": active, "date_from": date_from})
    return render(request, "adminapp/students.html", ctx)


@admin_required
def student_detail_view(request, user_id: int):
    ctx = _base_ctx(request, "students")
    student = get_object_or_404(User.objects.select_related("profile"), pk=user_id, profile__role=UserProfile.ROLE_STUDENT)
    ctx.update({
        "student": student,
        "details": StudentDetails.objects.filter(user=student).first(),
        "educations": Education.objects.filter(user=student),
        "experiences": Experience.objects.filter(user=student),
        "resumes": UploadedResume.objects.filter(user=student)[:5],
        "applications": Application.objects.filter(applicant=student).select_related("opportunity")[:10],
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
    return redirect("adminapp:students")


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
            messages.success(request, f"Updated verification status for '{cp.company_name}'.")
        return redirect("adminapp:companies")

    companies = (
        CompanyProfile.objects.select_related("user", "verification_record")
        .annotate(jobs_count_annotated=Count("user__posted_opportunities", distinct=True))
        .order_by("-created_at")
    )
    q = request.GET.get("q", "").strip()
    if q:
        companies = companies.filter(Q(company_name__icontains=q) | Q(industry__icontains=q))
    rows = [
        {
            "obj": c,
            "jobs_count": c.jobs_count_annotated,
            "ver_status": c.verification_record.status if hasattr(c, "verification_record") else "Pending",
            "ver_notes": c.verification_record.notes if hasattr(c, "verification_record") else "",
        }
        for c in companies
    ]
    ctx.update({"companies": rows, "q": q, "statuses": [c[0] for c in CompanyVerificationRecord.STATUS_CHOICES]})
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
    cat = request.GET.get("category", "").strip()
    loc = request.GET.get("location", "").strip()
    st = request.GET.get("status", "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(company__icontains=q))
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
    return redirect("accountapp:home")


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
    student.delete()
    log_admin_action(request.user, "student_deleted", "user", user_id, uname, f"Deleted student account '{uname}'.")
    messages.success(request, f"Deleted student '{uname}'.")
    return redirect("adminapp:students")


@admin_required
def company_detail_view(request, company_id: int):
    ctx = _base_ctx(request, "companies")
    cp = get_object_or_404(CompanyProfile.objects.select_related("user", "verification_record"), pk=company_id)
    if request.method == "POST":
        form = AdminCompanyEditForm(request.POST, instance=cp)
        if form.is_valid():
            form.save()
            log_admin_action(request.user, "company_updated", "company", cp.id, cp.company_name, f"Edited company '{cp.company_name}'.")
            messages.success(request, f"Updated company '{cp.company_name}'.")
            return redirect("adminapp:company_detail", company_id=cp.id)
    else:
        form = AdminCompanyEditForm(instance=cp)
    ctx.update({
        "company": cp,
        "form": form,
        "ver_status": cp.verification_record.status if hasattr(cp, "verification_record") else "Pending",
        "postings": Opportunity.objects.filter(posted_by=cp.user).order_by("-created_at"),
    })
    return render(request, "adminapp/company_detail.html", ctx)


@admin_required
@require_POST
def company_delete_view(request, company_id: int):
    cp = get_object_or_404(CompanyProfile, pk=company_id)
    name = cp.company_name
    cp.delete()
    log_admin_action(request.user, "company_deleted", "company", company_id, name, f"Deleted company profile '{name}'.")
    messages.success(request, f"Deleted company '{name}'.")
    return redirect("adminapp:companies")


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

