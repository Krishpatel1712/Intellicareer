"""Tests for Gmail SMTP email notification service and view wiring."""

from datetime import date, time, timedelta
import smtplib
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from accountapp.email_service import (
    _otp_cache_keys,
    send_application_confirmation_email,
    send_application_status_email,
    send_company_verification_email,
    send_interview_reminder_email,
    send_interview_scheduled_email,
    send_job_posted_email,
    send_new_application_company_email,
    send_otp_verification_email,
    send_templated_email,
    send_welcome_email,
    verify_otp_code,
)
from accountapp.models import Application, JobCategory, Opportunity, UserProfile
from companyapp.models import CompanyProfile, Interview
from studentapp.models import StudentSettings


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", EMAIL_ASYNC=False)
class GmailEmailServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.student = User.objects.create_user(
            username="email_stu",
            email="student@gmail.com",
            password="Password!123",
            first_name="Aarav",
            last_name="Patel",
        )
        UserProfile.objects.create(user=self.student, role=UserProfile.ROLE_STUDENT, profile_completed=True)

        self.recruiter = User.objects.create_user(
            username="email_rec",
            email="hr@testcorp.com",
            password="Password!123",
            first_name="Riya",
        )
        UserProfile.objects.create(
            user=self.recruiter, role=UserProfile.ROLE_RECRUITER, company_name="TestCorp", profile_completed=True
        )
        self.company = CompanyProfile.objects.create(
            user=self.recruiter,
            company_name="TestCorp",
            company_email="careers@testcorp.com",
            profile_completed=True,
            is_active=True,
        )
        self.cat = JobCategory.objects.create(slug="dev", title="Development", description="Dev")
        self.opp = Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB,
            title="Python Developer",
            company="TestCorp",
            category=self.cat,
            posted_by=self.recruiter,
            location="Ahmedabad",
            skills="Python, Django",
            description="Backend role",
            is_active=True,
        )
        self.app = Application.objects.create(
            opportunity=self.opp,
            applicant=self.student,
            full_name="Aarav Patel",
            email="student@gmail.com",
            status="Applied",
        )
        self.interview = Interview.objects.create(
            company=self.recruiter,
            student=self.student,
            opportunity=self.opp,
            application=self.app,
            interview_date=date.today() + timedelta(days=1),
            interview_time=time(10, 30),
            mode=Interview.MODE_ONLINE,
            meeting_link="https://meet.google.com/abc-defg-hij",
        )
        # Clear the 4 automatic admin signal alert emails triggered by setUp fixture creation
        mail.outbox.clear()

    def test_all_8_email_templates_send_and_render(self):
        self.assertTrue(send_welcome_email(self.student, "student"))
        self.assertTrue(send_job_posted_email(self.opp))
        self.assertTrue(send_application_confirmation_email(self.app))
        self.assertTrue(send_new_application_company_email(self.app))

        self.app.status = "Shortlisted"
        self.app.save()
        self.assertTrue(send_application_status_email(self.app))

        self.app.status = "Rejected"
        self.app.save()
        self.assertTrue(send_application_status_email(self.app))

        self.assertTrue(send_interview_scheduled_email(self.interview))
        call_command("send_interview_reminders")

        self.assertEqual(len(mail.outbox), 8)
        for msg in mail.outbox:
            self.assertIn("IntelliCareer", msg.alternatives[0][0])

    def test_dedup_prevents_duplicate_emails(self):
        self.assertTrue(send_welcome_email(self.student, "student"))
        self.assertFalse(send_welcome_email(self.student, "student"))
        self.assertEqual(len(mail.outbox), 1)

    def test_invalid_email_and_smtp_error_handled_safely(self):
        self.assertFalse(
            send_templated_email(
                subject="Test",
                template_name="welcome.html",
                recipient="not-an-email",
                context={"user_name": "X", "role_label": "Student", "is_company": False, "dashboard_url": "/"},
            )
        )
        with patch("accountapp.email_service.EmailMultiAlternatives.send", side_effect=smtplib.SMTPException("fail")):
            self.assertFalse(send_welcome_email(self.recruiter, "recruiter"))

    def test_student_opt_out_and_forgot_password_route(self):
        StudentSettings.objects.create(user=self.student, email_notifications=False)
        self.student.refresh_from_db()
        self.assertFalse(send_application_confirmation_email(self.app))
        self.assertEqual(self.client.get(reverse("accountapp:forgot_password")).status_code, 200)
        # POST forgot password sends HTML + text email with secure reset link
        resp = self.client.post(reverse("accountapp:forgot_password"), {"email": self.student.email})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/reset/", mail.outbox[0].body)
        self.assertIn("Reset Your Password", mail.outbox[0].alternatives[0][0])

    def test_otp_hashed_storage_single_use_cooldown_and_company_approval_email(self):
        import re

        ok, _ = send_otp_verification_email(self.student, enforce_cooldown=True)
        self.assertTrue(ok)
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r"\b(\d{6})\b", mail.outbox[0].body)
        self.assertIsNotNone(match)
        otp = match.group(1)

        # Stored value must be a hash, NEVER the plaintext OTP
        otp_key, _, _ = _otp_cache_keys(self.student.id, "email_verification")
        self.assertNotEqual(cache.get(otp_key), otp)

        # Resend within 60s cooldown must be blocked
        ok_again, msg_again = send_otp_verification_email(self.student, enforce_cooldown=True)
        self.assertFalse(ok_again)
        self.assertIn("60 seconds", msg_again)

        # Wrong OTP rejected, valid OTP succeeds once, replay rejected
        bad_ok, _ = verify_otp_code(self.student, "000000" if otp != "000000" else "999999")
        self.assertFalse(bad_ok)
        good_ok, _ = verify_otp_code(self.student, otp)
        self.assertTrue(good_ok)
        replay_ok, _ = verify_otp_code(self.student, otp)
        self.assertFalse(replay_ok)

        # Company approval & rejection emails
        self.assertTrue(send_company_verification_email(self.company, "Approved", "Looks verified."))
        self.assertFalse(send_company_verification_email(self.company, "Approved", "Dup"))  # dedup
        self.assertTrue(send_company_verification_email(self.company, "Rejected", "Missing website."))

    @override_settings(EMAIL_HOST_USER="changelakrish@gmail.com", EMAIL_HOST_PASSWORD="YOUR_NEW_GMAIL_APP_PASSWORD")
    def test_gmail_smtp_command_reports_placeholder_password_clearly(self):
        with self.assertRaises(CommandError) as ctx:
            call_command("test_gmail_smtp", to="changelakrish@gmail.com")
        self.assertIn("YOUR_NEW_GMAIL_APP_PASSWORD", str(ctx.exception))
        self.assertIn("App Password", str(ctx.exception))

    @override_settings(EMAIL_HOST_USER="changelakrish@gmail.com", EMAIL_HOST_PASSWORD="fake-test-app-password")
    def test_gmail_smtp_command_handles_auth_failure_without_exposing_password(self):
        with patch("django.core.mail.backends.smtp.EmailBackend.open", side_effect=smtplib.SMTPAuthenticationError(535, b"Bad credentials")):
            with self.assertRaises(CommandError) as ctx:
                call_command("test_gmail_smtp", to="changelakrish@gmail.com")
        self.assertIn("SMTPAuthenticationError", str(ctx.exception))
        self.assertNotIn("fake-test-app-password", str(ctx.exception))

    def test_google_oauth_unconfigured_and_state_validation(self):
        with override_settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET=""):
            r = self.client.get(reverse("accountapp:google_oauth"))
            self.assertRedirects(r, reverse("accountapp:login"))

        with override_settings(GOOGLE_CLIENT_ID="cid", GOOGLE_CLIENT_SECRET="csec", GOOGLE_REDIRECT_URI="http://127.0.0.1:8000/auth/google/callback/"):
            start = self.client.get(reverse("accountapp:google_oauth"))
            self.assertEqual(start.status_code, 302)
            self.assertIn("accounts.google.com/o/oauth2/v2/auth", start["Location"])
            # Tampered state rejected
            bad_cb = self.client.get(reverse("accountapp:google_oauth_callback"), {"state": "tampered", "code": "abc"})
            self.assertRedirects(bad_cb, reverse("accountapp:login"))

    def test_admin_email_dashboard_rbac_and_inapp_notifications(self):
        from adminapp.models import AdminNotification

        # Signals created AdminNotifications for student, recruiter, company, application
        self.assertTrue(AdminNotification.objects.filter(title__icontains="New student registered").exists())
        self.assertTrue(AdminNotification.objects.filter(title__icontains="New company awaiting approval").exists())
        self.assertTrue(AdminNotification.objects.filter(title__icontains="New application:").exists())

        # Student & Recruiter cannot access /adminapp/email-settings/
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("adminapp:email_settings")).status_code, 302)

        # Admin can access /adminapp/email-settings/ and never sees App Password
        admin = User.objects.create_superuser("smtp_adm", "smtp_adm@intellicareer.in", "AdminPass!123")
        UserProfile.objects.create(user=admin, role=UserProfile.ROLE_ADMIN, profile_completed=True)
        self.client.force_login(admin)
        with override_settings(EMAIL_HOST_PASSWORD="SUPER_SECRET_APP_PW_CHECK"):
            page = self.client.get(reverse("adminapp:email_settings"))
            self.assertEqual(page.status_code, 200)
            self.assertNotContains(page, "SUPER_SECRET_APP_PW_CHECK")
            self.assertContains(page, "Send Test Email")


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", EMAIL_ASYNC=False)
class PublicAccessAndApplyRestrictionTests(TestCase):
    """Covers all 13 mandatory public access, Contact Us, role-based Apply Now, and navbar scenarios."""

    def setUp(self):
        cache.clear()
        from adminapp.models import CompanyVerificationRecord

        self.admin = User.objects.create_superuser("pub_admin", "pub_admin@intellicareer.in", "AdminPass!123")
        UserProfile.objects.create(user=self.admin, role=UserProfile.ROLE_ADMIN, profile_completed=True)

        self.student = User.objects.create_user("pub_student", "pub_student@gmail.com", "StudentPass!123", first_name="Priya")
        UserProfile.objects.create(user=self.student, role=UserProfile.ROLE_STUDENT, profile_completed=True)

        self.recruiter = User.objects.create_user("pub_company", "pub_co@example.com", "CompanyPass!123")
        UserProfile.objects.create(user=self.recruiter, role=UserProfile.ROLE_RECRUITER, company_name="Acme IT", profile_completed=True)
        self.company = CompanyProfile.objects.create(
            user=self.recruiter,
            company_name="Acme IT",
            company_email="pub_co@example.com",
            city="Ahmedabad",
            state="Gujarat",
            industry="Software Development",
            profile_completed=True,
            is_active=True,
        )
        CompanyVerificationRecord.objects.create(company_profile=self.company, status="Approved")

        self.cat = JobCategory.objects.create(slug="software", title="Software", description="SW")
        self.job = Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB,
            title="Django Backend Dev",
            company="Acme IT",
            category=self.cat,
            posted_by=self.recruiter,
            location="Ahmedabad",
            skills="Python, Django",
            description="Build APIs",
            is_active=True,
        )
        self.internship = Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_INTERNSHIP,
            title="React Intern",
            company="Acme IT",
            category=self.cat,
            posted_by=self.recruiter,
            location="Ahmedabad",
            skills="React, JS",
            description="Build UIs",
            duration="3 Months",
            stipend="₹8,000/mo",
            is_active=True,
        )
        mail.outbox.clear()

    def test_01_to_05_public_pages_and_contact_us_without_login(self):
        from accountapp.models import ContactMessage
        from adminapp.models import AdminNotification

        # 1-4: Public pages load with 200 without login
        for url in (
            reverse("accountapp:home"),
            reverse("accountapp:about"),
            reverse("accountapp:contact"),
            reverse("accountapp:jobs"),
            reverse("accountapp:internships"),
            reverse("accountapp:job_detail", args=[self.job.slug]),
            reverse("accountapp:internship_detail", args=[self.internship.slug]),
            reverse("accountapp:company_detail", args=[self.company.id]),
        ):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, f"Failed public URL: {url}")

        # Public navbar has NO Home icon or Home text link, but keeps logo & all other visitor links
        home_html = self.client.get(reverse("accountapp:home"))
        self.assertNotContains(home_html, "bi-house-door-fill")
        self.assertNotContains(home_html, "nav-home-icon-link")
        self.assertNotContains(home_html, "mobile-home-icon-link")
        self.assertContains(home_html, 'aria-label="IntelliCareer Home"')
        for label in ("About Us", "Companies", "Jobs", "Internships", "Services", "Contact Us", "Login", "Sign Up"):
            self.assertContains(home_html, label)

        # 5: Contact Us works without login + saves phone + emails visitor + notifies Admin
        r_c = self.client.post(
            reverse("accountapp:contact"),
            {
                "name": "Visitor One",
                "email": "visitor@example.com",
                "phone": "9876543210",
                "subject": "General Inquiry",
                "message": "Hello, I want to know more about IntelliCareer.",
            },
        )
        self.assertEqual(r_c.status_code, 200)
        cm = ContactMessage.objects.get(email="visitor@example.com")
        self.assertEqual(cm.phone, "9876543210")
        self.assertTrue(AdminNotification.objects.filter(title__icontains="New contact message").exists())
        self.assertTrue(any("visitor@example.com" in m.to for m in mail.outbox))

        # Honeypot spam blocked (no DB record created)
        self.client.post(
            reverse("accountapp:contact"),
            {
                "name": "Spam Bot",
                "email": "spam@example.com",
                "subject": "Spam",
                "message": "Buy cheap stuff right now!",
                "website_hp": "http://spam.example",
            },
        )
        self.assertFalse(ContactMessage.objects.filter(email="spam@example.com").exists())

        # Admin can view Contact Messages inbox
        self.client.force_login(self.admin)
        inbox = self.client.get(reverse("adminapp:contact_messages"))
        self.assertEqual(inbox.status_code, 200)
        self.assertContains(inbox, "Visitor One")

    def test_06_to_13_apply_restrictions_and_duplicate_blocking(self):
        job_url = reverse("accountapp:job_detail", args=[self.job.slug])
        int_url = reverse("accountapp:internship_detail", args=[self.internship.slug])

        # 6 & 7: Anonymous clicking Apply Now redirects to Student Login with exact message
        r_job_apply = self.client.get(reverse("accountapp:apply_redirect", args=["job", self.job.slug]), follow=True)
        self.assertRedirects(r_job_apply, f"{reverse('accountapp:login')}?next={job_url}")
        self.assertContains(r_job_apply, "Please login as a student to apply for this job.")

        r_int_apply = self.client.get(reverse("accountapp:apply_redirect", args=["internship", self.internship.slug]), follow=True)
        self.assertRedirects(r_int_apply, f"{reverse('accountapp:login')}?next={int_url}")
        self.assertContains(r_int_apply, "Please login as a student to apply for this internship.")

        # 12: Direct POST without login creates zero applications
        self.client.post(job_url, {"full_name": "Anon", "email": "anon@x.com"})
        self.client.post(reverse("studentapp:apply_opportunity", args=[self.job.slug]))
        self.assertEqual(Application.objects.count(), 0)

        # 8 & 9: Login as Student redirects back to selected job & applies successfully
        login_r = self.client.post(
            f"{reverse('accountapp:login')}?next={job_url}",
            {"email": self.student.email, "password": "StudentPass!123"},
        )
        self.assertRedirects(login_r, job_url)
        self.client.post(job_url, {"full_name": "Priya", "email": self.student.email, "note": "Hire me"})
        self.assertEqual(Application.objects.filter(applicant=self.student, opportunity=self.job).count(), 1)

        # 13: Duplicate application blocked
        dup_r = self.client.post(job_url, {"full_name": "Priya", "email": self.student.email}, follow=True)
        self.assertEqual(Application.objects.filter(applicant=self.student, opportunity=self.job).count(), 1)
        self.assertContains(dup_r, "already applied")

        # 10: Company cannot apply
        self.client.force_login(self.recruiter)
        co_r = self.client.post(int_url, {"full_name": "Acme", "email": self.recruiter.email}, follow=True)
        self.assertEqual(Application.objects.filter(opportunity=self.internship).count(), 0)
        self.assertContains(co_r, "Only Student accounts can apply")

        # 11: Admin cannot apply
        self.client.force_login(self.admin)
        ad_r = self.client.post(int_url, {"full_name": "Admin", "email": self.admin.email}, follow=True)
        self.assertEqual(Application.objects.filter(opportunity=self.internship).count(), 0)
        self.assertContains(ad_r, "Only Student accounts can apply")

        # Role-based navbar checks
        self.assertContains(self.client.get(reverse("accountapp:home")), "Contact Messages")
        self.client.force_login(self.recruiter)
        self.assertContains(self.client.get(reverse("accountapp:home")), "Company Dashboard")
        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse("accountapp:home")), "My Applications")


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", EMAIL_ASYNC=False)
class IndependentBrowserContextsAndNavbarTests(TestCase):
    """Covers Test Cases 1-12 using 3 independent isolated Django Client contexts."""

    def setUp(self):
        from django.test import Client

        cache.clear()
        self.admin = User.objects.create_superuser("ctx_admin", "ctx_admin@intellicareer.in", "AdminPass!123")
        UserProfile.objects.create(user=self.admin, role=UserProfile.ROLE_ADMIN, profile_completed=True)

        self.student = User.objects.create_user("ctx_student", "ctx_student@gmail.com", "StudentPass!123", first_name="Asha")
        UserProfile.objects.create(user=self.student, role=UserProfile.ROLE_STUDENT, profile_completed=True)

        self.recruiter = User.objects.create_user("ctx_company", "ctx_company@example.com", "CompanyPass!123")
        UserProfile.objects.create(user=self.recruiter, role=UserProfile.ROLE_RECRUITER, company_name="CtxCorp", profile_completed=True)
        CompanyProfile.objects.create(
            user=self.recruiter,
            company_name="CtxCorp",
            company_email="ctx_company@example.com",
            profile_completed=True,
            is_active=True,
        )
        self.student_ctx = Client()
        self.company_ctx = Client()
        self.admin_ctx = Client()
        mail.outbox.clear()

    def test_12_cases_navbar_public_site_and_independent_contexts(self):
        # TC1 & TC2: Public homepage loads, logo links to /, and navbar has NO Home icon/text link
        import re

        anon_home = self.client.get(reverse("accountapp:home"))
        self.assertEqual(anon_home.status_code, 200)
        self.assertContains(anon_home, 'aria-label="IntelliCareer Home"')
        body = anon_home.content.decode("utf-8")
        self.assertNotIn("bi-house-door-fill", body)
        self.assertNotIn("nav-home-icon-link", body)
        self.assertNotIn("mobile-home-icon-link", body)
        header_match = re.search(r"<header[^>]*>(.*?)</header>", body, re.S)
        self.assertIsNotNone(header_match)
        self.assertNotIn(">Home<", header_match.group(1))

        # TC3 & TC4: Student logs in, sees View Public Website, stays authenticated on /
        r_s = self.student_ctx.post(reverse("accountapp:login"), {"email": self.student.email, "password": "StudentPass!123"})
        self.assertRedirects(r_s, reverse("studentapp:dashboard"))
        s_dash = self.student_ctx.get(reverse("studentapp:dashboard"))
        self.assertContains(s_dash, "View Public Website")
        s_pub = self.student_ctx.get(reverse("accountapp:home"))
        self.assertEqual(s_pub.status_code, 200)
        self.assertEqual(int(self.student_ctx.session["_auth_user_id"]), self.student.id)

        # TC5 & TC6: Company logs in, sees View Public Website, stays authenticated on /
        r_c = self.company_ctx.post(reverse("accountapp:login"), {"email": self.recruiter.email, "password": "CompanyPass!123"})
        self.assertRedirects(r_c, reverse("companyapp:dashboard"))
        c_dash = self.company_ctx.get(reverse("companyapp:dashboard"))
        self.assertContains(c_dash, "View Public Website")
        c_pub = self.company_ctx.get(reverse("accountapp:home"))
        self.assertEqual(c_pub.status_code, 200)
        self.assertEqual(int(self.company_ctx.session["_auth_user_id"]), self.recruiter.id)

        # TC7 & TC8: Admin logs in independently — Student & Company remain logged in!
        r_a = self.admin_ctx.post(reverse("adminapp:login"), {"email": self.admin.email, "password": "AdminPass!123"})
        self.assertRedirects(r_a, reverse("adminapp:dashboard"))
        self.assertEqual(self.student_ctx.get(reverse("studentapp:dashboard")).status_code, 200)
        self.assertEqual(self.company_ctx.get(reverse("companyapp:dashboard")).status_code, 200)
        self.assertEqual(self.admin_ctx.get(reverse("adminapp:dashboard")).status_code, 200)

        # TC9 & TC10: Cross-role access blocked cleanly
        s_to_admin = self.student_ctx.get(reverse("adminapp:dashboard"))
        self.assertEqual(s_to_admin.status_code, 302)
        self.assertEqual(s_to_admin["Location"], reverse("studentapp:dashboard"))

        c_to_student = self.company_ctx.get(reverse("studentapp:dashboard"))
        self.assertEqual(c_to_student.status_code, 302)
        self.assertEqual(c_to_student["Location"], reverse("companyapp:dashboard"))

        # TC11: Logout Student context — Admin & Company remain active!
        s_out = self.student_ctx.post(reverse("studentapp:logout"))
        self.assertRedirects(s_out, reverse("accountapp:home"))
        self.assertNotIn("_auth_user_id", self.student_ctx.session)
        self.assertEqual(self.company_ctx.get(reverse("companyapp:dashboard")).status_code, 200)
        self.assertEqual(self.admin_ctx.get(reverse("adminapp:dashboard")).status_code, 200)

        # TC12: All public links return 200
        for route in ("accountapp:home", "accountapp:about", "accountapp:contact", "accountapp:jobs", "accountapp:internships", "accountapp:career_guidance"):
            self.assertEqual(self.client.get(reverse(route)).status_code, 200)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_ASYNC=False,
    GOOGLE_CLIENT_ID="test-client-id.apps.googleusercontent.com",
    GOOGLE_CLIENT_SECRET="test-super-secret",
    GOOGLE_REDIRECT_URI="http://127.0.0.1:8000/auth/google/callback/",
)
class GoogleOAuthFlowTests(TestCase):
    """Comprehensive tests for two-step Google OAuth 2.0 Role Selection & Registration (all 13 scenarios)."""

    def _mock_resp(self, payload):
        from unittest.mock import MagicMock

        m = MagicMock()
        m.json.return_value = payload
        return m

    def _start_oauth(self, client=None, query=""):
        c = client or self.client
        start = c.get(f"{reverse('accountapp:google_oauth')}{query}")
        self.assertEqual(start.status_code, 302)
        self.assertIn("accounts.google.com/o/oauth2/v2/auth", start["Location"])
        self.assertIn("nonce=", start["Location"])
        return c.session["google_oauth_state"], c.session["google_oauth_nonce"]

    def _make_fake_id_token(self, claims: dict) -> str:
        import base64
        import json

        header = base64.urlsafe_b64encode(b'{"alg":"none"}').decode("ascii").rstrip("=")
        payload = base64.urlsafe_b64encode(json.dumps(claims).encode("utf-8")).decode("ascii").rstrip("=")
        return f"{header}.{payload}.sig"

    def test_missing_env_vars_shows_clear_error(self):
        with override_settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET=""):
            resp = self.client.get(reverse("accountapp:google_oauth"), follow=True)
            self.assertContains(resp, "Google Login is not configured yet.")

    def test_signup_page_has_continue_with_google_without_role_param(self):
        resp = self.client.get(reverse("accountapp:signup"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Continue with Google")
        self.assertNotContains(resp, "/auth/google/?role=")

    def test_new_student_google_two_step_signup_and_role_escalation_blocked(self):
        from accountapp.models import SocialAccount
        from studentapp.models import StudentDetails

        state, nonce = self._start_oauth(query="?role=admin")  # ignored server-side!
        id_tok = self._make_fake_id_token({
            "iss": "https://accounts.google.com",
            "aud": "test-client-id.apps.googleusercontent.com",
            "nonce": nonce,
        })
        with patch(
            "requests.post",
            return_value=self._mock_resp({"access_token": "tok_stu", "id_token": id_tok}),
        ), patch(
            "requests.get",
            return_value=self._mock_resp({
                "sub": "google-stu-sub-001",
                "email": "newstudent@gmail.com",
                "email_verified": True,
                "given_name": "Meera",
                "family_name": "Joshi",
                "name": "Meera Joshi",
                "picture": "https://lh3.googleusercontent.com/photo.jpg",
            }),
        ):
            cb = self.client.get(reverse("accountapp:google_oauth_callback"), {"state": state, "code": "valid_code"})

        # User must NOT be created before role selection + form submission
        self.assertRedirects(cb, reverse("accountapp:google_select_role"))
        self.assertFalse(User.objects.filter(email="newstudent@gmail.com").exists())

        # Role selection page renders exact copy
        role_page = self.client.get(reverse("accountapp:google_select_role"))
        self.assertContains(role_page, "Welcome to IntelliCareer!")
        self.assertContains(role_page, "How would you like to join us?")
        self.assertContains(role_page, "STUDENT")
        self.assertContains(role_page, "COMPANY")

        # Attempting to submit admin role MUST be rejected
        bad_role = self.client.post(reverse("accountapp:google_select_role"), {"selected_role": "admin"})
        self.assertEqual(bad_role.status_code, 200)
        self.assertContains(bad_role, "Admin registration is not available publicly.")

        # Selecting student opens registration form pre-populated with Google data
        pick = self.client.post(reverse("accountapp:google_select_role"), {"selected_role": "student"})
        self.assertRedirects(pick, reverse("accountapp:google_register_student"))
        form_page = self.client.get(reverse("accountapp:google_register_student"))
        self.assertContains(form_page, "Meera Joshi")
        self.assertContains(form_page, "newstudent@gmail.com")

        # Complete Student Google registration (role tampered in POST ignored)
        reg = self.client.post(
            reverse("accountapp:google_register_student"),
            {
                "role": "admin",
                "full_name": "Meera Joshi",
                "phone": "+91 9876543210",
                "college": "GTU Ahmedabad",
                "degree": "B.Tech",
                "department": "Computer Engineering",
                "graduation_year": "2026",
                "skills": "Python, Django, SQL",
                "location": "Ahmedabad, Gujarat",
            },
        )
        self.assertRedirects(reg, reverse("studentapp:dashboard"))
        user = User.objects.get(email="newstudent@gmail.com")
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(user.profile.role, UserProfile.ROLE_STUDENT)
        self.assertEqual(user.profile.profile_picture_url, "https://lh3.googleusercontent.com/photo.jpg")
        self.assertTrue(user.profile.email_verified)
        self.assertTrue(user.profile.is_google_account)
        self.assertEqual(SocialAccount.objects.get(google_sub="google-stu-sub-001").user, user)
        sd = StudentDetails.objects.get(user=user)
        self.assertEqual(sd.branch, "Computer Engineering")
        self.assertEqual(sd.passing_year, 2026)

        # Student cannot access Company Dashboard
        cross = self.client.get(reverse("companyapp:dashboard"))
        self.assertRedirects(cross, reverse("studentapp:dashboard"))

        # Pending session was cleared
        self.assertNotIn("pending_google_oauth", self.client.session)

        # Existing Student logs in again -> goes straight to Student Dashboard, NO role selection
        self.client.logout()
        st2, _ = self._start_oauth()
        with patch("requests.post", return_value=self._mock_resp({"access_token": "tok_stu2"})), patch(
            "requests.get",
            return_value=self._mock_resp({
                "sub": "google-stu-sub-001",
                "email": "newstudent@gmail.com",
                "email_verified": True,
                "name": "Meera Joshi",
            }),
        ):
            cb2 = self.client.get(reverse("accountapp:google_oauth_callback"), {"state": st2, "code": "c2"})
        self.assertRedirects(cb2, reverse("studentapp:dashboard"))
        self.assertEqual(User.objects.filter(email="newstudent@gmail.com").count(), 1)
        self.assertEqual(User.objects.get(email="newstudent@gmail.com").profile.role, UserProfile.ROLE_STUDENT)

    def test_new_company_google_signup_pending_approval_blocks_job_posting_and_multi_tab(self):
        from django.test import Client
        from adminapp.models import CompanyVerificationRecord
        from companyapp.models import CompanyProfile

        state, _ = self._start_oauth()
        with patch("requests.post", return_value=self._mock_resp({"access_token": "tok_co"})), patch(
            "requests.get",
            return_value=self._mock_resp({
                "sub": "google-co-sub-999",
                "email": "founder@newco.com",
                "email_verified": True,
                "given_name": "Dev",
                "family_name": "Patel",
                "name": "Dev Patel",
                "picture": "https://lh3.googleusercontent.com/dev.jpg",
            }),
        ):
            cb = self.client.get(reverse("accountapp:google_oauth_callback"), {"state": state, "code": "valid_code"})

        self.assertRedirects(cb, reverse("accountapp:google_select_role"))
        self.assertFalse(User.objects.filter(email="founder@newco.com").exists())

        pick = self.client.post(reverse("accountapp:google_select_role"), {"selected_role": "company"})
        self.assertRedirects(pick, reverse("accountapp:google_register_company"))

        reg = self.client.post(
            reverse("accountapp:google_register_company"),
            {
                "company_name": "NovaTech AI Labs",
                "official_email": "hr@novatechai.example",
                "recruiter_name": "Dev Patel",
                "phone": "+91 9898989898",
                "website_url": "https://novatechai.example",
                "industry": "AI and Technology",
                "company_size": "11-50",
                "address": "Prahlad Nagar, Ahmedabad",
                "description": "AI products and cloud engineering.",
            },
            follow=True,
        )
        self.assertContains(
            reg,
            "Your company registration has been submitted successfully. Please wait for admin verification.",
        )
        user = User.objects.get(email="founder@newco.com")
        self.assertEqual(user.profile.role, UserProfile.ROLE_RECRUITER)
        self.assertFalse(user.is_superuser)
        cp = CompanyProfile.objects.get(user=user)
        ver = CompanyVerificationRecord.objects.get(company_profile=cp)
        self.assertEqual(ver.status, CompanyVerificationRecord.STATUS_PENDING)

        # Unverified Company MUST be blocked from posting jobs/internships (both companyapp & accountapp)
        pj = self.client.get(reverse("companyapp:post_job"), follow=True)
        self.assertContains(pj, "Pending")
        self.assertRedirects(self.client.get(reverse("companyapp:post_internship")), reverse("companyapp:dashboard"))
        self.assertRedirects(self.client.get(reverse("accountapp:opportunity_create")), reverse("companyapp:dashboard"))

        # Company cannot access Student Dashboard
        self.assertRedirects(self.client.get(reverse("studentapp:dashboard")), reverse("companyapp:dashboard"))

        # Independent Admin session approves the company (multi-tab isolation check!)
        admin_client = Client()
        adm = User.objects.create_superuser("adm_co_chk", "adm_co_chk@intellicareer.in", "AdminPass!123")
        UserProfile.objects.create(user=adm, role=UserProfile.ROLE_ADMIN, profile_completed=True)
        admin_client.force_login(adm)
        # Admin stats page shows Google company and pending count
        users_resp = admin_client.get(reverse("adminapp:users"))
        self.assertEqual(users_resp.context["stats"]["google_companies"], 1)
        self.assertEqual(users_resp.context["stats"]["pending_companies"], 1)

        # Approve company via AdminApp
        admin_client.post(
            reverse("adminapp:companies"),
            {"company_id": cp.id, "status": CompanyVerificationRecord.STATUS_APPROVED},
        )
        ver.refresh_from_db()
        self.assertEqual(ver.status, CompanyVerificationRecord.STATUS_APPROVED)

        # Now approved Company CAN open post_job page, and session stayed valid!
        self.assertEqual(self.client.get(reverse("companyapp:post_job")).status_code, 200)

        # Existing Company logs in again via Google -> straight to Company Dashboard, no role selection
        self.client.logout()
        st2, _ = self._start_oauth()
        with patch("requests.post", return_value=self._mock_resp({"access_token": "tok_co2"})), patch(
            "requests.get",
            return_value=self._mock_resp({
                "sub": "google-co-sub-999",
                "email": "founder@newco.com",
                "email_verified": True,
                "name": "Dev Patel",
            }),
        ):
            cb2 = self.client.get(reverse("accountapp:google_oauth_callback"), {"state": st2, "code": "c2"})
        self.assertRedirects(cb2, reverse("companyapp:dashboard"))
        # Admin session in other client is still unaffected
        self.assertEqual(admin_client.get(reverse("adminapp:dashboard")).status_code, 200)

    def test_existing_admin_no_duplicate_and_preserves_role(self):
        adm = User.objects.create_superuser("g_adm", "g_adm@gmail.com", "Pass!123")
        UserProfile.objects.create(user=adm, role=UserProfile.ROLE_ADMIN, profile_completed=True)

        state, _ = self._start_oauth(query="?role=student")
        with patch("requests.post", return_value=self._mock_resp({"access_token": "tok_adm"})), patch(
            "requests.get",
            return_value=self._mock_resp({
                "sub": "google-adm-sub-1",
                "email": "g_adm@gmail.com",
                "email_verified": True,
                "given_name": "Admin",
            }),
        ):
            cb = self.client.get(reverse("accountapp:google_oauth_callback"), {"state": state, "code": "code1"})
        self.assertRedirects(cb, reverse("adminapp:dashboard"))
        self.assertEqual(User.objects.filter(email="g_adm@gmail.com").count(), 1)
        self.assertEqual(User.objects.get(email="g_adm@gmail.com").profile.role, UserProfile.ROLE_ADMIN)

    def test_cancellation_invalid_state_nonce_client_redirect_and_unverified_email(self):
        # Cancelled login
        r_cancel = self.client.get(reverse("accountapp:google_oauth_callback"), {"error": "access_denied"}, follow=True)
        self.assertContains(r_cancel, "cancelled")

        # Tampered OAuth state
        self._start_oauth()
        r_state = self.client.get(reverse("accountapp:google_oauth_callback"), {"state": "bad", "code": "c"}, follow=True)
        self.assertContains(r_state, "Invalid OAuth state")

        # Bad nonce in id_token rejected
        state_n, _ = self._start_oauth()
        bad_tok = self._make_fake_id_token({
            "iss": "https://accounts.google.com",
            "aud": "test-client-id.apps.googleusercontent.com",
            "nonce": "wrong-nonce",
        })
        with patch("requests.post", return_value=self._mock_resp({"access_token": "tok", "id_token": bad_tok})):
            r_nonce = self.client.get(reverse("accountapp:google_oauth_callback"), {"state": state_n, "code": "c"}, follow=True)
        self.assertContains(r_nonce, "Invalid OAuth nonce")

        # Invalid client credentials
        state, _ = self._start_oauth()
        with patch("requests.post", return_value=self._mock_resp({"error": "invalid_client"})):
            r_ic = self.client.get(reverse("accountapp:google_oauth_callback"), {"state": state, "code": "c"}, follow=True)
        self.assertContains(r_ic, "Invalid Google OAuth credentials")
        self.assertNotContains(r_ic, "test-super-secret")

        # Redirect URI mismatch
        state2, _ = self._start_oauth()
        with patch("requests.post", return_value=self._mock_resp({"error": "redirect_uri_mismatch"})):
            r_rm = self.client.get(reverse("accountapp:google_oauth_callback"), {"state": state2, "code": "c"}, follow=True)
        self.assertContains(r_rm, "redirect URI mismatch")

        # Unverified Google email rejected
        state3, _ = self._start_oauth()
        with patch("requests.post", return_value=self._mock_resp({"access_token": "tok"})), patch(
            "requests.get",
            return_value=self._mock_resp({"sub": "unv-sub", "email": "unv@gmail.com", "email_verified": False}),
        ):
            r_unv = self.client.get(reverse("accountapp:google_oauth_callback"), {"state": state3, "code": "c"}, follow=True)
        self.assertContains(r_unv, "not verified")
        self.assertFalse(User.objects.filter(email="unv@gmail.com").exists())


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_ASYNC=False,
    GOOGLE_CLIENT_ID="test-cid",
    GOOGLE_CLIENT_SECRET="test-csec",
    GOOGLE_REDIRECT_URI="http://127.0.0.1:8000/auth/google/callback/",
)
class UserDatabaseAndTrackingTests(TestCase):
    """Covers Email/Google registration DB, SocialAccount (sub), LoginHistory, RegistrationHistory, and Admin /users/."""

    def _mock_resp(self, payload):
        from unittest.mock import MagicMock

        m = MagicMock()
        m.json.return_value = payload
        return m

    def test_full_user_db_tracking_and_admin_management(self):
        from accountapp.models import LoginHistory, RegistrationHistory, SocialAccount

        # 1. Email/Password Signup
        self.client.post(
            reverse("accountapp:signup"),
            {
                "full_name": "Karan Mehta",
                "email": "karan@example.com",
                "role": "student",
                "password": "StrongPassword!123",
                "confirm_password": "StrongPassword!123",
                "terms": "on",
            },
        )
        u_email = User.objects.get(email="karan@example.com")
        self.assertEqual(u_email.profile.full_name, "Karan Mehta")
        self.assertEqual(u_email.profile.registration_method, "email")
        self.assertFalse(u_email.profile.is_google_account)
        self.assertTrue(RegistrationHistory.objects.filter(user=u_email, registration_method="email").exists())
        self.assertEqual(LoginHistory.objects.filter(user=u_email, login_method="email", status="Success").count(), 1)

        # 2. Failed & Successful Email Login
        self.client.logout()
        self.client.post(reverse("accountapp:login"), {"email": "karan@example.com", "password": "WrongPassword!"})
        self.assertEqual(LoginHistory.objects.filter(attempted_email="karan@example.com", status="Failed").count(), 1)
        self.client.post(reverse("accountapp:login"), {"email": "karan@example.com", "password": "StrongPassword!123"})
        self.assertEqual(LoginHistory.objects.filter(user=u_email, status="Success").count(), 2)

        # 3. New Google Signup with unique `sub` via Role Selection + Student Registration Form
        self.client.logout()
        self.client.get(reverse("accountapp:google_oauth"))
        state = self.client.session["google_oauth_state"]
        with patch("requests.post", return_value=self._mock_resp({"access_token": "tok"})), patch(
            "requests.get",
            return_value=self._mock_resp({
                "sub": "google-sub-123456",
                "email": "sara.g@gmail.com",
                "email_verified": True,
                "given_name": "Sara",
                "family_name": "Rao",
                "name": "Sara Rao",
                "picture": "https://lh3.googleusercontent.com/sara.jpg",
            }),
        ):
            cb = self.client.get(reverse("accountapp:google_oauth_callback"), {"state": state, "code": "c1"})
        self.assertRedirects(cb, reverse("accountapp:google_select_role"))
        self.assertFalse(User.objects.filter(email="sara.g@gmail.com").exists())
        self.client.post(
            reverse("accountapp:google_register_student"),
            {
                "full_name": "Sara Rao",
                "phone": "+91 9123456789",
                "college": "Nirma University",
                "degree": "B.Tech",
                "department": "IT",
                "graduation_year": "2026",
                "skills": "Python, React",
                "location": "Ahmedabad",
            },
        )
        u_google = User.objects.get(email="sara.g@gmail.com")
        self.assertTrue(u_google.profile.is_google_account)
        self.assertTrue(u_google.profile.email_verified)
        self.assertEqual(u_google.profile.registration_method, "google")
        self.assertEqual(SocialAccount.objects.get(google_sub="google-sub-123456").user, u_google)
        self.assertEqual(RegistrationHistory.objects.filter(user=u_google).count(), 1)

        # 4. Existing Google Login again by `sub` (no duplicate user/registration!)
        self.client.logout()
        self.client.get(reverse("accountapp:google_oauth"))
        state2 = self.client.session["google_oauth_state"]
        with patch("requests.post", return_value=self._mock_resp({"access_token": "tok2"})), patch(
            "requests.get",
            return_value=self._mock_resp({
                "sub": "google-sub-123456",
                "email": "sara.g@gmail.com",
                "email_verified": True,
                "name": "Sara Rao",
            }),
        ):
            self.client.get(reverse("accountapp:google_oauth_callback"), {"state": state2, "code": "c2"})
        self.assertEqual(User.objects.filter(email="sara.g@gmail.com").count(), 1)
        self.assertEqual(SocialAccount.objects.filter(google_sub="google-sub-123456").count(), 1)
        self.assertEqual(LoginHistory.objects.filter(user=u_google, login_method="google", status="Success").count(), 2)

        # 5. Admin User Management & Detail page (non-admin blocked)
        self.assertEqual(self.client.get(reverse("adminapp:users")).status_code, 302)
        adm = User.objects.create_superuser("um_adm", "um_adm@intellicareer.in", "AdminPass!123")
        UserProfile.objects.create(user=adm, role=UserProfile.ROLE_ADMIN, profile_completed=True)
        self.client.force_login(adm)

        users_page = self.client.get(reverse("adminapp:users"))
        self.assertEqual(users_page.status_code, 200)
        self.assertContains(users_page, "Karan Mehta")
        self.assertContains(users_page, "Sara Rao")
        self.assertEqual(users_page.context["stats"]["google_students"], 1)
        self.assertContains(users_page, "Google Users")

        filtered_g = self.client.get(reverse("adminapp:users"), {"method": "google"})
        filtered_users = list(filtered_g.context["page_obj"].object_list)
        self.assertIn(u_google, filtered_users)
        self.assertNotIn(u_email, filtered_users)

        detail_g = self.client.get(reverse("adminapp:user_detail", args=[u_google.id]))
        self.assertEqual(detail_g.status_code, 200)
        self.assertContains(detail_g, "google-sub-123456")
        self.assertContains(detail_g, "Login History")
        self.assertNotContains(detail_g, "test-csec")
        self.assertNotContains(detail_g, u_google.password)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_ASYNC=False,
)
class AdvancedAuthAndSessionTests(TestCase):
    """Covers 30-day Remember Me, UserSession remote revoke, Logout All, CAPTCHA, Lockout, Suspicious OTP, Forgot PW OTP, Session Expiry, and Security Emails."""

    def setUp(self):
        from django.core.cache import cache
        from django.core import mail

        cache.clear()
        self.student = User.objects.create_user(
            "adv_stu", "adv_stu@example.com", "StrongPass!123", first_name="Aarav", last_name="Shah"
        )
        UserProfile.objects.create(
            user=self.student,
            role=UserProfile.ROLE_STUDENT,
            email_verified=True,
            profile_completed=True,
        )
        mail.outbox.clear()

    def test_remember_me_30_days_and_browser_session(self):
        from accountapp.models import UserSession
        from accountapp.security import REMEMBER_ME_SECONDS

        # Checked -> 30 days
        r1 = self.client.post(
            reverse("accountapp:login"),
            {"email": "adv_stu@example.com", "password": "StrongPass!123", "remember_me": "on"},
            HTTP_USER_AGENT="Mozilla/5.0 (Windows NT 10.0) Chrome/125.0 Safari/537.36",
        )
        self.assertRedirects(r1, reverse("studentapp:dashboard"))
        self.assertEqual(self.client.session.get_expiry_age(), REMEMBER_ME_SECONDS)
        self.assertFalse(self.client.session.get_expire_at_browser_close())
        sess = UserSession.objects.get(user=self.student, is_active=True)
        self.assertTrue(sess.is_remembered)
        self.assertNotEqual(sess.session_key_hash, self.client.session.session_key)  # hashed, never raw!
        self.assertEqual(sess.browser_info, "Google Chrome")
        self.assertEqual(sess.device_info, "Windows PC")

        # Unchecked -> browser session only
        self.client.logout()
        r2 = self.client.post(
            reverse("accountapp:login"),
            {"email": "adv_stu@example.com", "password": "StrongPass!123"},
            HTTP_USER_AGENT="Mozilla/5.0 (Windows NT 10.0) Chrome/125.0 Safari/537.36",
        )
        self.assertRedirects(r2, reverse("studentapp:dashboard"))
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_multi_device_new_device_email_terminate_and_logout_all(self):
        from django.core import mail
        from django.test import Client
        from accountapp.models import LoginHistory, UserSession

        c_laptop = Client()
        c_phone = Client()

        # Device 1 login (Chrome / Windows) — very first login, no new-device alert
        c_laptop.post(
            reverse("accountapp:login"),
            {"email": "adv_stu@example.com", "password": "StrongPass!123", "remember_me": "on"},
            HTTP_USER_AGENT="Mozilla/5.0 (Windows NT 10.0) Chrome/125.0 Safari/537.36",
        )
        self.assertEqual(len(mail.outbox), 0)

        # Device 2 login (Safari / iOS) — NEW device triggers security email!
        c_phone.post(
            reverse("accountapp:login"),
            {"email": "adv_stu@example.com", "password": "StrongPass!123"},
            HTTP_USER_AGENT="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Safari/604.1",
        )
        self.assertTrue(any("New Device Login" in m.subject for m in mail.outbox))
        self.assertEqual(UserSession.objects.filter(user=self.student, is_active=True).count(), 2)

        # Security center shows both devices & blocks anonymous visitors
        self.assertEqual(Client().get(reverse("accountapp:security_center")).status_code, 302)
        sec_resp = c_laptop.get(reverse("accountapp:security_center"))
        self.assertEqual(sec_resp.status_code, 200)
        self.assertContains(sec_resp, "Google Chrome")
        self.assertContains(sec_resp, "Safari")

        # Terminate ONLY the phone session from the laptop
        phone_sess = UserSession.objects.get(user=self.student, device_info="iOS", is_active=True)
        term = c_laptop.post(reverse("accountapp:terminate_session", args=[phone_sess.id]))
        self.assertRedirects(term, reverse("accountapp:security_center"))
        # Phone is now logged out on next request, laptop stays active!
        phone_check = c_phone.get(reverse("studentapp:dashboard"))
        self.assertEqual(phone_check.status_code, 302)
        self.assertEqual(c_laptop.get(reverse("studentapp:dashboard")).status_code, 200)

        # Re-login phone, then Logout From All Devices
        c_phone.post(
            reverse("accountapp:login"),
            {"email": "adv_stu@example.com", "password": "StrongPass!123"},
            HTTP_USER_AGENT="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Safari/604.1",
        )
        mail.outbox.clear()
        la = c_laptop.post(reverse("accountapp:logout_all_devices"))
        self.assertRedirects(la, reverse("accountapp:login"))
        self.assertEqual(UserSession.objects.filter(user=self.student, is_active=True).count(), 0)
        self.assertTrue(LoginHistory.objects.filter(user=self.student, status=LoginHistory.STATUS_LOGOUT).exists())
        self.assertTrue(any("Logged Out From All Devices" in m.subject or "Signed Out From All Devices" in m.subject for m in mail.outbox))
        self.assertEqual(c_phone.get(reverse("studentapp:dashboard")).status_code, 302)

    def test_captcha_lockout_and_suspicious_login_otp(self):
        import re
        from django.core import mail
        from django.core.cache import cache
        from accountapp.models import LoginHistory

        # 3 failed attempts -> CAPTCHA appears
        for _ in range(3):
            resp = self.client.post(
                reverse("accountapp:login"),
                {"email": "adv_stu@example.com", "password": "Wrong!Password"},
            )
        self.assertContains(resp, "Security Verification:")
        # Extract the math question from rendered HTML and solve it
        m = re.search(r"What is (\d+) \+ (\d+)\?", resp.content.decode("utf-8"))
        self.assertIsNotNone(m)
        answer = int(m.group(1)) + int(m.group(2))

        # Valid password + valid CAPTCHA after 3 failures triggers Suspicious Login OTP!
        r_susp = self.client.post(
            reverse("accountapp:login"),
            {"email": "adv_stu@example.com", "password": "StrongPass!123", "captcha_answer": str(answer)},
        )
        self.assertRedirects(r_susp, reverse("accountapp:login_otp_verify"))
        # User is NOT authenticated yet until OTP is verified
        self.assertFalse(r_susp.wsgi_request.user.is_authenticated)
        otp_mail = next(msg for msg in reversed(mail.outbox) if "Verification Code" in msg.subject)
        code_match = re.search(r"\b(\d{6})\b", otp_mail.body)
        self.assertIsNotNone(code_match)
        r_ok = self.client.post(reverse("accountapp:login_otp_verify"), {"otp_code": code_match.group(1)})
        self.assertRedirects(r_ok, reverse("studentapp:dashboard"))

        # Now test temporary lockout after 5 failures
        self.client.logout()
        cache.clear()
        mail.outbox.clear()
        for i in range(5):
            r = self.client.post(
                reverse("accountapp:login"),
                {"email": "adv_stu@example.com", "password": "Wrong!Password"},
            )
            if i >= 2 and i < 4:
                m2 = re.search(r"What is (\d+) \+ (\d+)\?", r.content.decode("utf-8"))
                # On 4th fail, supply right CAPTCHA with wrong password so failure increments to 5
                if m2:
                    ans2 = int(m2.group(1)) + int(m2.group(2))
                    r_next = self.client.post(
                        reverse("accountapp:login"),
                        {"email": "adv_stu@example.com", "password": "Wrong!Password", "captcha_answer": str(ans2)},
                    )
                    if "locked" in r_next.content.decode("utf-8").lower():
                        break
        self.assertTrue(LoginHistory.objects.filter(user=self.student, status=LoginHistory.STATUS_LOCKED).exists())
        self.assertTrue(any("Suspicious Login" in m.subject for m in mail.outbox))

    def test_forgot_password_otp_and_session_expiry_extend(self):
        import re
        import time
        from django.core import mail
        from accountapp.security import SESSION_IDLE_TIMEOUT_SECONDS, SESSION_LAST_ACTIVITY_KEY

        # 1. Forgot Password via Email OTP
        self.client.post(reverse("accountapp:forgot_password_otp"), {"action": "request", "email": "adv_stu@example.com"})
        otp_mail = next(msg for msg in reversed(mail.outbox) if "Password Reset" in msg.subject)
        code = re.search(r"\b(\d{6})\b", otp_mail.body).group(1)
        mail.outbox.clear()
        r_reset = self.client.post(
            reverse("accountapp:forgot_password_otp"),
            {"action": "reset", "otp_code": code, "new_password": "BrandNewPass!456", "confirm_password": "BrandNewPass!456"},
        )
        self.assertRedirects(r_reset, reverse("accountapp:login"))
        self.assertTrue(any("Password Was Changed" in m.subject for m in mail.outbox))

        # Log in with new password
        r_in = self.client.post(reverse("accountapp:login"), {"email": "adv_stu@example.com", "password": "BrandNewPass!456"})
        self.assertRedirects(r_in, reverse("studentapp:dashboard"))

        # 2. Change password from Student Settings sends email notification
        mail.outbox.clear()
        r_chg = self.client.post(
            reverse("studentapp:settings"),
            {
                "action": "password",
                "old_password": "BrandNewPass!456",
                "new_password1": "FinalPass!789",
                "new_password2": "FinalPass!789",
            },
        )
        self.assertRedirects(r_chg, reverse("studentapp:settings"))
        self.assertTrue(any("Password Was Changed" in m.subject for m in mail.outbox))

        # 3. Session Status & Continue Session Extend
        st = self.client.get(reverse("accountapp:session_status")).json()
        self.assertTrue(st["authenticated"])
        self.assertGreater(st["expires_in_seconds"], 0)
        ext = self.client.post(reverse("accountapp:session_extend")).json()
        self.assertTrue(ext["ok"])

        # 4. Simulated idle expiration logs user out and redirects to login
        sess = self.client.session
        sess[SESSION_LAST_ACTIVITY_KEY] = int(time.time()) - (SESSION_IDLE_TIMEOUT_SECONDS + 120)
        sess.save()
        r_exp = self.client.get(reverse("studentapp:dashboard"))
        self.assertEqual(r_exp.status_code, 302)
        self.assertIn(reverse("accountapp:login"), r_exp["Location"])


