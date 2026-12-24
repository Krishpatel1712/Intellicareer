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






