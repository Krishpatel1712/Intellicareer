"""DRF + JWT API Views for Admin & Platform Management (/adminapp/api/).

Strictly protected by IsAdminRole — Students and Recruiters always get 403.
Every state-changing action writes to AdminActivityLog and notifies affected users.
"""

from __future__ import annotations

from django.contrib.auth.models import User
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accountapp.models import Opportunity, UserProfile
from companyapp.models import CompanyProfile
from studentapp.models import Certificate

from .models import (
    AdminActivityLog,
    AdminNotification,
    CertificateReviewRecord,
    CompanyVerificationRecord,
    ContentReport,
    JobModerationRecord,
)
from accountapp.models import Application
from .serializers import (
    AdminActivityLogSerializer,
    AdminCertificateListSerializer,
    AdminCompanyListSerializer,
    AdminJobListSerializer,
    AdminUserListSerializer,
    ContentReportSerializer,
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


class IsAdminRole(permissions.BasePermission):
    """Allow access ONLY to verified Admin / staff / superuser accounts."""

    def has_permission(self, request, view):
        return is_admin_user(request.user)


@api_view(["GET"])
@permission_classes([IsAdminRole])
def api_admin_dashboard(request):
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    metrics = compute_admin_metrics(date_from, date_to)
    recent_logs = AdminActivityLogSerializer(AdminActivityLog.objects.select_related("admin_user")[:10], many=True).data
    return Response({**metrics, "recent_activity": recent_logs})


# 1. User Management
@api_view(["GET"])
@permission_classes([IsAdminRole])
def api_admin_users(request):
    qs = User.objects.select_related("profile").order_by("-date_joined")
    role = request.GET.get("role", "").strip().lower()
    active = request.GET.get("is_active", "").strip().lower()
    q = request.GET.get("q", "").strip()
    if role in {UserProfile.ROLE_STUDENT, UserProfile.ROLE_RECRUITER, UserProfile.ROLE_ADMIN}:
        qs = qs.filter(profile__role=role)
    if active in {"true", "1"}:
        qs = qs.filter(is_active=True)
    elif active in {"false", "0"}:
        qs = qs.filter(is_active=False)
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q))
    return Response(AdminUserListSerializer(qs, many=True).data)


@api_view(["PATCH", "POST"])
@permission_classes([IsAdminRole])
def api_admin_toggle_user(request, user_id: int):
    target = get_object_or_404(User, pk=user_id)
    if target.pk == request.user.pk:
        return Response({"error": "You cannot deactivate your own admin account."}, status=400)
    if target.is_superuser and not request.user.is_superuser:
        return Response({"error": "Cannot modify a superuser account."}, status=403)

    is_active = request.data.get("is_active")
    if isinstance(is_active, bool):
        target.is_active = is_active
    else:
        target.is_active = not target.is_active
    reason = str(request.data.get("reason", "")).strip()
    target.save(update_fields=["is_active"])

    state_txt = "Activated" if target.is_active else "Deactivated"
    log_admin_action(
        request.user,
        f"user_{state_txt.lower()}",
        "user",
        target.id,
        target.username,
        f"{state_txt} account '{target.username}'." + (f" Reason: {reason}" if reason else ""),
    )
    notify_user(
        target,
        f"Account {state_txt}",
        f"Your IntelliCareer account has been {state_txt.lower()} by platform administration."
        + (f" Note: {reason}" if reason else ""),
    )
    return Response(AdminUserListSerializer(target).data)


# 2. Recruiter & Company Verification Management
@api_view(["GET"])
@permission_classes([IsAdminRole])
def api_admin_companies(request):
    qs = (
        CompanyProfile.objects.select_related("user", "verification_record")
        .annotate(jobs_count_annotated=Count("user__posted_opportunities", distinct=True))
        .order_by("-created_at")
    )
    q = request.GET.get("q", "").strip()
    ver = request.GET.get("status", "").strip()
    if q:
        qs = qs.filter(Q(company_name__icontains=q) | Q(industry__icontains=q) | Q(user__username__icontains=q))
    if ver:
        if ver == CompanyVerificationRecord.STATUS_PENDING:
            qs = qs.filter(Q(verification_record__isnull=True) | Q(verification_record__status=ver))
        else:
            qs = qs.filter(verification_record__status=ver)
    return Response(AdminCompanyListSerializer(qs, many=True).data)