class DedicatedCompaniesPageTests(TestCase):
    """Tests all 10 requirements for the separate /companies/ directory & /companies/<id>/ profile pages."""

    def setUp(self):
        from adminapp.models import CompanyVerificationRecord
        from companyapp.models import CompanyProfile

        # Approved company with active job
        self.u_app = User.objects.create_user("co_app", "co_app@example.com", "Pass!12345")
        UserProfile.objects.create(user=self.u_app, role=UserProfile.ROLE_RECRUITER, profile_completed=True)
        self.c_app = CompanyProfile.objects.create(
            user=self.u_app,
            company_name="AlphaCloud Systems",
            company_email="careers@alphacloud.example",
            contact_number="9999900001",
            website_url="https://alphacloud.example",
            industry="Cloud Computing",
            city="Ahmedabad",
            state="Gujarat",
            company_size="51-200",
            established_year=2019,
            linkedin_url="https://linkedin.com/company/alphacloud",
            description="Cloud native infrastructure and DevOps.",
            profile_completed=True,
            is_active=True,
        )
        CompanyVerificationRecord.objects.create(
            company_profile=self.c_app,
            status=CompanyVerificationRecord.STATUS_APPROVED,
        )
        self.job = Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB,
            title="Senior Cloud Engineer",
            company=self.c_app.company_name,
            posted_by=self.u_app,
            location="Ahmedabad",
            skills="AWS, Docker",
            description="Build cloud platforms.",
            is_active=True,
            listing_status=Opportunity.STATUS_ACTIVE,
        )

        # Approved company with NO active jobs
        self.u_nojob = User.objects.create_user("co_nojob", "co_nojob@example.com", "Pass!12345")
        UserProfile.objects.create(user=self.u_nojob, role=UserProfile.ROLE_RECRUITER, profile_completed=True)
        self.c_nojob = CompanyProfile.objects.create(
            user=self.u_nojob,
            company_name="BetaData Analytics",
            company_email="hr@betadata.example",
            industry="Data Analytics",
            city="Pune",
            state="Maharashtra",
            company_size="11-50",
            description="Enterprise analytics solutions.",
            profile_completed=True,
            is_active=True,
        )
        CompanyVerificationRecord.objects.create(
            company_profile=self.c_nojob,
            status=CompanyVerificationRecord.STATUS_APPROVED,
        )

        # Pending (unapproved) company -> MUST NOT appear publicly
        self.u_pend = User.objects.create_user("co_pend", "co_pend@example.com", "Pass!12345")
        UserProfile.objects.create(user=self.u_pend, role=UserProfile.ROLE_RECRUITER, profile_completed=True)
        self.c_pend = CompanyProfile.objects.create(
            user=self.u_pend,
            company_name="HiddenPendingCorp",
            company_email="pending@hidden.example",
            industry="Cybersecurity",
            city="Ahmedabad",
            profile_completed=True,
            is_active=True,
        )
        CompanyVerificationRecord.objects.create(
            company_profile=self.c_pend,
            status=CompanyVerificationRecord.STATUS_PENDING,
        )

    def test_navbar_links_to_separate_companies_page_and_home_unchanged(self):
        home = self.client.get(reverse("accountapp:home"))
        self.assertEqual(home.status_code, 200)
        self.assertContains(home, f'href="{reverse("accountapp:companies")}"')
        self.assertNotContains(home, '#featured-companies" class="nav-link"')
        self.assertNotContains(home, "Ahmedabad IT Directory")

        # Old /companies/ahmedabad/ redirects safely to universal /companies/
        old = self.client.get(reverse("accountapp:ahmedabad_directory"))
        self.assertRedirects(old, reverse("accountapp:companies"))

        page = self.client.get(reverse("accountapp:companies"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Explore All Companies")
        self.assertNotContains(page, "Ahmedabad IT Directory")
        self.assertContains(page, "AlphaCloud Systems")
        self.assertContains(page, "BetaData Analytics")
        # Unapproved company excluded
        self.assertNotContains(page, "HiddenPendingCorp")

    def test_global_companies_multi_city_and_country_filters(self):
        from adminapp.models import CompanyVerificationRecord
        from companyapp.models import CompanyProfile

        extras = [
            ("MumbaiFinTech", "Mumbai", "Maharashtra", "Mumbai, India"),
            ("BangaloreAI", "Bangalore", "Karnataka", "Bangalore, India"),
            ("DelhiCloud", "Delhi", "Delhi", "New Delhi, India"),
            ("LondonSoft", "London", "", "London, United Kingdom"),
        ]
        for idx, (name, city, state, loc) in enumerate(extras):
            u = User.objects.create_user(f"g_co_{idx}", f"g_co_{idx}@example.com", "Pass!12345")
            UserProfile.objects.create(user=u, role=UserProfile.ROLE_RECRUITER, profile_completed=True)
            cp = CompanyProfile.objects.create(
                user=u,
                company_name=name,
                company_email=f"hr@g{idx}.example",
                city=city,
                state=state,
                location=loc,
                industry="IT Services",
                is_active=True,
                profile_completed=True,
            )
            CompanyVerificationRecord.objects.create(company_profile=cp, status=CompanyVerificationRecord.STATUS_APPROVED)

        all_resp = self.client.get(reverse("accountapp:companies"))
        for expected in ("AlphaCloud Systems", "BetaData Analytics", "MumbaiFinTech", "BangaloreAI", "DelhiCloud", "LondonSoft"):
            self.assertContains(all_resp, expected)

        # Optional City, State, and Country filters
        self.assertContains(self.client.get(reverse("accountapp:companies"), {"city": "Mumbai"}), "MumbaiFinTech")
        self.assertNotContains(self.client.get(reverse("accountapp:companies"), {"city": "Mumbai"}), "BangaloreAI")
        self.assertContains(self.client.get(reverse("accountapp:companies"), {"state": "Karnataka"}), "BangaloreAI")
        self.assertContains(self.client.get(reverse("accountapp:companies"), {"country": "United Kingdom"}), "LondonSoft")
        self.assertNotContains(self.client.get(reverse("accountapp:companies"), {"country": "United Kingdom"}), "MumbaiFinTech")

    def test_search_filters_sorting_and_active_nav(self):
        # Search by name
        r_q = self.client.get(reverse("accountapp:companies"), {"q": "AlphaCloud"})
        self.assertContains(r_q, "AlphaCloud Systems")
        self.assertNotContains(r_q, "BetaData Analytics")

        # Filter by industry + location + size
        r_f = self.client.get(
            reverse("accountapp:companies"),
            {"industry": "Data Analytics", "location": "Pune", "size": "11-50"},
        )
        self.assertContains(r_f, "BetaData Analytics")
        self.assertNotContains(r_f, "AlphaCloud Systems")

        # Filter by hiring_jobs
        r_jobs = self.client.get(reverse("accountapp:companies"), {"type": "hiring_jobs"})
        self.assertContains(r_jobs, "AlphaCloud Systems")
        self.assertNotContains(r_jobs, "BetaData Analytics")

        # Sort A-Z & Z-A
        r_az = self.client.get(reverse("accountapp:companies"), {"sort": "az"})
        self.assertEqual([c.company_name for c in r_az.context["companies"]], ["AlphaCloud Systems", "BetaData Analytics"])
        r_za = self.client.get(reverse("accountapp:companies"), {"sort": "za"})
        self.assertEqual([c.company_name for c in r_za.context["companies"]], ["BetaData Analytics", "AlphaCloud Systems"])

        # Empty search result
        r_empty = self.client.get(reverse("accountapp:companies"), {"q": "NoSuchCompanyXYZ"})
        self.assertContains(r_empty, "No Companies Found")

    def test_company_detail_profile_updates_empty_jobs_and_404s(self):
        # Approved company detail shows jobs, socials, NO personal contact number
        d = self.client.get(reverse("accountapp:company_detail", args=[self.c_app.id]))
        self.assertEqual(d.status_code, 200)
        self.assertContains(d, "Senior Cloud Engineer")
        self.assertContains(d, "Apply Now")
        self.assertContains(d, "LinkedIn")
        self.assertContains(d, "2019")
        self.assertNotContains(d, "9999900001")  # private contact number not leaked
        self.assertContains(d, f'href="{reverse("accountapp:companies")}"')

        # Profile update automatically reflects on public page
        self.c_app.description = "Updated live cloud engineering description."
        self.c_app.save(update_fields=["description"])
        d_upd = self.client.get(reverse("accountapp:company_detail", args=[self.c_app.id]))
        self.assertContains(d_upd, "Updated live cloud engineering description.")

        # Company with no active jobs shows clean empty state
        d_nj = self.client.get(reverse("accountapp:company_detail", args=[self.c_nojob.id]))
        self.assertEqual(d_nj.status_code, 200)
        self.assertContains(d_nj, "No currently verified opportunities available")

        # Unapproved & invalid company IDs return 404
        self.assertEqual(self.client.get(reverse("accountapp:company_detail", args=[self.c_pend.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse("accountapp:company_detail", args=[999999])).status_code, 404)


class CentralizedCompanyRelationshipTests(TestCase):
    """Verifies ONE CompanyProfile -> MANY Jobs & MANY Internships via ForeignKey, isolation, approval, and sync."""

    def test_one_company_many_jobs_internships_sync_approval_and_isolation(self):
        from django.core.exceptions import ValidationError
        from adminapp.models import CompanyVerificationRecord, JobModerationRecord
        from companyapp.models import CompanyProfile

        # 1. Register Company A & create ONE centralized profile
        u_a = User.objects.create_user("cent_a", "cent_a@example.com", "Pass!12345")
        UserProfile.objects.create(user=u_a, role=UserProfile.ROLE_RECRUITER, profile_completed=True)
        cp_a = CompanyProfile.objects.create(
            user=u_a,
            company_name="UniCore Systems",
            company_email="hr@unicore.example",
            industry="Software Development",
            company_type="Private",
            city="Mumbai",
            state="Maharashtra",
            country="India",
            company_size="51-200",
            description="Centralized tech company.",
            profile_completed=True,
            is_active=True,
        )
        ver_a = CompanyVerificationRecord.objects.create(
            company_profile=cp_a,
            status=CompanyVerificationRecord.STATUS_APPROVED,
        )

        # Duplicate company prevention via model.clean()
        dup = CompanyProfile(user=User.objects.create_user("dup_u", "dup_u@example.com", "Pass!12345"), company_name="unicore systems", company_email="other@dup.example")
        with self.assertRaises(ValidationError):
            dup.clean()

        # 2. Post 3 Jobs and 2 Internships through CompanyApp views
        self.client.force_login(u_a)
        for i in range(1, 4):
            self.client.post(
                reverse("companyapp:post_job"),
                {
                    "title": f"Backend Engineer {i}",
                    "description": f"Role description {i}",
                    "skills": "Python, Django",
                    "qualification": "B.Tech",
                    "experience": "1-2 Years",
                    "salary": "8 LPA",
                    "job_type": "Full-Time",
                    "work_mode": "Hybrid",
                    "location": "Mumbai",
                    "vacancies": 2,
                    "listing_status": "Active",
                },
            )
        for j in range(1, 3):
            self.client.post(
                reverse("companyapp:post_internship"),
                {
                    "title": f"Django Intern {j}",
                    "description": f"Internship desc {j}",
                    "skills": "Python, SQL",
                    "qualification": "Pursuing B.Tech",
                    "duration": "6 Months",
                    "stipend": "15,000/month",
                    "work_mode": "Remote",
                    "location": "Remote",
                    "vacancies": 3,
                    "listing_status": "Active",
                },
            )

        # Verify ONE company record and ALL 5 opportunities reference the SAME company_profile FK!
        self.assertEqual(CompanyProfile.objects.filter(company_name__icontains="UniCore").count(), 1)
        self.assertEqual(cp_a.opportunities.count(), 5)
        self.assertEqual(cp_a.jobs.count(), 3)
        self.assertEqual(cp_a.internships.count(), 2)
        for opp in cp_a.opportunities.all():
            self.assertEqual(opp.company_profile_id, cp_a.id)

        # 3. Update company name & email -> changes reflect everywhere automatically!
        self.client.post(
            reverse("companyapp:edit_company_profile"),
            {
                "company_name": "UniCore Global Technologies",
                "company_email": "talent@unicoreglobal.example",
                "industry": "Software Development",
                "company_type": "Private",
                "city": "Mumbai",
                "state": "Maharashtra",
                "country": "India",
                "company_size": "201-500",
                "description": "Updated global tech company.",
            },
        )
        cp_a.refresh_from_db()
        self.assertEqual(cp_a.company_email, "talent@unicoreglobal.example")
        for opp in cp_a.opportunities.all():
            self.assertEqual(opp.company, "UniCore Global Technologies")

        # Job detail page shows centralized company email & profile link!
        one_job = cp_a.jobs.first()
        jd = self.client.get(reverse("accountapp:job_detail", args=[one_job.slug]))
        self.assertContains(jd, "UniCore Global Technologies")
        self.assertContains(jd, "talent@unicoreglobal.example")

        # 4. Moderation gate: pending job is hidden publicly until Approved
        JobModerationRecord.objects.create(opportunity=one_job, status=JobModerationRecord.STATUS_PENDING)
        self.assertEqual(self.client.get(reverse("accountapp:job_detail", args=[one_job.slug])).status_code, 404)
        JobModerationRecord.objects.filter(opportunity=one_job).update(status=JobModerationRecord.STATUS_APPROVED)
        self.assertEqual(self.client.get(reverse("accountapp:job_detail", args=[one_job.slug])).status_code, 200)

        # 5. Student applies & duplicate application is blocked
        stu = User.objects.create_user("cent_stu", "cent_stu@example.com", "Pass!12345")
        UserProfile.objects.create(user=stu, role=UserProfile.ROLE_STUDENT, profile_completed=True)
        self.client.force_login(stu)
        self.client.post(
            reverse("accountapp:job_detail", args=[one_job.slug]),
            {"full_name": "Test Student", "email": "cent_stu@example.com", "note": "Applying"},
        )
        self.client.post(
            reverse("accountapp:job_detail", args=[one_job.slug]),
            {"full_name": "Test Student", "email": "cent_stu@example.com", "note": "Duplicate"},
        )
        self.assertEqual(Application.objects.filter(opportunity=one_job, applicant=stu).count(), 1)

        # 6. Company B data isolation: cannot edit Company A's job
        u_b = User.objects.create_user("cent_b", "cent_b@example.com", "Pass!12345")
        UserProfile.objects.create(user=u_b, role=UserProfile.ROLE_RECRUITER, profile_completed=True)
        cp_b = CompanyProfile.objects.create(user=u_b, company_name="OtherCo", company_email="hr@other.example", is_active=True, profile_completed=True)
        CompanyVerificationRecord.objects.create(company_profile=cp_b, status=CompanyVerificationRecord.STATUS_APPROVED)
        self.client.force_login(u_b)
        self.assertEqual(self.client.get(reverse("companyapp:edit_job", args=[one_job.slug])).status_code, 404)
        self.assertTrue(ver_a.status == CompanyVerificationRecord.STATUS_APPROVED)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_ASYNC=False,
)
class RealCompaniesAndApplySystemTests(TestCase):
    """Covers 10 real IT company reference profiles (zero fake data) and full PDF Apply Now workflow."""

    def test_seed_10_real_it_companies_idempotent_and_honest(self):
        from django.core.management import call_command
        from adminapp.models import CompanyVerificationRecord
        from companyapp.models import CompanyProfile

        call_command("seed_real_it_companies")
        call_command("seed_real_it_companies")  # idempotent!

        refs = CompanyProfile.objects.filter(is_reference_profile=True)
        self.assertEqual(refs.count(), 10)
        for cp in refs:
            # Zero invented company emails, zero fake vacancies, NOT marked verified owner
            self.assertEqual(cp.company_email, "")
            self.assertEqual(cp.user.email, "")
            self.assertTrue(cp.website_url.startswith("https://"))
            self.assertTrue(cp.careers_url.startswith("https://"))
            self.assertEqual(cp.verification_record.status, CompanyVerificationRecord.STATUS_PENDING)
            self.assertEqual(cp.opportunities.count(), 0)

        # All 10 appear on /companies/ with pagination (page 1 = 9, page 2 = 1)
        p1 = self.client.get(reverse("accountapp:companies"))
        p2 = self.client.get(reverse("accountapp:companies"), {"page": 2})
        self.assertEqual(p1.context["total_results"], 10)
        self.assertContains(p1, "Official Reference")
        self.assertEqual(len(p1.context["companies"]) + len(p2.context["companies"]), 10)

        # Detail page shows official careers page + transparent notice + empty verified message
        tcs = refs.get(company_name__startswith="TCS")
        detail = self.client.get(reverse("accountapp:company_detail", args=[tcs.id]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "https://www.tcs.com/careers/india")
        self.assertContains(detail, "No currently verified opportunities available")
        self.assertContains(detail, "Transparency Notice")

        # /jobs/ displays EXACTLY 10 distinct real IT companies
        jobs_page = self.client.get(reverse("accountapp:jobs"))
        self.assertEqual(jobs_page.status_code, 200)
        self.assertContains(jobs_page, "Explore Job Opportunities")
        self.assertEqual(jobs_page.context["job_companies_count"], 10)

        # /internships/ displays EXACTLY 8 distinct real IT internship companies
        interns_page = self.client.get(reverse("accountapp:internships"))
        self.assertEqual(interns_page.status_code, 200)
        self.assertContains(interns_page, "Explore Internship Opportunities")
        self.assertEqual(interns_page.context["internship_companies_count"], 8)
        self.assertNotContains(interns_page, "Capgemini")
        self.assertNotContains(interns_page, "Tech Mahindra")

    def test_full_apply_with_pdf_resume_validation_expiry_and_company_view(self):
        from datetime import date, timedelta
        from django.core import mail
        from django.core.files.uploadedfile import SimpleUploadedFile
        from adminapp.models import CompanyVerificationRecord
        from companyapp.models import CompanyProfile

        co_user = User.objects.create_user("apply_co", "apply_co@example.com", "Pass!12345")
        UserProfile.objects.create(user=co_user, role=UserProfile.ROLE_RECRUITER, profile_completed=True)
        cp = CompanyProfile.objects.create(user=co_user, company_name="ApplyTestCorp", company_email="hr@applytest.example", is_active=True, profile_completed=True)
        CompanyVerificationRecord.objects.create(company_profile=cp, status=CompanyVerificationRecord.STATUS_APPROVED)

        live_job = Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB,
            title="Python Developer",
            company=cp.company_name,
            company_profile=cp,
            posted_by=co_user,
            location="Remote",
            skills="Python, Django",
            description="Build web apps.",
            deadline=date.today() + timedelta(days=15),
            is_active=True,
            listing_status=Opportunity.STATUS_ACTIVE,
        )
        expired_job = Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_INTERNSHIP,
            title="Expired Intern Role",
            company=cp.company_name,
            company_profile=cp,
            posted_by=co_user,
            location="Remote",
            skills="SQL",
            description="Closed role.",
            deadline=date.today() - timedelta(days=2),
            is_active=True,
            listing_status=Opportunity.STATUS_ACTIVE,
        )

        stu = User.objects.create_user("apply_stu", "apply_stu@example.com", "Pass!12345", first_name="Riya", last_name="Desai")
        UserProfile.objects.create(user=stu, role=UserProfile.ROLE_STUDENT, phone="9876500000", degree="B.Tech IT", skills="Python, SQL", profile_completed=True)

        # Anonymous redirected to Student Login
        anon_apply = self.client.get(reverse("accountapp:apply_redirect", args=["job", live_job.slug]))
        self.assertEqual(anon_apply.status_code, 302)
        self.assertIn(reverse("accountapp:login"), anon_apply["Location"])

        self.client.force_login(stu)
        mail.outbox.clear()

        # Expired opportunity blocked!
        r_exp = self.client.post(
            reverse("accountapp:internship_detail", args=[expired_job.slug]),
            {"full_name": "Riya Desai", "email": "apply_stu@example.com"},
            follow=True,
        )
        self.assertContains(r_exp, "expired")
        self.assertFalse(Application.objects.filter(opportunity=expired_job, applicant=stu).exists())

        # Non-PDF resume rejected!
        bad_file = SimpleUploadedFile("cv.txt", b"not a pdf", content_type="text/plain")
        r_bad = self.client.post(
            reverse("accountapp:job_detail", args=[live_job.slug]),
            {"full_name": "Riya Desai", "email": "apply_stu@example.com", "resume_file": bad_file},
        )
        self.assertContains(r_bad, "PDF file")
        self.assertFalse(Application.objects.filter(opportunity=live_job, applicant=stu).exists())

        # Valid PDF resume application succeeds + email confirmation + My Applications link
        pdf = SimpleUploadedFile("riya_cv.pdf", b"%PDF-1.4 sample resume content", content_type="application/pdf")
        r_ok = self.client.post(
            reverse("accountapp:job_detail", args=[live_job.slug]),
            {
                "full_name": "Riya Desai",
                "email": "apply_stu@example.com",
                "phone": "9876500000",
                "qualification": "B.Tech IT",
                "skills": "Python, Django, SQL",
                "cover_letter": "Excited to contribute!",
                "additional_info": "https://github.com/riya",
                "resume_file": pdf,
            },
        )
        self.assertContains(r_ok, "Your application has been submitted successfully through IntelliCareer.")
        app_obj = Application.objects.get(opportunity=live_job, applicant=stu)
        self.assertTrue(app_obj.application_code.startswith("IC-APP-"))
        self.assertContains(r_ok, app_obj.application_code)
        self.assertEqual(app_obj.status, Application.STATUS_PENDING)
        self.assertTrue(bool(app_obj.resume_file))
        self.assertEqual(app_obj.phone, "9876500000")
        self.assertEqual(app_obj.cover_letter, "Excited to contribute!")
        self.assertTrue(any("Application Received" in m.subject for m in mail.outbox))

        # My Applications shows PDF link & Application ID
        my_apps = self.client.get(reverse("studentapp:my_applications"))
        self.assertContains(my_apps, "Python Developer")
        self.assertContains(my_apps, app_obj.application_code)
        self.assertContains(my_apps, "PDF &rarr;")

        # External application mode shows official link & blocks internal submission
        ext_job = Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB,
            title="External Official Role",
            company=cp.company_name,
            company_profile=cp,
            posted_by=co_user,
            location="Remote",
            skills="Python",
            description="Apply externally.",
            application_mode=Opportunity.APP_MODE_EXTERNAL,
            official_source_url="https://www.tcs.com/careers/india",
            is_active=True,
            listing_status=Opportunity.STATUS_ACTIVE,
        )
        ext_get = self.client.get(reverse("accountapp:job_detail", args=[ext_job.slug]))
        self.assertContains(ext_get, "Apply on Official Website")
        self.assertContains(ext_get, "https://www.tcs.com/careers/india")
        ext_post = self.client.post(
            reverse("accountapp:job_detail", args=[ext_job.slug]),
            {"full_name": "Riya Desai", "email": "apply_stu@example.com"},
            follow=True,
        )
        self.assertContains(ext_post, "official website")
        self.assertFalse(Application.objects.filter(opportunity=ext_job, applicant=stu).exists())

        # Company owner sees uploaded PDF resume and details
        self.client.force_login(co_user)
        co_detail = self.client.get(reverse("companyapp:application_detail", args=[app_obj.id]))
        self.assertContains(co_detail, "Download Uploaded Resume (PDF)")
        self.assertContains(co_detail, "Excited to contribute!")
        self.assertContains(co_detail, "https://github.com/riya")


class CompanyDashboardCountsIsolationTests(TestCase):
    """Verifies real-time, non-expired, strictly isolated Job & Internship counts on Company & Admin dashboards."""

    def _mk_company(self, uname, email, cname):
        from adminapp.models import CompanyVerificationRecord
        from companyapp.models import CompanyProfile

        u = User.objects.create_user(uname, email, "Pass!12345")
        UserProfile.objects.create(user=u, role=UserProfile.ROLE_RECRUITER, profile_completed=True)
        cp = CompanyProfile.objects.create(user=u, company_name=cname, company_email=email, is_active=True, profile_completed=True)
        CompanyVerificationRecord.objects.create(company_profile=cp, status=CompanyVerificationRecord.STATUS_APPROVED)
        return u, cp

    def test_zero_counts_isolation_expiry_draft_close_and_admin(self):
        from datetime import date, timedelta

        u_a, cp_a = self._mk_company("dash_a", "dash_a@example.com", "CompanyAlpha")
        u_b, cp_b = self._mk_company("dash_b", "dash_b@example.com", "CompanyBeta")

        # 1. Zero counts empty states
        self.client.force_login(u_a)
        d0 = self.client.get(reverse("companyapp:dashboard"))
        self.assertContains(d0, "Available Job Vacancies (0)")
        self.assertContains(d0, "Active Internship Opportunities (0)")
        self.assertContains(d0, "You haven&apos;t posted any active job vacancies yet.")
        self.assertContains(d0, "You haven&apos;t posted any active internship opportunities yet.")

        # 2. Company A: 3 active jobs + 1 draft + 1 expired + 2 active internships + 1 closed internship
        active_a_jobs = []
        for i in range(3):
            active_a_jobs.append(Opportunity.objects.create(
                opportunity_type=Opportunity.TYPE_JOB, title=f"A-Job-{i}", company=cp_a.company_name,
                company_profile=cp_a, posted_by=u_a, location="Remote", skills="Python",
                description="Live job", listing_status=Opportunity.STATUS_ACTIVE, is_active=True,
                deadline=date.today() + timedelta(days=10),
            ))
        Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB, title="A-Draft", company=cp_a.company_name,
            company_profile=cp_a, posted_by=u_a, location="Remote", skills="Python",
            description="Draft", listing_status=Opportunity.STATUS_DRAFT, is_active=False,
        )
        Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB, title="A-Expired", company=cp_a.company_name,
            company_profile=cp_a, posted_by=u_a, location="Remote", skills="Python",
            description="Expired", listing_status=Opportunity.STATUS_ACTIVE, is_active=True,
            deadline=date.today() - timedelta(days=1),
        )
        for j in range(2):
            Opportunity.objects.create(
                opportunity_type=Opportunity.TYPE_INTERNSHIP, title=f"A-Int-{j}", company=cp_a.company_name,
                company_profile=cp_a, posted_by=u_a, location="Remote", skills="SQL",
                description="Live intern", listing_status=Opportunity.STATUS_ACTIVE, is_active=True,
            )
        Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_INTERNSHIP, title="A-Closed-Int", company=cp_a.company_name,
            company_profile=cp_a, posted_by=u_a, location="Remote", skills="SQL",
            description="Closed", listing_status=Opportunity.STATUS_CLOSED, is_active=False,
        )

        # 3. Company B: 5 active jobs + 4 active internships
        for i in range(5):
            Opportunity.objects.create(
                opportunity_type=Opportunity.TYPE_JOB, title=f"B-Job-{i}", company=cp_b.company_name,
                company_profile=cp_b, posted_by=u_b, location="Mumbai", skills="Java",
                description="Live B job", listing_status=Opportunity.STATUS_ACTIVE, is_active=True,
            )
        for j in range(4):
            Opportunity.objects.create(
                opportunity_type=Opportunity.TYPE_INTERNSHIP, title=f"B-Int-{j}", company=cp_b.company_name,
                company_profile=cp_b, posted_by=u_b, location="Mumbai", skills="React",
                description="Live B intern", listing_status=Opportunity.STATUS_ACTIVE, is_active=True,
            )

        # Company A sees ONLY (3) and (2) in active counts & active lists
        da = self.client.get(reverse("companyapp:dashboard"))
        self.assertContains(da, "Available Job Vacancies (3)")
        self.assertContains(da, "Active Internship Opportunities (2)")
        self.assertNotContains(da, "B-Job-0")
        active_job_titles = [o.title for o in da.context["active_job_list"]]
        self.assertNotIn("A-Draft", active_job_titles)
        self.assertNotIn("A-Expired", active_job_titles)

        # Closing 1 job dynamically decreases Company A count to (2)
        active_a_jobs[0].listing_status = Opportunity.STATUS_CLOSED
        active_a_jobs[0].is_active = False
        active_a_jobs[0].save(update_fields=["listing_status", "is_active"])
        da2 = self.client.get(reverse("companyapp:dashboard"))
        self.assertContains(da2, "Available Job Vacancies (2)")

        # Company B sees ONLY (5) and (4)
        self.client.force_login(u_b)
        db = self.client.get(reverse("companyapp:dashboard"))
        self.assertContains(db, "Available Job Vacancies (5)")
        self.assertContains(db, "Active Internship Opportunities (4)")
        self.assertNotContains(db, "A-Job-1")

        # Admin sees accurate per-company active non-expired counts
        adm = User.objects.create_superuser("cnt_adm", "cnt_adm@intellicareer.in", "AdminPass!123")
        UserProfile.objects.create(user=adm, role=UserProfile.ROLE_ADMIN, profile_completed=True)
        self.client.force_login(adm)
        ad_co = self.client.get(reverse("adminapp:companies"))
        rows = {r["obj"].id: (r["jobs_count"], r["internships_count"]) for r in ad_co.context["companies"]}
        self.assertEqual(rows[cp_a.id], (2, 2))
        self.assertEqual(rows[cp_b.id], (5, 4))


