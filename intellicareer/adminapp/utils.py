"""Shared helpers for admin logging, notifications, analytics, CSV & PDF exports."""

from __future__ import annotations

import csv
from datetime import timedelta
import io
from typing import Any

from django.contrib.auth.models import User
from django.db.models import Count
from django.db.models.functions import TruncMonth
from django.utils import timezone

from accountapp.models import Application, Opportunity, UserProfile
from companyapp.models import CompanyNotification, CompanyProfile
from studentapp.models import Certificate, MockInterviewSession
from studentapp.models import Notification as StudentNotification

from .models import AdminActivityLog, CertificateReviewRecord, CompanyVerificationRecord, ContentReport


def is_admin_user(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser or user.is_staff:
        return True
    p = UserProfile.objects.filter(user=user).first()
    return bool(p and p.role == UserProfile.ROLE_ADMIN)


def log_admin_action(
    admin_user,
    action_type: str,
    target_type: str,
    target_id: int | None,
    target_label: str,
    description: str,
) -> AdminActivityLog:
    return AdminActivityLog.objects.create(
        admin_user=admin_user,
        action_type=action_type,
        target_type=target_type,
        target_id=target_id,
        target_label=target_label[:200],
        description=description,
    )


def notify_user(target_user: User, title: str, message: str, category: str = "system") -> None:
    """Send a real notification to a Student or Recruiter using existing models."""
    profile = UserProfile.objects.filter(user=target_user).first()
    if profile and profile.role == UserProfile.ROLE_RECRUITER:
        cat = category if category in {"application", "interview", "status", "deadline"} else CompanyNotification.CATEGORY_STATUS
        CompanyNotification.objects.create(
            company=target_user,
            title=title[:160],
            message=message,
            category=cat,
            link_url="/company/notifications/",
        )
    else:
        cat = category if category in {"application", "interview", "recommendation", "system"} else StudentNotification.CATEGORY_SYSTEM
        StudentNotification.objects.create(
            user=target_user,
            title=title[:150],
            message=message,
            category=cat,
            link_url="/student/notifications/",
        )


def resolve_date_range(preset: str = "", date_from: str = "", date_to: str = "") -> tuple[str, str]:
    today = timezone.now().date()
    p = (preset or "").strip().lower()
    if p == "today":
        return today.isoformat(), today.isoformat()
    if p == "7d":
        return (today - timedelta(days=7)).isoformat(), today.isoformat()
    if p == "30d":
        return (today - timedelta(days=30)).isoformat(), today.isoformat()
    if p == "90d":
        return (today - timedelta(days=90)).isoformat(), today.isoformat()
    if p == "180d":
        return (today - timedelta(days=180)).isoformat(), today.isoformat()
    return date_from.strip(), date_to.strip()


def compute_admin_metrics(date_from: str = "", date_to: str = "", preset: str = "") -> dict[str, Any]:
    """Compute real MySQL-backed platform statistics & chart series."""
    date_from, date_to = resolve_date_range(preset, date_from, date_to)
    users_qs = User.objects.all()
    opps_qs = Opportunity.objects.all()
    apps_qs = Application.objects.all()
    certs_qs = Certificate.objects.all()
    mock_qs = MockInterviewSession.objects.all()
    comp_qs = CompanyProfile.objects.all()

    if date_from:
        users_qs = users_qs.filter(date_joined__date__gte=date_from)
        opps_qs = opps_qs.filter(created_at__date__gte=date_from)
        apps_qs = apps_qs.filter(created_at__date__gte=date_from)
        certs_qs = certs_qs.filter(uploaded_at__date__gte=date_from)
        mock_qs = mock_qs.filter(created_at__date__gte=date_from)
        comp_qs = comp_qs.filter(created_at__date__gte=date_from)
    if date_to:
        users_qs = users_qs.filter(date_joined__date__lte=date_to)
        opps_qs = opps_qs.filter(created_at__date__lte=date_to)
        apps_qs = apps_qs.filter(created_at__date__lte=date_to)
        certs_qs = certs_qs.filter(uploaded_at__date__lte=date_to)
        mock_qs = mock_qs.filter(created_at__date__lte=date_to)
        comp_qs = comp_qs.filter(created_at__date__lte=date_to)

    students_qs = UserProfile.objects.filter(role=UserProfile.ROLE_STUDENT, user__in=users_qs)
    recruiters_qs = UserProfile.objects.filter(role=UserProfile.ROLE_RECRUITER, user__in=users_qs)
    today = timezone.now().date()
    today_regs = User.objects.filter(date_joined__date=today).count()

    # Certificate counts
    verified_certs = CertificateReviewRecord.objects.filter(
        certificate__in=certs_qs, status=CertificateReviewRecord.STATUS_APPROVED
    ).count()
    non_pending_certs = CertificateReviewRecord.objects.filter(
        certificate__in=certs_qs
    ).exclude(status=CertificateReviewRecord.STATUS_PENDING).count()
    pending_certs = max(0, certs_qs.count() - non_pending_certs)

    open_reports = ContentReport.objects.filter(
        status__in=[ContentReport.STATUS_OPEN, ContentReport.STATUS_REVIEW]
    ).count()

    # Monthly trend charts
    stu_monthly = (
        students_qs.annotate(month=TruncMonth("user__date_joined"))
        .values("month").annotate(cnt=Count("id")).order_by("month")
    )
    rec_monthly = (
        recruiters_qs.annotate(month=TruncMonth("user__date_joined"))
        .values("month").annotate(cnt=Count("id")).order_by("month")
    )
    job_monthly = (
        opps_qs.annotate(month=TruncMonth("created_at"))
        .values("month").annotate(cnt=Count("id")).order_by("month")
    )
    app_monthly = (
        apps_qs.annotate(month=TruncMonth("created_at"))
        .values("month").annotate(cnt=Count("id")).order_by("month")
    )
    cat_dist = (
        opps_qs.values("category__title").annotate(cnt=Count("id")).order_by("-cnt")
    )
    app_by_status = apps_qs.values("status").annotate(cnt=Count("id")).order_by("-cnt")
    cert_status = (
        CertificateReviewRecord.objects.filter(certificate__in=certs_qs)
        .values("status").annotate(cnt=Count("id"))
    )

    approved_comp_count = CompanyVerificationRecord.objects.filter(
        company_profile__in=comp_qs, status=CompanyVerificationRecord.STATUS_APPROVED
    ).count()
    non_pending_comp_count = CompanyVerificationRecord.objects.filter(
        company_profile__in=comp_qs
    ).exclude(status=CompanyVerificationRecord.STATUS_PENDING).count()
    pending_comp_count = max(0, comp_qs.count() - non_pending_comp_count)

    return {
        "total_students": students_qs.count(),
        "total_recruiters": recruiters_qs.count(),
        "total_companies": comp_qs.count(),
        "approved_companies": approved_comp_count,
        "pending_companies": pending_comp_count,
        "active_users": users_qs.filter(is_active=True).count(),
        "inactive_users": users_qs.filter(is_active=False).count(),
        "today_registrations": today_regs,
        "total_jobs": opps_qs.count(),
        "total_jobs_only": opps_qs.filter(opportunity_type=Opportunity.TYPE_JOB).count(),
        "total_internships": opps_qs.filter(opportunity_type=Opportunity.TYPE_INTERNSHIP).count(),
        "active_jobs": opps_qs.filter(is_active=True).count(),
        "closed_jobs": opps_qs.filter(listing_status=Opportunity.STATUS_CLOSED).count(),
        "total_applications": apps_qs.count(),
        "pending_applications": apps_qs.filter(status__in=["Pending", "Applied", "Submitted", "Under Review"]).count(),
        "shortlisted_candidates": apps_qs.filter(status="Shortlisted").count(),
        "rejected_applications": apps_qs.filter(status="Rejected").count(),
        "total_certificates": certs_qs.count(),
        "pending_certificates": pending_certs,
        "verified_certificates": verified_certs,
        "total_mock_interviews": mock_qs.count(),
        "open_reports": open_reports,
        "date_from": date_from,
        "date_to": date_to,
        "charts": {
            "student_trends": {
                "labels": [r["month"].strftime("%b %Y") for r in stu_monthly if r["month"]],
                "values": [r["cnt"] for r in stu_monthly if r["month"]],
            },
            "recruiter_trends": {
                "labels": [r["month"].strftime("%b %Y") for r in rec_monthly if r["month"]],
                "values": [r["cnt"] for r in rec_monthly if r["month"]],
            },
            "jobs_monthly": {
                "labels": [r["month"].strftime("%b %Y") for r in job_monthly if r["month"]],
                "values": [r["cnt"] for r in job_monthly if r["month"]],
            },
            "applications_monthly": {
                "labels": [r["month"].strftime("%b %Y") for r in app_monthly if r["month"]],
                "values": [r["cnt"] for r in app_monthly if r["month"]],
            },
            "applications_by_status": {
                "labels": [r["status"] for r in app_by_status],
                "values": [r["cnt"] for r in app_by_status],
            },
            "job_categories": {
                "labels": [r["category__title"] or "Uncategorized" for r in cat_dist],
                "values": [r["cnt"] for r in cat_dist],
            },
            "certificates_by_review": {
                "labels": [r["status"] for r in cert_status],
                "values": [r["cnt"] for r in cert_status],
            },
        },
        "generated_at": timezone.now().isoformat(),
    }


def build_report_rows(report_type: str, date_from: str = "", date_to: str = "", preset: str = "") -> tuple[list[str], list[list[str]]]:
    """Return (headers, rows) for CSV/PDF export from live MySQL queries."""
    date_from, date_to = resolve_date_range(preset, date_from, date_to)
    if report_type == "students":
        qs = UserProfile.objects.filter(role=UserProfile.ROLE_STUDENT).select_related("user")
        if date_from:
            qs = qs.filter(user__date_joined__date__gte=date_from)
        if date_to:
            qs = qs.filter(user__date_joined__date__lte=date_to)
        return (
            ["ID", "Username", "Name", "Email", "Active", "College", "Degree", "Joined"],
            [
                [
                    str(p.user.id), p.user.username, p.user.get_full_name() or p.user.username, p.user.email,
                    "Yes" if p.user.is_active else "No", p.college, p.degree, p.user.date_joined.strftime("%Y-%m-%d"),
                ]
                for p in qs
            ],
        )
    if report_type == "recruiters":
        qs = CompanyProfile.objects.select_related("user", "verification_record")
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
        return (
            ["Company", "Username", "Email", "Industry", "Location", "Verification", "Joined"],
            [
                [
                    c.company_name, c.user.username, c.company_email or c.user.email,
                    c.industry, c.location,
                    c.verification_record.status if hasattr(c, "verification_record") else "Pending",
                    c.created_at.strftime("%Y-%m-%d"),
                ]
                for c in qs
            ],
        )
    if report_type == "jobs":
        qs = Opportunity.objects.select_related("category", "moderation_record")
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
        return (
            ["Title", "Company", "Type", "Category", "Status", "Moderation", "Posted"],
            [
                [
                    o.title, o.company, o.get_opportunity_type_display(),
                    o.category.title if o.category else "", o.listing_status,
                    o.moderation_record.status if hasattr(o, "moderation_record") else "Approved",
                    o.created_at.strftime("%Y-%m-%d"),
                ]
                for o in qs
            ],
        )
    if report_type == "applications":
        qs = Application.objects.select_related("opportunity")
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
        return (
            ["Applicant", "Email", "Opportunity", "Company", "Status", "Applied On"],
            [
                [a.full_name, a.email, a.opportunity.title, a.opportunity.company, a.status, a.created_at.strftime("%Y-%m-%d")]
                for a in qs
            ],
        )
    if report_type == "certificates":
        qs = Certificate.objects.select_related("user", "admin_review", "verification")
        if date_from:
            qs = qs.filter(uploaded_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(uploaded_at__date__lte=date_to)
        return (
            ["Student", "File", "Issuer", "OCR Check", "Admin Review", "Uploaded"],
            [
                [
                    c.user.username, c.original_filename, c.issuer_input,
                    c.verification.status if hasattr(c, "verification") else "none",
                    c.admin_review.status if hasattr(c, "admin_review") else "Pending",
                    c.uploaded_at.strftime("%Y-%m-%d"),
                ]
                for c in qs
            ],
        )
    qs = AdminActivityLog.objects.select_related("admin_user")
    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)
    return (
        ["Action", "Target Type", "Target", "Admin", "Timestamp"],
        [
            [
                l.action_type, l.target_type, l.target_label,
                l.admin_user.username if l.admin_user else "system",
                l.created_at.strftime("%Y-%m-%d %H:%M"),
            ]
            for l in qs[:500]
        ],
    )


def rows_to_csv_bytes(headers: list[str], rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def _pdf_escape(text: str) -> str:
    safe = (text or "").encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def rows_to_pdf_bytes(title: str, headers: list[str], rows: list[list[str]]) -> bytes:
    lines = [title, f"Generated: {timezone.now():%Y-%m-%d %H:%M UTC}", "", " | ".join(headers), "-" * 92]
    for row in rows[:45]:
        lines.append(" | ".join(str(c)[:22] for c in row))
    if len(rows) > 45:
        lines.append(f"... ({len(rows) - 45} additional rows omitted; use CSV for full export)")

    content_cmds = ["BT", "/F1 9 Tf", "40 800 Td", "14 TL"]
    for idx, ln in enumerate(lines):
        esc = _pdf_escape(ln)
        content_cmds.append(f"({esc}) Tj" if idx == 0 else f"T* ({esc}) Tj")
    content_cmds.append("ET")
    stream = "\n".join(content_cmds).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1") + stream + b"\nendstream endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    return bytes(out)
