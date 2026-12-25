"""Reusable, safe Gmail SMTP HTML email notification service for IntelliCareer.

- Uses Django EmailMultiAlternatives with responsive HTML + plain-text fallback.
- Validates email addresses before sending.
- Prevents duplicate sends using Django's cache backend with a TTL dedup key.
- Catches SMTP/network errors and logs safely without ever exposing credentials.
- Supports optional non-blocking background thread dispatch when EMAIL_ASYNC=True.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import smtplib
import threading

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.html import strip_tags

logger = logging.getLogger("intellicareer.email")


def _site_url(path_or_url: str) -> str:
    if not path_or_url:
        return getattr(settings, "SITE_BASE_URL", "http://127.0.0.1:8000")
    if path_or_url.startswith(("http://", "https://")):
        return path_or_url
    base = getattr(settings, "SITE_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    return f"{base}{path_or_url if path_or_url.startswith('/') else '/' + path_or_url}"


def _is_valid_email(email: str | None) -> bool:
    if not email:
        return False
    try:
        validate_email(email.strip())
        return True
    except ValidationError:
        return False


def _deliver(subject: str, text_body: str, html_body: str, recipient: str) -> bool:
    from django.core.mail import get_connection

    backend = str(getattr(settings, "EMAIL_BACKEND", ""))
    from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "support@intellicareer.in")
    connection = None

    # Use active encrypted DB SMTP configuration automatically outside locmem tests
    if "locmem" not in backend.lower():
        try:
            from adminapp.email_config_service import get_effective_smtp_settings

            eff = get_effective_smtp_settings()
            if eff.get("source") == "database" and eff.get("password_configured"):
                from_email = eff["sender_email"]
                connection = get_connection(
                    backend="django.core.mail.backends.smtp.EmailBackend",
                    host=eff["host"],
                    port=eff["port"],
                    username=eff["sender_email"],
                    password=eff["password"],
                    use_tls=eff["use_tls"],
                    timeout=getattr(settings, "EMAIL_TIMEOUT", 15),
                )
        except Exception:
            connection = None

    try:
        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=from_email,
            to=[recipient],
            connection=connection,
        )
        msg.attach_alternative(html_body, "text/html")
        sent = msg.send(fail_silently=False)
        return bool(sent)
    except (smtplib.SMTPException, OSError) as exc:
        logger.warning("Email delivery failed (subject=%r, to=%s): %s", subject, recipient, exc.__class__.__name__)
        return False
    except Exception as exc:  # pragma: no cover - defensive guard
        logger.exception("Unexpected email error (subject=%r, to=%s): %s", subject, recipient, exc.__class__.__name__)
        return False


def send_templated_email(
    *,
    subject: str,
    template_name: str,
    recipient: str,
    context: dict,
    dedup_key: str | None = None,
    dedup_ttl: int = 300,
) -> bool:
    """Render and send a branded HTML email with validation, dedup, and safe error handling."""
    clean_to = (recipient or "").strip().lower()
    if not _is_valid_email(clean_to):
        logger.info("Skipped email with invalid recipient: %r", recipient)
        return False

    if dedup_key:
        hashed = "ic_mail_" + hashlib.sha256(f"{dedup_key}:{clean_to}".encode("utf-8")).hexdigest()[:32]
        if not cache.add(hashed, True, timeout=dedup_ttl):
            logger.info("Skipped duplicate email for dedup_key=%s to=%s", dedup_key, clean_to)
            return False

    full_ctx = {
        "subject": subject,
        "site_url": getattr(settings, "SITE_BASE_URL", "http://127.0.0.1:8000"),
        **context,
    }
    html_body = render_to_string(f"emails/{template_name}", full_ctx)
    text_body = strip_tags(html_body).strip()

    if getattr(settings, "EMAIL_ASYNC", False):
        thread = threading.Thread(
            target=_deliver,
            args=(subject, text_body, html_body, clean_to),
            daemon=True,
        )
        thread.start()
        return True
    return _deliver(subject, text_body, html_body, clean_to)


def _student_allows_email(user) -> bool:
    if not user:
        return True
    prefs = getattr(user, "student_settings", None)
    return True if prefs is None else bool(prefs.email_notifications)


def _company_allows_email(user, field: str = "email_on_application") -> bool:
    if not user:
        return True
    prefs = getattr(user, "company_settings", None)
    return True if prefs is None else bool(getattr(prefs, field, True))


def _company_recipient(opportunity) -> str:
    owner = getattr(opportunity, "posted_by", None)
    if not owner:
        return ""
    cp = getattr(owner, "company_profile", None)
    if cp and _is_valid_email(cp.company_email):
        return cp.company_email
    return owner.email or ""


def send_welcome_email(user, role: str) -> bool:
    if not user or not user.email:
        return False
    is_company = role == "recruiter"
    dash_path = reverse("companyapp:dashboard") if is_company else reverse("studentapp:dashboard")
    return send_templated_email(
        subject="Welcome to IntelliCareer!",
        template_name="welcome.html",
        recipient=user.email,
        context={
            "user_name": user.get_full_name() or user.username,
            "role_label": "Company / Recruiter" if is_company else "Student",
            "is_company": is_company,
            "dashboard_url": _site_url(dash_path),
        },
        dedup_key=f"welcome:{user.id}",
        dedup_ttl=3600,
    )


def send_application_confirmation_email(application) -> bool:
    if application.applicant and not _student_allows_email(application.applicant):
        return False
    opp = application.opportunity
    return send_templated_email(
        subject=f"Application Received: {opp.title} at {opp.company}",
        template_name="application_confirmation.html",
        recipient=application.email,
        context={
            "user_name": application.full_name,
            "job_title": opp.title,
            "company_name": opp.company,
            "opp_type": opp.get_opportunity_type_display(),
            "location": opp.location,
            "dashboard_url": _site_url(reverse("studentapp:my_applications")),
        },
        dedup_key=f"app_confirm:{application.id}",
    )


def send_new_application_company_email(application) -> bool:
    opp = application.opportunity
    owner = opp.posted_by
    if not owner or not _company_allows_email(owner, "email_on_application"):
        return False
    recipient = _company_recipient(opp)
    if not recipient:
        return False
    return send_templated_email(
        subject=f"New Application for {opp.title} — {application.full_name}",
        template_name="new_application_company.html",
        recipient=recipient,
        context={
            "user_name": opp.company,
            "applicant_name": application.full_name,
            "applicant_email": application.email,
            "job_title": opp.title,
            "company_name": opp.company,
            "opp_type": opp.get_opportunity_type_display(),
            "dashboard_url": _site_url(reverse("companyapp:application_detail", args=[application.id])),
        },
        dedup_key=f"app_company:{application.id}",
    )


def send_application_status_email(application) -> bool:
    if application.applicant and not _student_allows_email(application.applicant):
        return False
    status = application.status
    if status == "Shortlisted":
        template = "application_shortlisted.html"
        subject = f"Congratulations! Shortlisted for {application.opportunity.title}"
    elif status == "Rejected":
        template = "application_rejected.html"
        subject = f"Application Update: {application.opportunity.title} at {application.opportunity.company}"
    else:
        return False
    opp = application.opportunity
    return send_templated_email(
        subject=subject,
        template_name=template,
        recipient=application.email,
        context={
            "user_name": application.full_name,
            "job_title": opp.title,
            "company_name": opp.company,
            "status": status,
            "dashboard_url": _site_url(reverse("studentapp:my_applications")),
        },
        dedup_key=f"app_status:{application.id}:{status}",
    )


def send_interview_scheduled_email(interview) -> bool:
    student = interview.student
    if not student or not student.email or not _student_allows_email(student):
        return False
    cp = getattr(interview.company, "company_profile", None)
    company_name = cp.company_name if cp else interview.opportunity.company
    return send_templated_email(
        subject=f"Interview Scheduled: {interview.opportunity.title} — {company_name}",
        template_name="interview_scheduled.html",
        recipient=student.email,
        context={
            "user_name": student.get_full_name() or student.username,
            "job_title": interview.opportunity.title,
            "company_name": company_name,
            "interview_date": interview.interview_date.strftime("%d %b %Y"),
            "interview_time": interview.interview_time.strftime("%I:%M %p"),
            "mode": interview.mode,
            "meeting_link": interview.meeting_link,
            "location": interview.location,
            "notes": interview.notes,
            "dashboard_url": _site_url(reverse("studentapp:my_applications")),
        },
        dedup_key=f"iv_sched:{interview.id}:{interview.interview_date}:{interview.interview_time}",
    )


def send_interview_reminder_email(interview) -> bool:
    student = interview.student
    if not student or not student.email:
        return False
    prefs = getattr(student, "student_settings", None)
    if prefs and not prefs.interview_reminders:
        return False
    cp = getattr(interview.company, "company_profile", None)
    company_name = cp.company_name if cp else interview.opportunity.company
    return send_templated_email(
        subject=f"Reminder: Upcoming Interview for {interview.opportunity.title}",
        template_name="interview_reminder.html",
        recipient=student.email,
        context={
            "user_name": student.get_full_name() or student.username,
            "job_title": interview.opportunity.title,
            "company_name": company_name,
            "interview_date": interview.interview_date.strftime("%d %b %Y"),
            "interview_time": interview.interview_time.strftime("%I:%M %p"),
            "mode": interview.mode,
            "meeting_link": interview.meeting_link,
            "location": interview.location,
            "dashboard_url": _site_url(reverse("studentapp:my_applications")),
        },
        dedup_key=f"iv_remind:{interview.id}:{interview.interview_date}",
        dedup_ttl=86400,
    )


def send_job_posted_email(opportunity) -> bool:
    owner = opportunity.posted_by
    if not owner:
        return False
    recipient = _company_recipient(opportunity)
    if not recipient:
        return False
    opp_type = opportunity.get_opportunity_type_display()
    dash_path = (
        reverse("companyapp:manage_internships")
        if opportunity.opportunity_type == "internship"
        else reverse("companyapp:manage_jobs")
    )
    return send_templated_email(
        subject=f"{opp_type} Published: {opportunity.title}",
        template_name="job_posted.html",
        recipient=recipient,
        context={
            "user_name": opportunity.company,
            "job_title": opportunity.title,
            "company_name": opportunity.company,
            "opp_type": opp_type,
            "location": opportunity.location,
            "listing_status": opportunity.listing_status,
            "dashboard_url": _site_url(dash_path),
        },
        dedup_key=f"opp_posted:{opportunity.id}",
    )


def send_company_verification_email(company_profile, status: str, notes: str = "") -> bool:
    """Send Admin Approval / Rejection notification email to a registered company."""
    recipient = company_profile.company_email or company_profile.user.email
    if not recipient:
        return False
    is_approved = status == "Approved"
    subject = (
        f"Company Approved: {company_profile.company_name} is now live on IntelliCareer"
        if is_approved
        else f"Company Review Update: {company_profile.company_name} — {status}"
    )
    return send_templated_email(
        subject=subject,
        template_name="company_verification.html",
        recipient=recipient,
        context={
            "user_name": company_profile.company_name,
            "company_name": company_profile.company_name,
            "status": status,
            "is_approved": is_approved,
            "notes": notes,
            "dashboard_url": _site_url(reverse("companyapp:dashboard")),
        },
        dedup_key=f"company_ver:{company_profile.id}:{status}",
    )


# ---------------------------------------------------------------------------
# Cache-Backed Hashed OTP Email Verification (No plaintext OTPs stored!)
# ---------------------------------------------------------------------------
OTP_TTL_SECONDS = 300          # 5 minutes
OTP_RESEND_COOLDOWN_SECONDS = 60
OTP_MAX_ATTEMPTS = 5


def _otp_cache_keys(user_id: int, purpose: str) -> tuple[str, str, str]:
    base = f"ic_otp_{purpose}_{user_id}"
    return base, f"{base}_attempts", f"{base}_cooldown"


def _hash_otp(user_id: int, code: str, purpose: str) -> str:
    secret = getattr(settings, "SECRET_KEY", "intellicareer").encode("utf-8")
    payload = f"{purpose}:{user_id}:{code}".encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def send_otp_verification_email(
    user,
    purpose: str = "email_verification",
    *,
    enforce_cooldown: bool = True,
    subject: str = "Your IntelliCareer Verification Code",
) -> tuple[bool, str]:
    """Generate a 6-digit CSPRNG OTP, store ONLY its HMAC-SHA256 hash, and send via Gmail SMTP."""
    if not user or not _is_valid_email(user.email):
        return False, "A valid email address is required."

    otp_key, attempts_key, cooldown_key = _otp_cache_keys(user.id, purpose)
    if enforce_cooldown and cache.get(cooldown_key):
        return False, "Please wait 60 seconds before requesting a new verification code."

    code = f"{secrets.randbelow(1_000_000):06d}"
    cache.set(otp_key, _hash_otp(user.id, code, purpose), timeout=OTP_TTL_SECONDS)
    cache.set(attempts_key, 0, timeout=OTP_TTL_SECONDS)
    cache.set(cooldown_key, True, timeout=OTP_RESEND_COOLDOWN_SECONDS)

    sent = send_templated_email(
        subject=subject,
        template_name="otp_verification.html",
        recipient=user.email,
        context={
            "user_name": user.get_full_name() or user.username,
            "otp_code": code,
            "expires_minutes": OTP_TTL_SECONDS // 60,
            "dashboard_url": _site_url(reverse("accountapp:verify_email")),
        },
        dedup_key=None,  # cooldown key handles rate-limiting
    )
    if not sent:
        return False, "Could not send verification email right now. Please check email settings and try again."
    return True, "Verification code sent to your email address."


def verify_otp_code(user, submitted_code: str, purpose: str = "email_verification") -> tuple[bool, str]:
    """Validate a submitted OTP against its stored hash with expiration, single-use, and attempt limits."""
    code = (submitted_code or "").strip()
    if not code.isdigit() or len(code) != 6:
        return False, "Please enter a valid 6-digit verification code."

    otp_key, attempts_key, _ = _otp_cache_keys(user.id, purpose)
    stored_hash = cache.get(otp_key)
    if not stored_hash:
        return False, "Verification code has expired or was not requested. Please resend a new code."

    attempts = int(cache.get(attempts_key) or 0) + 1
    if attempts > OTP_MAX_ATTEMPTS:
        cache.delete(otp_key)
        cache.delete(attempts_key)
        return False, "Too many incorrect attempts. Please request a new verification code."

    if not hmac.compare_digest(stored_hash, _hash_otp(user.id, code, purpose)):
        cache.set(attempts_key, attempts, timeout=OTP_TTL_SECONDS)
        remaining = max(0, OTP_MAX_ATTEMPTS - attempts)
        return False, f"Invalid verification code. {remaining} attempt(s) remaining."

    # Single-use: invalidate immediately on success
    cache.delete(otp_key)
    cache.delete(attempts_key)
    return True, "Email verified successfully!"


def send_admin_alert_email(title: str, message: str, link_path: str = "/adminapp/notifications/") -> bool:
    """Send branded HTML alert email to the configured admin sender email (never raises)."""
    admin_to = (getattr(settings, "EMAIL_HOST_USER", "") or getattr(settings, "DEFAULT_FROM_EMAIL", "")).strip()
    if not _is_valid_email(admin_to):
        return False
    return send_templated_email(
        subject=f"[IntelliCareer Admin] {title}",
        template_name="admin_alert.html",
        recipient=admin_to,
        context={
            "user_name": "Admin",
            "alert_title": title,
            "alert_message": message,
            "dashboard_url": _site_url(link_path),
        },
        dedup_key=f"admin_alert:{title}:{message[:80]}",
        dedup_ttl=300,
    )


def send_contact_confirmation_email(contact_msg) -> bool:
    """Send confirmation email to a Contact Us visitor (login not required)."""
    if not contact_msg or not _is_valid_email(contact_msg.email):
        return False
    return send_templated_email(
        subject=f"We received your message — {contact_msg.subject}",
        template_name="contact_confirmation.html",
        recipient=contact_msg.email,
        context={
            "user_name": contact_msg.name,
            "contact_subject": contact_msg.subject,
            "contact_message": contact_msg.message,
            "dashboard_url": _site_url(reverse("accountapp:home")),
        },
        dedup_key=f"contact_confirm:{contact_msg.id}",
    )


def _security_url() -> str:
    try:
        return _site_url(reverse("accountapp:security_center"))
    except Exception:
        return _site_url("/account/security/")


def send_new_device_login_email(user, *, browser: str = "", device: str = "", ip: str = "", location: str = "") -> bool:
    if not user or not user.email:
        return False
    return send_templated_email(
        subject="Security Alert: New Device Login on IntelliCareer",
        template_name="security_alert.html",
        recipient=user.email,
        context={
            "user_name": user.get_full_name() or user.username,
            "alert_title": "New Device Login Detected",
            "alert_message": "Your IntelliCareer account was signed in from a browser or device we haven't seen before.",
            "details": [
                ("Browser", browser or "Unknown"),
                ("Device", device or "Unknown"),
                ("Location", location or "Unknown"),
                ("IP Address", ip or "Unknown"),
            ],
            "dashboard_url": _security_url(),
        },
        dedup_key=f"new_device:{user.id}:{browser}:{device}:{ip}",
        dedup_ttl=600,
    )


def send_suspicious_login_email(user, *, reason: str = "", ip: str = "", browser: str = "", device: str = "") -> bool:
    if not user or not user.email:
        return False
    return send_templated_email(
        subject="Security Alert: Suspicious Login Activity Detected",
        template_name="security_alert.html",
        recipient=user.email,
        context={
            "user_name": user.get_full_name() or user.username,
            "alert_title": "Suspicious Login Attempt",
            "alert_message": reason or "We noticed repeated failed or suspicious login attempts on your account.",
            "details": [
                ("Browser", browser or "Unknown"),
                ("Device", device or "Unknown"),
                ("IP Address", ip or "Unknown"),
            ],
            "dashboard_url": _security_url(),
        },
        dedup_key=f"suspicious_login:{user.id}:{ip}",
        dedup_ttl=900,
    )


def send_password_changed_email(user, *, browser: str = "", device: str = "", ip: str = "") -> bool:
    if not user or not user.email:
        return False
    return send_templated_email(
        subject="Your IntelliCareer Password Was Changed",
        template_name="security_alert.html",
        recipient=user.email,
        context={
            "user_name": user.get_full_name() or user.username,
            "alert_title": "Password Changed Successfully",
            "alert_message": "Your IntelliCareer account password was just updated.",
            "details": [
                ("Browser", browser or "Unknown"),
                ("Device", device or "Unknown"),
                ("IP Address", ip or "Unknown"),
            ],
            "dashboard_url": _security_url(),
        },
        dedup_key=None,
    )


def send_logout_all_email(user, *, sessions_ended: int = 0, browser: str = "", device: str = "", ip: str = "") -> bool:
    if not user or not user.email:
        return False
    return send_templated_email(
        subject="Signed Out From All Devices — IntelliCareer",
        template_name="security_alert.html",
        recipient=user.email,
        context={
            "user_name": user.get_full_name() or user.username,
            "alert_title": "Logged Out From All Devices",
            "alert_message": f"All active sessions ({sessions_ended}) for your IntelliCareer account were signed out.",
            "details": [
                ("Initiated From", f"{browser or 'Unknown'} / {device or 'Unknown'}"),
                ("IP Address", ip or "Unknown"),
                ("Sessions Ended", str(sessions_ended)),
            ],
            "dashboard_url": _site_url(reverse("accountapp:login")),
        },
        dedup_key=None,
    )