class HomePageFeaturedSamplesTests(TestCase):
    """Verifies in-memory Sample Jobs & Internships fill empty Home Page slots without touching DB counts."""

    def test_empty_db_shows_4_sample_jobs_and_4_sample_internships(self):
        resp = self.client.get(reverse("accountapp:home"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context["featured_jobs"]), 4)
        self.assertEqual(len(resp.context["internships"]), 4)
        self.assertEqual(resp.context["live_jobs_count"], 0)
        self.assertEqual(resp.context["live_internships_count"], 0)
        # Never persisted into Opportunity table!
        self.assertEqual(Opportunity.objects.count(), 0)
        self.assertContains(resp, "Sample Opportunity – Demonstration Only")
        self.assertContains(resp, "Python Developer")
        self.assertContains(resp, "React Developer")
        self.assertContains(resp, "Java Developer")
        self.assertContains(resp, "Web Developer")
        self.assertContains(resp, "Python Development Intern")
        self.assertContains(resp, "Web Development Intern")
        self.assertContains(resp, "Data Analytics Intern")
        self.assertContains(resp, "UI/UX Design Intern")
        # Filter pills & View All buttons intact
        self.assertContains(resp, reverse("accountapp:jobs"))
        self.assertContains(resp, reverse("accountapp:internships"))
        self.assertNotContains(resp, "Apply Now")  # sample cards have NO working Apply button!

    def test_live_opportunities_appear_first_before_samples(self):
        u = User.objects.create_user("home_co", "home_co@example.com", "Pass!12345")
        UserProfile.objects.create(user=u, role=UserProfile.ROLE_RECRUITER, profile_completed=True)
        live_job = Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB,
            title="Live Verified Cloud Architect",
            company="RealCo",
            posted_by=u,
            location="Remote",
            skills="AWS, Python",
            description="Actual live role",
            listing_status=Opportunity.STATUS_ACTIVE,
            is_active=True,
            is_sample=False,
        )
        resp = self.client.get(reverse("accountapp:home"))
        self.assertEqual(resp.context["live_jobs_count"], 1)
        self.assertEqual(len(resp.context["featured_jobs"]), 4)
        first = resp.context["featured_jobs"][0]
        self.assertEqual(first.pk, live_job.pk)
        self.assertContains(resp, "Live Verified Cloud Architect")
        # Remaining 3 are in-memory samples (DB still has ONLY 1 Opportunity!)
        self.assertEqual(Opportunity.objects.count(), 1)
        self.assertTrue(resp.context["featured_jobs"][1]["is_demo_only"])