@api_view(["POST", "PATCH"])
@permission_classes([IsAdminRole])
def api_admin_verify_company(request, company_id: int):
    cp = get_object_or_404(CompanyProfile.objects.select_related("user"), pk=company_id)
    new_status = str(request.data.get("status", "")).strip()
    allowed = {c[0] for c in CompanyVerificationRecord.STATUS_CHOICES}
    if new_status not in allowed:
        return Response({"error": f"Invalid status. Choose from: {sorted(allowed)}"}, status=400)
    notes = str(request.data.get("notes", "")).strip()
    rec, _ = CompanyVerificationRecord.objects.update_or_create(
        company_profile=cp,
        defaults={"status": new_status, "reviewed_by": request.user, "notes": notes},
    )
    log_admin_action(
        request.user,
        "company_verification",
        "company",
        cp.id,
        cp.company_name,
        f"Set company verification to '{new_status}'." + (f" Notes: {notes}" if notes else ""),
    )
    notify_user(
        cp.user,
        f"Company Verification: {new_status}",
        f"Your company profile '{cp.company_name}' review status is now '{new_status}'."
        + (f" Notes: {notes}" if notes else ""),
        category="status",
    )
    return Response(AdminCompanyListSerializer(cp).data)


# 3. Job Moderation Management
@api_view(["GET"])
@permission_classes([IsAdminRole])
def api_admin_jobs(request):
    qs = (
        Opportunity.objects.select_related("category", "moderation_record")
        .annotate(app_count_annotated=Count("applications", distinct=True))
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
    return Response(AdminJobListSerializer(qs, many=True).data)


@api_view(["POST", "PATCH"])
@permission_classes([IsAdminRole])
def api_admin_moderate_job(request, job_id: int):
    opp = get_object_or_404(Opportunity, pk=job_id)
    new_status = str(request.data.get("status", "")).strip()
    allowed = {c[0] for c in JobModerationRecord.STATUS_CHOICES}
    if new_status not in allowed:
        return Response({"error": f"Invalid status. Choose from: {sorted(allowed)}"}, status=400)
    notes = str(request.data.get("notes", "")).strip()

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

    log_admin_action(
        request.user,
        "job_moderation",
        "job",
        opp.id,
        opp.title,
        f"Moderated posting '{opp.title}' to '{new_status}'." + (f" Notes: {notes}" if notes else ""),
    )
    if opp.posted_by:
        notify_user(
            opp.posted_by,
            f"Job Moderation: {new_status}",
            f"Your posting '{opp.title}' was set to '{new_status}' by admin."
            + (f" Notes: {notes}" if notes else ""),
            category="status",
        )
    return Response(AdminJobListSerializer(opp).data)


# 4. Manual Certificate Verification Review
@api_view(["GET"])
@permission_classes([IsAdminRole])
def api_admin_certificates(request):
    qs = Certificate.objects.select_related("user", "verification", "admin_review").order_by("-uploaded_at")
    st = request.GET.get("status", "").strip()
    if st:
        if st == CertificateReviewRecord.STATUS_PENDING:
            qs = qs.filter(Q(admin_review__isnull=True) | Q(admin_review__status=st))
        else:
            qs = qs.filter(admin_review__status=st)
    return Response(AdminCertificateListSerializer(qs, many=True).data)


@api_view(["POST", "PATCH"])
@permission_classes([IsAdminRole])
def api_admin_review_certificate(request, cert_id: int):
    cert = get_object_or_404(Certificate.objects.select_related("user"), pk=cert_id)
    new_status = str(request.data.get("status", "")).strip()
    allowed = {c[0] for c in CertificateReviewRecord.STATUS_CHOICES}
    if new_status not in allowed:
        return Response({"error": f"Invalid status. Choose from: {sorted(allowed)}"}, status=400)
    evidence_notes = str(request.data.get("evidence_notes", "")).strip()
    if new_status == CertificateReviewRecord.STATUS_APPROVED and not evidence_notes:
        return Response(
            {"error": "Manual verification evidence notes are required before approving a certificate (OCR text matching alone is insufficient)."},
            status=400,
        )

    CertificateReviewRecord.objects.update_or_create(
        certificate=cert,
        defaults={
            "status": new_status,
            "reviewed_by": request.user,
            "evidence_notes": evidence_notes,
            "reviewed_at": timezone.now(),
        },
    )
    log_admin_action(
        request.user,
        "certificate_review",
        "certificate",
        cert.id,
        cert.original_filename,
        f"Manually reviewed certificate '{cert.original_filename}' as '{new_status}'. Evidence: {evidence_notes or 'None'}",
    )
    notify_user(
        cert.user,
        f"Certificate Review: {new_status}",
        f"Your certificate '{cert.original_filename}' status was updated to '{new_status}'."
        + (f" Reviewer note: {evidence_notes}" if evidence_notes else ""),
    )
    return Response(AdminCertificateListSerializer(cert).data)


# 5. Content Reports & Suspicious Accounts
@api_view(["GET", "POST"])
@permission_classes([IsAdminRole])
def api_admin_reports(request):
    if request.method == "POST":
        serializer = ContentReportSerializer(data=request.data)
        if serializer.is_valid():
            obj = serializer.save(reported_by=request.user)
            log_admin_action(request.user, "report_created", obj.target_type, obj.id, str(obj), obj.reason[:180])
            return Response(ContentReportSerializer(obj).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=400)

    qs = ContentReport.objects.select_related("reported_by", "target_user", "target_opportunity")
    st = request.GET.get("status", "").strip()
    if st:
        qs = qs.filter(status=st)
    return Response(ContentReportSerializer(qs, many=True).data)


@api_view(["PATCH", "POST"])
@permission_classes([IsAdminRole])
def api_admin_resolve_report(request, report_id: int):
    rep = get_object_or_404(ContentReport, pk=report_id)
    new_status = str(request.data.get("status", "")).strip()
    allowed = {c[0] for c in ContentReport.STATUS_CHOICES}
    if new_status not in allowed:
        return Response({"error": "Invalid report status."}, status=400)
    rep.status = new_status
    rep.admin_notes = str(request.data.get("admin_notes", rep.admin_notes)).strip()
    rep.resolved_by = request.user
    rep.save()
    log_admin_action(
        request.user,
        "report_updated",
        "report",
        rep.id,
        f"Report #{rep.id}",
        f"Updated report status to '{new_status}'.",
    )
    return Response(ContentReportSerializer(rep).data)


# 6. Activity Logs & CSV/PDF Report Exports
@api_view(["GET"])
@permission_classes([IsAdminRole])
def api_admin_logs(request):
    qs = AdminActivityLog.objects.select_related("admin_user")[:100]
    return Response(AdminActivityLogSerializer(qs, many=True).data)


@api_view(["GET"])
@permission_classes([IsAdminRole])
def api_admin_export_report(request):
    report_type = request.GET.get("type", "students").strip().lower()
    # Use file_format to avoid colliding with DRF's built-in ?format= content negotiation param
    fmt = (request.GET.get("file_format") or request.GET.get("export_format") or "csv").strip().lower()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    headers, rows = build_report_rows(report_type, date_from, date_to)

    if fmt == "pdf":
        data = rows_to_pdf_bytes(f"IntelliCareer Admin Report — {report_type.title()}", headers, rows)
        resp = HttpResponse(data, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="intellicareer_{report_type}_report.pdf"'
        return resp

    data = rows_to_csv_bytes(headers, rows)
    resp = HttpResponse(data, content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="intellicareer_{report_type}_report.csv"'
    return resp


# 7. Dedicated Students, Recruiters, Applications, Notifications & Profile APIs
@api_view(["GET"])
@permission_classes([IsAdminRole])
def api_admin_students(request):
    qs = User.objects.filter(profile__role=UserProfile.ROLE_STUDENT).select_related("profile").order_by("-date_joined")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(profile__skills__icontains=q))
    return Response(AdminUserListSerializer(qs, many=True).data)


@api_view(["GET"])
@permission_classes([IsAdminRole])
def api_admin_recruiters(request):
    qs = User.objects.filter(profile__role=UserProfile.ROLE_RECRUITER).select_related("profile").order_by("-date_joined")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(email__icontains=q) | Q(profile__company_name__icontains=q))
    return Response(AdminUserListSerializer(qs, many=True).data)


@api_view(["GET"])
@permission_classes([IsAdminRole])
def api_admin_applications(request):
    qs = Application.objects.select_related("opportunity", "applicant").order_by("-created_at")
    q = request.GET.get("q", "").strip()
    st = request.GET.get("status", "").strip()
    if q:
        qs = qs.filter(Q(full_name__icontains=q) | Q(email__icontains=q) | Q(opportunity__title__icontains=q) | Q(opportunity__company__icontains=q))
    if st:
        qs = qs.filter(status__iexact=st)
    return Response([
        {
            "id": a.id,
            "student_name": a.full_name,
            "student_email": a.email,
            "job_title": a.opportunity.title,
            "company": a.opportunity.company,
            "status": a.status,
            "created_at": a.created_at,
        }
        for a in qs
    ])


@api_view(["PATCH", "POST"])
@permission_classes([IsAdminRole])
def api_admin_update_application_status(request, app_id: int):
    app_obj = get_object_or_404(Application.objects.select_related("opportunity", "applicant"), pk=app_id)
    new_status = str(request.data.get("status", "")).strip()
    allowed = {c[0] for c in Application.STATUS_CHOICES}
    if new_status not in allowed:
        return Response({"error": f"Invalid status. Choose from: {sorted(allowed)}"}, status=400)
    old_status = app_obj.status
    app_obj.status = new_status
    app_obj.save(update_fields=["status", "updated_at"])
    log_admin_action(
        request.user, "application_status", "application", app_obj.id,
        f"{app_obj.full_name} → {app_obj.opportunity.title}",
        f"Changed status from '{old_status}' to '{new_status}'.",
    )
    if app_obj.applicant:
        notify_user(app_obj.applicant, f"Application Update: {new_status}", f"Your application for '{app_obj.opportunity.title}' changed to '{new_status}'.", "application")
    if app_obj.opportunity.posted_by:
        notify_user(app_obj.opportunity.posted_by, f"Admin Application Update", f"Application by {app_obj.full_name} for '{app_obj.opportunity.title}' was set to '{new_status}'.", "status")
    return Response({"id": app_obj.id, "status": app_obj.status})


@api_view(["GET"])
@permission_classes([IsAdminRole])
def api_admin_notifications(request):
    qs = AdminNotification.objects.all()
    flt = request.GET.get("filter", "").strip().lower()
    if flt == "unread":
        qs = qs.filter(is_read=False)
    elif flt == "read":
        qs = qs.filter(is_read=True)
    return Response([
        {"id": n.id, "title": n.title, "message": n.message, "category": n.category, "link_url": n.link_url, "is_read": n.is_read, "created_at": n.created_at}
        for n in qs[:60]
    ])


@api_view(["POST"])
@permission_classes([IsAdminRole])
def api_admin_mark_notification_read(request, notif_id: int):
    n = get_object_or_404(AdminNotification, pk=notif_id)
    n.is_read = True
    n.save(update_fields=["is_read"])
    return Response({"id": n.id, "is_read": True})


@api_view(["POST"])
@permission_classes([IsAdminRole])
def api_admin_mark_all_notifications_read(request):
    count = AdminNotification.objects.filter(is_read=False).update(is_read=True)
    return Response({"marked_read": count})

