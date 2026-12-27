"""Diagnostic management command to verify Gmail SMTP configuration safely.

Never prints or logs EMAIL_HOST_PASSWORD.

Usage:
    python manage.py test_gmail_smtp --to changelakrish@gmail.com
    python manage.py test_gmail_smtp --to changelakrish@gmail.com --all
"""

import smtplib

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import EmailMultiAlternatives, get_connection
from django.core.management.base import BaseCommand, CommandError
from django.template.loader import render_to_string
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from accountapp.email_service import send_company_verification_email, send_otp_verification_email


class Command(BaseCommand):
    help = "Verify Gmail SMTP connection and optionally send test IntelliCareer emails."

    def add_arguments(self, parser):
        parser.add_argument("--to", dest="to_email", default="", help="Recipient email address for test delivery.")
        parser.add_argument(
            "--all",
            action="store_true",
            help="Also test OTP email, password reset email, and company approval email templates.",
        )

    def handle(self, *args, **options):
        user = getattr(settings, "EMAIL_HOST_USER", "")
        pw = getattr(settings, "EMAIL_HOST_PASSWORD", "")
        host = getattr(settings, "EMAIL_HOST", "smtp.gmail.com")
        port = getattr(settings, "EMAIL_PORT", 587)
        use_tls = getattr(settings, "EMAIL_USE_TLS", True)
        backend = getattr(settings, "EMAIL_BACKEND", "")
        recipient = (options["to_email"] or user).strip()

        self.stdout.write(
            f"SMTP Config: host={host}, port={port}, tls={use_tls}, user={user or '(unset)'}, "
            f"backend={backend}, password_set={bool(pw and pw != 'YOUR_NEW_GMAIL_APP_PASSWORD')}"
        )

        if not user or not pw or pw == "YOUR_NEW_GMAIL_APP_PASSWORD":
            raise CommandError(
                "EMAIL_HOST_PASSWORD is still missing or set to the placeholder 'YOUR_NEW_GMAIL_APP_PASSWORD'.\n"
                "To enable live Gmail SMTP:\n"
                "  1. Enable 2-Step Verification on your Google Account.\n"
                "  2. Visit Google Account -> Security -> App passwords.\n"
                "  3. Create a 16-character App Password for 'Mail' / 'Django IntelliCareer'.\n"
                "  4. Put it in E:\\Intellicareer\\intellicareer\\.env as EMAIL_HOST_PASSWORD=<16-char-password>."
            )

        if not recipient:
            raise CommandError("Provide --to <recipient-email> or set EMAIL_HOST_USER in .env.")

        # 1. Verify SMTP connection and send test email
        conn = get_connection(
            backend="django.core.mail.backends.smtp.EmailBackend",
            host=host,
            port=port,
            username=user,
            password=pw,
            use_tls=use_tls,
            timeout=getattr(settings, "EMAIL_TIMEOUT", 15),
        )
        try:
            conn.open()
            msg = EmailMultiAlternatives(
                subject="IntelliCareer Gmail SMTP Test",
                body="Your IntelliCareer Gmail SMTP configuration is working correctly.",
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[recipient],
                connection=conn,
            )
            msg.attach_alternative(
                "<p>Your <strong>IntelliCareer</strong> Gmail SMTP configuration is working correctly.</p>",
                "text/html",
            )
            msg.send(fail_silently=False)
            self.stdout.write(self.style.SUCCESS(f"PASS: Gmail SMTP connection & test email sent to {recipient}."))
        except smtplib.SMTPAuthenticationError as exc:
            raise CommandError(
                "Gmail SMTP authentication failed (SMTPAuthenticationError).\n"
                "Google requires a 16-character App Password (NOT your regular Gmail password).\n"
                "Verify:\n"
                "  - 2-Step Verification is enabled on EMAIL_HOST_USER\n"
                "  - EMAIL_HOST_PASSWORD in .env is a valid App Password with no extra spaces\n"
                "  - EMAIL_HOST=smtp.gmail.com, EMAIL_PORT=587, EMAIL_USE_TLS=True"
            ) from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise CommandError(f"SMTP connection/send failed: {exc.__class__.__name__}") from exc
        finally:
            try:
                conn.close()
            except Exception:
                pass

        if not options["all"]:
            return

        # 2. Test OTP, Password Reset, and Company Approval email templates using an existing user (non-destructive)
        target_user = User.objects.filter(email__iexact=recipient).first() or User.objects.first()
        if not target_user:
            self.stdout.write(self.style.WARNING("No user records found to test OTP/reset templates."))
            return

        ok_otp, otp_msg = send_otp_verification_email(target_user, enforce_cooldown=False)
        self.stdout.write(f"OTP email: {'PASS' if ok_otp else 'FAIL'} ({otp_msg})")

        uid = urlsafe_base64_encode(force_bytes(target_user.pk))
        token = default_token_generator.make_token(target_user)
        reset_ctx = {"user": target_user, "protocol": "http", "domain": "127.0.0.1:8000", "uid": uid, "token": token}
        reset_msg = EmailMultiAlternatives(
            subject="IntelliCareer Password Reset Test",
            body=render_to_string("accountapp/password_reset_email.txt", reset_ctx),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient],
        )
        reset_msg.attach_alternative(render_to_string("emails/password_reset_email.html", reset_ctx), "text/html")
        reset_msg.send(fail_silently=False)
        self.stdout.write(self.style.SUCCESS(f"PASS: Password reset email sent to {recipient}."))

        from companyapp.models import CompanyProfile
        cp = CompanyProfile.objects.select_related("user").first()
        if cp:
            orig_email = cp.company_email
            cp.company_email = recipient  # in-memory only; never saved
            ok_co = send_company_verification_email(cp, "Approved", "SMTP verification test.")
            cp.company_email = orig_email
            self.stdout.write(f"Company approval email: {'PASS' if ok_co else 'FAIL'}")