class ExploreCategoriesTests(TestCase):
    """Tests all 8 Explore Opportunities categories on Home, Jobs, and Internships pages."""

    EXPECTED_CATEGORIES = [
        ("python", "Python Development", ["Python", "Django", "Flask", "REST API", "SQL"]),
        ("web-development", "Web Development", ["HTML", "CSS", "JavaScript", "Bootstrap", "PHP"]),
        ("react", "React Development", ["React.js", "JavaScript", "JSX", "Redux", "API Integration"]),
        ("java", "Java Development", ["Java", "Spring Boot", "Hibernate", "MySQL", "OOP"]),
        ("data-analytics", "Data Analytics", ["Python", "SQL", "Excel", "Power BI", "Statistics"]),
        ("ui-ux-design", "UI/UX Design", ["Figma", "Wireframing", "Prototyping", "UI Design", "UX Research"]),
        ("digital-marketing", "Digital Marketing", ["SEO", "Social Media Marketing", "Google Ads", "Content Marketing", "Analytics"]),
        ("mobile-development", "Mobile App Development", ["Flutter", "Dart", "Kotlin", "Android", "Firebase"]),
    ]

    def test_seed_categories_idempotent_and_homepage_cards(self):
        from django.core.management import call_command

        call_command("seed_categories")
        call_command("seed_categories")
        self.assertEqual(JobCategory.objects.count(), 8)

        home = self.client.get(reverse("accountapp:home"))
        self.assertEqual(home.status_code, 200)
        self.assertContains(
            home,
            "Discover opportunities that match your skills and career interests. Choose your preferred career field and explore relevant jobs and internships.",
        )
        for slug, title, skills in self.EXPECTED_CATEGORIES:
            self.assertContains(home, title)
            self.assertContains(home, f'{reverse("accountapp:jobs")}?category={slug}')
            for skill in skills:
                self.assertContains(home, skill)

    def test_all_8_categories_filter_jobs_internships_and_empty_state(self):
        from django.core.management import call_command

        call_command("seed_categories")
        empty_msg = "No opportunities are currently available in this category. Please explore other categories."

        for slug, title, _skills in self.EXPECTED_CATEGORIES:
            rj = self.client.get(reverse("accountapp:jobs"), {"category": slug})
            self.assertEqual(rj.status_code, 200)
            self.assertContains(rj, title)
            self.assertContains(rj, f'{reverse("accountapp:internships")}?category={slug}')
            self.assertContains(rj, "Explore matching Internships")
            self.assertContains(rj, empty_msg)
            self.assertEqual(rj.context["total_count"], 0)
            self.assertContains(rj, f'<option value="{slug}" selected>')

            ri = self.client.get(reverse("accountapp:internships"), {"category": slug})
            self.assertEqual(ri.status_code, 200)
            self.assertContains(ri, title)
            self.assertContains(ri, f'{reverse("accountapp:jobs")}?category={slug}')
            self.assertContains(ri, "Explore matching Jobs")
            self.assertContains(ri, empty_msg)
            self.assertEqual(ri.context["total_count"], 0)
            self.assertContains(ri, f'<option value="{slug}" selected>')

    def test_live_category_filtering_excludes_samples_and_expired(self):
        from datetime import date, timedelta
        from django.core.management import call_command

        call_command("seed_categories")
        py_cat = JobCategory.objects.get(slug="python")
        u = User.objects.create_user("cat_co", "cat_co@example.com", "Pass!12345")
        UserProfile.objects.create(user=u, role=UserProfile.ROLE_RECRUITER, profile_completed=True)

        Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB,
            title="Live Python API Developer",
            company="PyCorp",
            posted_by=u,
            category=py_cat,
            location="Remote",
            skills="Python, Django",
            description="Live role.",
            deadline=date.today() + timedelta(days=10),
            is_active=True,
            listing_status=Opportunity.STATUS_ACTIVE,
            is_sample=False,
        )
        Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB,
            title="Expired Python Role",
            company="PyCorp",
            posted_by=u,
            category=py_cat,
            location="Remote",
            skills="Python",
            description="Expired.",
            deadline=date.today() - timedelta(days=2),
            is_active=True,
            listing_status=Opportunity.STATUS_ACTIVE,
            is_sample=False,
        )
        Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB,
            title="Sample Python Role",
            company="DemoCo",
            posted_by=u,
            category=py_cat,
            location="Remote",
            skills="Python",
            description="Sample.",
            is_active=True,
            listing_status=Opportunity.STATUS_ACTIVE,
            is_sample=True,
        )
        Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_INTERNSHIP,
            title="Live Python Backend Intern",
            company="PyCorp",
            posted_by=u,
            category=py_cat,
            location="Hybrid",
            duration="6 Months",
            skills="Python, Flask",
            description="Live intern.",
            is_active=True,
            listing_status=Opportunity.STATUS_ACTIVE,
            is_sample=False,
        )

        # Python jobs shows ONLY the 1 live non-expired, non-sample job
        rj_py = self.client.get(reverse("accountapp:jobs"), {"category": "python"})
        self.assertEqual(rj_py.context["total_count"], 1)
        self.assertContains(rj_py, "Live Python API Developer")
        self.assertNotContains(rj_py, "Expired Python Role")
        self.assertNotContains(rj_py, "Sample Python Role")

        # Python internships shows ONLY the 1 live internship
        ri_py = self.client.get(reverse("accountapp:internships"), {"category": "python"})
        self.assertEqual(ri_py.context["total_count"], 1)
        self.assertContains(ri_py, "Live Python Backend Intern")

        # Java jobs shows exact empty state
        rj_java = self.client.get(reverse("accountapp:jobs"), {"category": "java"})
        self.assertEqual(rj_java.context["total_count"], 0)
        self.assertContains(rj_java, "No opportunities are currently available in this category. Please explore other categories.")

        # Home page Python card displays real live count (2 = 1 live job + 1 live intern), Java shows no fake count
        home = self.client.get(reverse("accountapp:home"))
        cats_by_slug = {c.slug: c.live_count for c in home.context["categories"]}
        self.assertEqual(cats_by_slug["python"], 2)
        self.assertEqual(cats_by_slug["java"], 0)












