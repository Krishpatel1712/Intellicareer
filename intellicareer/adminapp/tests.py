"""Comprehensive end-to-end integration tests for IntelliCareer (Tests 1-15)."""

from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from accountapp.models import Application, JobCategory, Opportunity, UserProfile
from adminapp.models import CompanyVerificationRecord, DirectoryCompany, JobModerationRecord
from companyapp.models import CompanyProfile


def _tiny_png(name="logo.png"):
    # Minimal valid 1x1 PNG bytes
    data = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
        b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    return SimpleUploadedFile(name, data, content_type="image/png")


class IntelliCareerIntegrationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin_tester",
            email="admin_tester@intellicareer.in",
            password="StrongAdminPassword!123",
            first_name="Site",
            last_name="Admin",
        )
        UserProfile.objects.create(user=self.admin, role=UserProfile.ROLE_ADMIN, profile_completed=True)

        self.student = User.objects.create_user(
            username="student_tester",
            email="student@example.com",
            password="StudentPassword!123",
            first_name="Aarav",
            last_name="Patel",
        )
        UserProfile.objects.create(
            user=self.student,
            role=UserProfile.ROLE_STUDENT,
            phone="9876543210",
            college="LD College",
            degree="B.Tech CE",
            skills="Python, Django",
            profile_completed=True,
        )

        self.category = JobCategory.objects.create(
            slug="software-development",
            title="Software Development",
            description="Software roles",
        )

        self.company_user = User.objects.create_user(
            username="recruiter_tester",
            email="hr@existingtech.com",
            password="RecruiterPassword!123",
            first_name="Riya",
            last_name="Shah",
        )
        UserProfile.objects.create(
            user=self.company_user,
            role=UserProfile.ROLE_RECRUITER,
            company_name="ExistingTech",
            profile_completed=True,
        )
        self.company = CompanyProfile.objects.create(
            user=self.company_user,
            company_name="ExistingTech",
            company_email="hr@existingtech.com",
            contact_number="9999988888",
            website_url="https://existingtech.com",
            location="SG Highway",
            city="Ahmedabad",
            state="Gujarat",
            industry="Software Development",
            description="Existing software company.",
            profile_completed=True,
            is_active=True,
        )
        CompanyVerificationRecord.objects.create(
            company_profile=self.company,
            status=CompanyVerificationRecord.STATUS_PENDING,
        )

        self.job = Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB,
            title="Django Engineer",
            company="ExistingTech",
            category=self.category,
            posted_by=self.company_user,
            location="Ahmedabad",
            skills="Python, Django",
            description="Build Django APIs.",
            salary="6 LPA",
            listing_status=Opportunity.STATUS_ACTIVE,
            is_active=True,
        )
        self.internship = Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_INTERNSHIP,
            title="Python Development Intern",
            company="ExistingTech",
            category=self.category,
            posted_by=self.company_user,
            location="Ahmedabad",
            skills="Python, Django",
            description="Learn Django.",
            duration="3 Months",
            stipend="₹10,000 / month",
            listing_status=Opportunity.STATUS_ACTIVE,
            is_active=True,
        )
        self.app_job = Application.objects.create(
            opportunity=self.job,
            applicant=self.student,
            full_name="Aarav Patel",
            email="student@example.com",
            status=Application.STATUS_PENDING,
        )

    def _login_admin(self):
        return self.client.post(
            reverse("adminapp:login"),
            {"username": self.admin.email, "password": "StrongAdminPassword!123"},
        )

    def test_01_02_03_company_signup_and_homepage_approval_workflow(self):
        # TEST 1 & 2: Full company signup with logo & validation
        resp = self.client.post(
            reverse("accountapp:signup"),
            {
                "full_name": "Neha Mehta",
                "email": "neha@newspark.in",
                "role": "recruiter",
                "password": "SafePassword!2026",
                "confirm_password": "SafePassword!2026",
                "terms": "on",
                "company_name": "NewSpark Labs",
                "company_email": "careers@newspark.in",
                "contact_number": "+91 98250 11111",
                "website_url": "https://newspark.in",
                "company_location": "Prahlad Nagar",
                "city": "Ahmedabad",
                "state": "Gujarat",
                "industry": "Web Development",
                "description": "Web engineering company based in Ahmedabad.",
                "company_logo": _tiny_png("newspark.png"),
            },
        )
        self.assertEqual(resp.status_code, 302)
        cp = CompanyProfile.objects.get(company_name="NewSpark Labs")
        self.assertEqual(cp.city, "Ahmedabad")
        self.assertEqual(cp.state, "Gujarat")
        self.assertEqual(cp.industry, "Web Development")
        self.assertTrue(cp.user.check_password("SafePassword!2026"))
        self.assertNotEqual(cp.user.password, "SafePassword!2026")
        self.assertEqual(cp.verification_record.status, CompanyVerificationRecord.STATUS_PENDING)

        # Duplicate company registration must be blocked
        self.client.logout()
        dup = self.client.post(
            reverse("accountapp:signup"),
            {
                "full_name": "Other Person",
                "email": "other@newspark.in",
                "role": "recruiter",
                "password": "SafePassword!2026",
                "confirm_password": "SafePassword!2026",
                "terms": "on",
                "company_name": "newspark labs",
                "company_email": "other2@newspark.in",
            },
        )
        self.assertEqual(dup.status_code, 200)
        self.assertEqual(CompanyProfile.objects.filter(company_name__iexact="NewSpark Labs").count(), 1)

        # TEST 3: Pending company must NOT appear on public Home Page
        home_pending = self.client.get(reverse("accountapp:home"))
        self.assertNotContains(home_pending, "NewSpark Labs")

        # Admin approves company -> appears automatically on Home Page
        self._login_admin()
        self.client.post(
            reverse("adminapp:companies"),
            {"company_id": cp.id, "status": "Approved", "notes": "Verified"},
        )
        home_approved = self.client.get(reverse("accountapp:home"))
        self.assertContains(home_approved, "NewSpark Labs")
        # Public detail page works
        detail = self.client.get(reverse("accountapp:company_detail", args=[cp.id]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "NewSpark Labs")
        # Home page filter by industry works
        filtered_miss = self.client.get(reverse("accountapp:home"), {"company_industry": "Cybersecurity"})
        self.assertNotContains(filtered_miss, "NewSpark Labs")
        filtered_hit = self.client.get(reverse("accountapp:home"), {"company_q": "NewSpark", "company_city": "Ahmedabad"})
        self.assertContains(filtered_hit, "NewSpark Labs")

    def test_04_05_14_admin_login_and_rbac(self):
        # TEST 4: /adminapp/ shows login page first
        login_page = self.client.get(reverse("adminapp:login"))
        self.assertEqual(login_page.status_code, 200)
        self.assertContains(login_page, "Admin Sign In")

        # Dashboard redirects unauthenticated user to /adminapp/
        dash_anon = self.client.get(reverse("adminapp:dashboard"))
        self.assertEqual(dash_anon.status_code, 302)
        self.assertIn("/adminapp/?next=", dash_anon["Location"])

        # TEST 14: Student & Company cannot log into AdminApp or access dashboard
        self.client.post(reverse("adminapp:login"), {"username": self.student.email, "password": "StudentPassword!123"})
        self.assertNotIn("_auth_user_id", self.client.session)

        self.client.force_login(self.student)
        stu_dash = self.client.get(reverse("adminapp:dashboard"))
        self.assertEqual(stu_dash.status_code, 302)
        self.assertNotIn("/adminapp/dashboard/", stu_dash["Location"])

        self.client.force_login(self.company_user)
        comp_dash = self.client.get(reverse("adminapp:dashboard"))
        self.assertEqual(comp_dash.status_code, 302)
        self.assertNotIn("/adminapp/dashboard/", comp_dash["Location"])

        self.client.logout()
        # Wrong password rejected
        bad = self.client.post(reverse("adminapp:login"), {"email": self.admin.email, "password": "wrong"})
        self.assertEqual(bad.status_code, 200)
        self.assertContains(bad, "Invalid email or password.")

        # TEST 5: Valid Admin login redirects to dashboard with live counts & no-store headers
        ok = self._login_admin()
        self.assertRedirects(ok, reverse("adminapp:dashboard"))
        dash = self.client.get(reverse("adminapp:dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertIn("no-store", dash["Cache-Control"])
        self.assertContains(dash, "Total Students")
        self.assertContains(dash, "Pending Approvals")

        # Logout destroys session & redirects to /adminapp/
        lo = self.client.post(reverse("adminapp:logout"))
        self.assertRedirects(lo, reverse("adminapp:login"))
        self.assertNotIn("_auth_user_id", self.client.session)

        # Remember Me on AdminApp login sets 30-day persistent expiry
        from accountapp.security import REMEMBER_ME_SECONDS
        rem = self.client.post(
            reverse("adminapp:login"),
            {"email": self.admin.email, "password": "StrongAdminPassword!123", "remember_me": "on"},
        )
        self.assertRedirects(rem, reverse("adminapp:dashboard"))
        self.assertEqual(self.client.session.get_expiry_age(), REMEMBER_ME_SECONDS)
        self.assertFalse(self.client.session.get_expire_at_browser_close())

    def test_06_07_student_management_and_safe_delete(self):
        self._login_admin()
        # TEST 6: View students & detail
        lst = self.client.get(reverse("adminapp:students"))
        self.assertEqual(lst.status_code, 200)
        self.assertContains(lst, "Aarav Patel")
        self.assertContains(lst, "LD College")

        det = self.client.get(reverse("adminapp:student_detail", args=[self.student.id]))
        self.assertEqual(det.status_code, 200)
        self.assertContains(det, "Applied Jobs (1)")
        self.assertContains(det, "Django Engineer")

        # TEST 7: Edit & deactivate & safely delete student (Company & Job untouched!)
        self.client.post(
            reverse("adminapp:student_edit", args=[self.student.id]),
            {
                "first_name": "AaravUpdated",
                "last_name": "Patel",
                "email": self.student.email,
                "is_active": "on",
                "phone": "9000011111",
                "location": "Surat",
                "college": "SVNIT",
                "degree": "M.Tech",
                "skills": "Python, ML",
            },
        )
        self.student.refresh_from_db()
        self.assertEqual(self.student.first_name, "AaravUpdated")

        self.client.post(reverse("adminapp:student_delete", args=[self.student.id]))
        self.assertFalse(User.objects.filter(pk=self.student.id).exists())
        # Related company & job MUST still exist!
        self.assertTrue(CompanyProfile.objects.filter(pk=self.company.id).exists())
        self.assertTrue(Opportunity.objects.filter(pk=self.job.id).exists())

    def test_08_09_10_11_12_13_15_admin_modules_and_live_metrics(self):
        self._login_admin()
        # TEST 8 & 9: Companies list, detail, approve, deactivate, delete
        self.assertContains(self.client.get(reverse("adminapp:companies")), "ExistingTech")
        self.assertContains(self.client.get(reverse("adminapp:company_detail", args=[self.company.id])), "Django Engineer")
        self.client.post(reverse("adminapp:companies"), {"company_id": self.company.id, "status": "Approved"})
        self.company.verification_record.refresh_from_db()
        self.assertEqual(self.company.verification_record.status, "Approved")

        self.client.post(reverse("adminapp:company_toggle_active", args=[self.company.id]))
        self.company.refresh_from_db()
        self.assertFalse(self.company.is_active)
        # Deactivated company must NOT appear in Featured Companies on public Home Page
        home_deact = self.client.get(reverse("accountapp:home"))
        self.assertNotIn(self.company, home_deact.context["featured_companies"])

        # TEST 10: Ahmedabad IT Company Directory CRUD + CSV import
        self.client.post(
            reverse("adminapp:ahmedabad_companies"),
            {
                "company_name": "TatvaSoft",
                "website_url": "https://www.tatvasoft.com",
                "location": "SG Highway",
                "city": "Ahmedabad",
                "state": "Gujarat",
                "industry": "Software Development",
                "description": "Custom software development.",
                "has_jobs": "on",
                "has_internships": "on",
                "is_approved": "on",
                "is_active": "on",
            },
        )
        self.assertTrue(DirectoryCompany.objects.filter(company_name="TatvaSoft").exists())
        csv_bytes = (
            "company_name,website_url,location,city,state,industry,description,has_jobs,has_internships,source_url\n"
            "TatvaSoft,https://www.tatvasoft.com,SG Highway,Ahmedabad,Gujarat,Software Development,Dup,1,1,https://www.tatvasoft.com\n"
            "Simform,https://www.simform.com,Ahmedabad,Ahmedabad,Gujarat,Cloud Computing,Cloud engineering,1,1,https://www.simform.com\n"
        ).encode("utf-8")
        self.client.post(
            reverse("adminapp:ahmedabad_companies_import"),
            {"csv_file": SimpleUploadedFile("amd.csv", csv_bytes, content_type="text/csv")},
        )
        self.assertEqual(DirectoryCompany.objects.filter(company_name="TatvaSoft").count(), 1)
        self.assertTrue(DirectoryCompany.objects.filter(company_name="Simform", is_approved=False).exists())

        # TEST 11: Internship Companies page
        ic_page = self.client.get(reverse("adminapp:internship_companies"), {"track": "Python Development"})
        self.assertEqual(ic_page.status_code, 200)
        self.assertContains(ic_page, "Python Development Intern")
        self.assertContains(ic_page, "TatvaSoft")

        # TEST 12: Jobs & Internships add/filter/moderate/delete
        self.client.post(
            reverse("adminapp:opportunity_add", args=["job"]),
            {
                "title": "Backend QA Engineer",
                "company": "ExistingTech",
                "category": self.category.id,
                "location": "Ahmedabad",
                "work_mode": "Hybrid",
                "job_type": "Full-Time",
                "experience": "0-2 Years",
                "salary": "5 LPA",
                "skills": "Python, Pytest",
                "vacancies": 2,
                "description": "Test APIs thoroughly.",
                "listing_status": "Active",
                "is_active": "on",
            },
        )
        qa_job = Opportunity.objects.get(title="Backend QA Engineer")
        jobs_filtered = self.client.get(reverse("adminapp:jobs"), {"skills": "Pytest", "company": "ExistingTech"})
        self.assertContains(jobs_filtered, "Backend QA Engineer")

        # TEST 13: Applications view & status update
        self.assertContains(self.client.get(reverse("adminapp:applications")), "Aarav Patel")
        self.client.post(reverse("adminapp:applications"), {"app_id": self.app_job.id, "status": "Shortlisted"})
        self.app_job.refresh_from_db()
        self.assertEqual(self.app_job.status, "Shortlisted")

        # TEST 15: Dashboard metrics updated dynamically
        dash = self.client.get(reverse("adminapp:dashboard"))
        self.assertEqual(dash.context["metrics"]["total_jobs_only"], 2)
        self.assertEqual(dash.context["metrics"]["total_internships"], 1)
        self.assertEqual(dash.context["metrics"]["shortlisted_candidates"], 1)

        # Clean delete job & company
        self.client.post(reverse("adminapp:opportunity_delete", args=[qa_job.id]))
        self.assertFalse(Opportunity.objects.filter(pk=qa_job.id).exists())
        self.client.post(reverse("adminapp:company_delete", args=[self.company.id]))
        self.assertFalse(CompanyProfile.objects.filter(pk=self.company.id).exists())


class MultiTabSessionAndIsolationTests(TestCase):
    """Covers multi-tab navigation, single-hop RBAC, cookie/cache headers, root URLs, and phantom-row prevention."""

    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="mt_admin",
            email="mt_admin@intellicareer.in",
            password="AdminStrongPassword!123",
        )
        UserProfile.objects.create(user=self.admin, role=UserProfile.ROLE_ADMIN, profile_completed=True)

        self.student = User.objects.create_user(
            username="mt_student",
            email="mt_student@example.com",
            password="StudentStrongPassword!123",
        )
        UserProfile.objects.create(user=self.student, role=UserProfile.ROLE_STUDENT, profile_completed=True)

        self.recruiter = User.objects.create_user(
            username="mt_recruiter",
            email="mt_recruiter@company.com",
            password="CompanyStrongPassword!123",
        )
        UserProfile.objects.create(
            user=self.recruiter,
            role=UserProfile.ROLE_RECRUITER,
            company_name="MT Tech Pvt Ltd",
            profile_completed=True,
        )
        CompanyProfile.objects.create(
            user=self.recruiter,
            company_name="MT Tech Pvt Ltd",
            company_email="mt_recruiter@company.com",
            profile_completed=True,
            is_active=True,
        )

    def test_root_urls_and_no_404s(self):
        # /company/, /student/, /adminapp/ must never return 404
        self.assertEqual(self.client.get("/adminapp/").status_code, 200)
        self.assertEqual(self.client.get("/company/").status_code, 302)
        self.assertEqual(self.client.get("/student/").status_code, 302)

    def test_company_multitab_navigation_and_admin_tab_does_not_overwrite_on_get(self):
        # Log in as Company user
        resp = self.client.post(
            reverse("accountapp:login"),
            {"email": self.recruiter.email, "password": "CompanyStrongPassword!123"},
        )
        self.assertRedirects(resp, reverse("companyapp:dashboard"))

        # Tab 1 navigates across CompanyApp pages independently
        for url_name in ("companyapp:dashboard", "companyapp:company_profile", "companyapp:manage_jobs", "companyapp:applications"):
            r = self.client.get(reverse(url_name))
            self.assertEqual(r.status_code, 200)
            self.assertIn("no-store", r["Cache-Control"])

        # Tab 2 opens /adminapp/ (GET) — must NOT overwrite or destroy Tab 1's Company session
        ad_page = self.client.get("/adminapp/")
        self.assertEqual(ad_page.status_code, 200)
        self.assertContains(ad_page, "does not have Admin privileges")
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.recruiter.id)

        # Tab 1 refresh still serves CompanyApp Dashboard cleanly
        self.assertEqual(self.client.get(reverse("companyapp:dashboard")).status_code, 200)

        # Recruiter trying to access StudentApp or AdminApp gets single-hop redirect back to Company Dashboard
        to_stu = self.client.get(reverse("studentapp:dashboard"))
        self.assertEqual(to_stu.status_code, 302)
        self.assertEqual(to_stu["Location"], reverse("companyapp:dashboard"))

        to_adm = self.client.get(reverse("adminapp:dashboard"))
        self.assertEqual(to_adm.status_code, 302)
        self.assertEqual(to_adm["Location"], reverse("companyapp:dashboard"))

    def test_admin_opening_company_or_student_creates_no_phantom_records(self):
        from studentapp.models import StudentDetails

        self.client.post(
            reverse("adminapp:login"),
            {"email": self.admin.email, "password": "AdminStrongPassword!123"},
        )
        # Admin navigates AdminApp pages
        dash = self.client.get(reverse("adminapp:dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertIn("no-store", dash["Cache-Control"])

        # Admin accidentally visits /company/dashboard/ and /student/dashboard/ and /dashboard/admin/
        r_co = self.client.get(reverse("companyapp:dashboard"))
        self.assertEqual(r_co.status_code, 302)
        self.assertEqual(r_co["Location"], reverse("adminapp:dashboard"))

        r_st = self.client.get(reverse("studentapp:dashboard"))
        self.assertEqual(r_st.status_code, 302)
        self.assertEqual(r_st["Location"], reverse("adminapp:dashboard"))

        r_leg = self.client.get(reverse("accountapp:admin_dashboard"))
        self.assertEqual(r_leg.status_code, 302)
        self.assertEqual(r_leg["Location"], reverse("adminapp:dashboard"))

        # CRITICAL: Zero phantom CompanyProfile or StudentDetails created for Admin!
        self.assertFalse(CompanyProfile.objects.filter(user=self.admin).exists())
        self.assertFalse(StudentDetails.objects.filter(user=self.admin).exists())

        # Admin visiting AI Market Intelligence must not create StudentDetails either
        r_mi = self.client.get(reverse("ai_engine:market_intelligence"))
        self.assertEqual(r_mi.status_code, 200)
        self.assertFalse(StudentDetails.objects.filter(user=self.admin).exists())

    def test_student_safe_next_redirect_and_logout_invalidation(self):
        # Student tries logging in with ?next=/adminapp/dashboard/ — must NOT bounce to admin, goes straight to Student Dashboard
        login_resp = self.client.post(
            f"{reverse('accountapp:login')}?next=/adminapp/dashboard/",
            {"email": self.student.email, "password": "StudentStrongPassword!123"},
        )
        self.assertRedirects(login_resp, reverse("studentapp:dashboard"))

        # Check cache headers on Student Dashboard
        s_dash = self.client.get(reverse("studentapp:dashboard"))
        self.assertEqual(s_dash.status_code, 200)
        self.assertIn("no-store", s_dash["Cache-Control"])

        # Open redirect blocked (?next=//evil.example)
        self.client.post(reverse("studentapp:logout"))
        evil_resp = self.client.post(
            f"{reverse('accountapp:login')}?next=//evil.example/steal",
            {"email": self.student.email, "password": "StudentStrongPassword!123"},
        )
        self.assertRedirects(evil_resp, reverse("studentapp:dashboard"))

        # Logout invalidates session across all tabs
        self.client.post(reverse("studentapp:logout"))
        self.assertNotIn("_auth_user_id", self.client.session)
        after_stu = self.client.get(reverse("studentapp:my_profile"))
        self.assertEqual(after_stu.status_code, 302)
        self.assertIn("/login/?next=/student/profile/", after_stu["Location"])
        after_adm = self.client.get(reverse("adminapp:dashboard"))
        self.assertEqual(after_adm.status_code, 302)
        self.assertIn("/adminapp/?next=/adminapp/dashboard/", after_adm["Location"])

    def test_csrf_failure_recovery_page(self):
        from django.test import RequestFactory
        from accountapp.views import csrf_failure_view

        req = RequestFactory().post("/company/jobs/post/")
        resp = csrf_failure_view(req, reason="CSRF token missing.")
        self.assertEqual(resp.status_code, 403)
        self.assertIn(b"Session Expired or Invalid Form Token", resp.content)
        self.assertIn("no-cache", resp["Cache-Control"])

    def test_new_tab_homepage_login_signup_never_auto_redirect(self):
        cases = [
            (self.recruiter.email, "CompanyStrongPassword!123", reverse("companyapp:dashboard"), "accountapp:login"),
            (self.admin.email, "AdminStrongPassword!123", reverse("adminapp:dashboard"), "adminapp:login"),
            (self.student.email, "StudentStrongPassword!123", reverse("studentapp:dashboard"), "accountapp:login"),
        ]
        for email, pw, dash_url, login_route in cases:
            self.client.logout()
            # Manual login redirects to role dashboard
            post_data = {"email": email, "password": pw}
            login_resp = self.client.post(reverse(login_route), post_data)
            self.assertRedirects(login_resp, dash_url)

            # Tab 2 opens public homepage / — must return 200 (never redirect to dashboard)
            home = self.client.get("/")
            self.assertEqual(home.status_code, 200)
            self.assertContains(home, "Find Your Dream Job")
            self.assertContains(home, "Featured Companies")

            # Tab 2 opens /login/, /signup/, and /adminapp/ — must return 200 (never auto-redirect)
            self.assertEqual(self.client.get(reverse("accountapp:login")).status_code, 200)
            self.assertEqual(self.client.get(reverse("accountapp:signup")).status_code, 200)
            self.assertEqual(self.client.get(reverse("adminapp:login")).status_code, 200)

            # Return to Tab 1 dashboard — still 200 and session intact!
            tab1 = self.client.get(dash_url)
            self.assertEqual(tab1.status_code, 200)
            self.assertIn("no-store", tab1["Cache-Control"])

        # Confirm /companyapp/ and /studentapp/ aliases route cleanly
        self.assertEqual(self.client.get("/companyapp/")["Location"], "/company/dashboard/")
        self.assertEqual(self.client.get("/studentapp/")["Location"], "/student/dashboard/")


class AdminCompanyCsvImportTests(TestCase):
    """Covers all 12 CSV Import scenarios plus security (RBAC, unusable password, pending status, formula sanitization)."""

    def setUp(self):
        self.admin = User.objects.create_superuser("csv_adm", "csv_adm@intellicareer.in", "AdminPass!123")
        UserProfile.objects.create(user=self.admin, role=UserProfile.ROLE_ADMIN, profile_completed=True)
        self.student = User.objects.create_user("csv_stu", "csv_stu@example.com", "StuPass!123")
        UserProfile.objects.create(user=self.student, role=UserProfile.ROLE_STUDENT, profile_completed=True)

        # Pre-existing company for duplicate detection
        u_ex = User.objects.create_user("csv_ex", "existing@corp.example", "Pass!12345")
        UserProfile.objects.create(user=u_ex, role=UserProfile.ROLE_RECRUITER, profile_completed=True)
        self.existing = CompanyProfile.objects.create(
            user=u_ex,
            company_name="ExistingCorp",
            company_email="existing@corp.example",
            industry="IT Services",
            city="Mumbai",
            is_active=True,
            profile_completed=True,
        )
        CompanyVerificationRecord.objects.create(
            company_profile=self.existing,
            status=CompanyVerificationRecord.STATUS_APPROVED,
        )

    def _csv_file(self, content: str, name: str = "companies.csv"):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return SimpleUploadedFile(name, content.encode("utf-8"), content_type="text/csv")

    def test_non_admin_blocked_and_sample_download(self):
        # Anonymous & student blocked
        self.assertEqual(self.client.get(reverse("adminapp:companies_import_csv")).status_code, 302)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("adminapp:companies_import_csv")).status_code, 302)
        self.assertEqual(self.client.get(reverse("adminapp:companies_sample_csv")).status_code, 302)

        # Admin can open page, sees button on /adminapp/companies/, and downloads sample CSV
        self.client.force_login(self.admin)
        list_page = self.client.get(reverse("adminapp:companies"))
        self.assertContains(list_page, "Import Companies (CSV)")
        self.assertContains(list_page, reverse("adminapp:companies_import_csv"))

        sample = self.client.get(reverse("adminapp:companies_sample_csv"))
        self.assertEqual(sample.status_code, 200)
        self.assertIn("text/csv", sample["Content-Type"])
        self.assertContains(sample, "company_name,email,website,industry,company_type,description,location,city,state,country,company_size,phone,logo")

    def test_invalid_files_empty_missing_columns_and_cancel(self):
        self.client.force_login(self.admin)
        url = reverse("adminapp:companies_import_csv")

        # Incorrect file format
        r_txt = self.client.post(url, {"action": "upload", "csv_file": self._csv_file("hi", "bad.txt")})
        self.assertContains(r_txt, "Only .csv files are accepted")

        # Empty CSV
        r_empty = self.client.post(url, {"action": "upload", "csv_file": self._csv_file("", "empty.csv")})
        self.assertContains(r_empty, "empty")

        # Missing required columns
        r_cols = self.client.post(url, {"action": "upload", "csv_file": self._csv_file("name,city\nFoo,Mumbai\n", "missing.csv")})
        self.assertContains(r_cols, "Missing required CSV column")

        # Upload valid CSV then Cancel -> nothing imported!
        csv_data = "company_name,email,city\nCancelCo,cancel@co.example,Pune\n"
        prev = self.client.post(url, {"action": "upload", "csv_file": self._csv_file(csv_data)})
        self.assertContains(prev, "Validation Preview")
        self.assertFalse(CompanyProfile.objects.filter(company_name="CancelCo").exists())
        self.client.post(url, {"action": "cancel"})
        self.assertFalse(CompanyProfile.objects.filter(company_name="CancelCo").exists())

    def test_preview_import_duplicates_invalid_special_chars_and_formula_safe_errors(self):
        self.client.force_login(self.admin)
        url = reverse("adminapp:companies_import_csv")

        csv_data = (
            "company_name,email,website,industry,company_type,description,location,city,state,country,company_size,phone,logo\n"
            "Tech Solutions,hr@techsol.example,https://techsol.example,IT Services,Private,\"Software, Cloud & AI\",Mumbai,Mumbai,Maharashtra,India,50-100,9876543210,\n"
            "Global Café & Co.,hello@globalcafe.example,https://globalcafe.example,Software Development,Private,Café tech tools,London,London,,United Kingdom,100-500,+44 20 7946 0958,\n"
            "ExistingCorp,new@existing.example,https://existing.example,IT,Private,Duplicate name,Mumbai,Mumbai,Maharashtra,India,11-50,9876543212,\n"
            "Tech Solutions,hr2@techsol.example,https://techsol.example,IT,Private,Duplicate within CSV,Pune,Pune,Maharashtra,India,11-50,9876543213,\n"
            "=cmd|' /C calc'!A0,bad-email,https://bad.example,IT,Private,Invalid email + formula,Delhi,Delhi,Delhi,India,11-50,9876543214,\n"
        )
        prev = self.client.post(url, {"action": "upload", "csv_file": self._csv_file(csv_data)})
        self.assertEqual(prev.status_code, 200)
        self.assertEqual(prev.context["preview_summary"]["total_rows"], 5)
        self.assertEqual(prev.context["preview_summary"]["valid_count"], 2)
        self.assertEqual(prev.context["preview_summary"]["duplicate_count"], 2)
        self.assertEqual(prev.context["preview_summary"]["invalid_count"], 1)
        # Not saved before confirmation!
        self.assertFalse(CompanyProfile.objects.filter(company_name="Tech Solutions").exists())

        # Confirm import
        res = self.client.post(url, {"action": "confirm"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context["import_summary"]["imported_count"], 2)
        self.assertEqual(res.context["import_summary"]["skipped_duplicates"], 2)
        self.assertEqual(res.context["import_summary"]["failed_count"], 1)

        # Verify DB state: unusable password, Pending verification (NOT auto-approved!)
        cp1 = CompanyProfile.objects.get(company_name="Tech Solutions")
        self.assertEqual(cp1.company_size, "51-200")
        self.assertIn("India", cp1.location)
        self.assertFalse(cp1.user.has_usable_password())
        self.assertEqual(cp1.verification_record.status, CompanyVerificationRecord.STATUS_PENDING)

        cp2 = CompanyProfile.objects.get(company_name="Global Café & Co.")
        self.assertIn("United Kingdom", cp2.location)

        # Pending imported companies do NOT appear publicly yet
        pub_before = self.client.get(reverse("accountapp:companies"))
        self.assertNotContains(pub_before, "Tech Solutions")

        # After Admin approves, they appear automatically on /companies/!
        CompanyVerificationRecord.objects.filter(company_profile=cp1).update(status=CompanyVerificationRecord.STATUS_APPROVED)
        pub_after = self.client.get(reverse("accountapp:companies"))
        self.assertContains(pub_after, "Tech Solutions")

        # Error report CSV escapes leading '=' formula injection!
        err_csv = self.client.get(reverse("adminapp:companies_import_errors_csv"))
        self.assertEqual(err_csv.status_code, 200)
        self.assertIn("'=cmd|", err_csv.content.decode("utf-8"))


class AdminEditableSmtpConfigTests(TestCase):
    """Covers editable encrypted Gmail SMTP configuration, validation, test-before-save, history, and RBAC."""

    def setUp(self):
        self.admin = User.objects.create_superuser("smtp_adm", "smtp_adm@intellicareer.in", "AdminPass!123")
        UserProfile.objects.create(user=self.admin, role=UserProfile.ROLE_ADMIN, profile_completed=True)
        self.student = User.objects.create_user("smtp_stu", "smtp_stu@example.com", "StuPass!123")
        UserProfile.objects.create(user=self.student, role=UserProfile.ROLE_STUDENT, profile_completed=True)

    def test_unauthorized_users_blocked(self):
        url = reverse("adminapp:email_settings")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.post(url, {"action": "save_config", "sender_email": "hack@evil.com"}).status_code, 302)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.post(url, {"action": "save_config", "sender_email": "hack@evil.com"}).status_code, 302)

    def test_save_valid_config_encrypted_no_leak_and_failed_save_preserves_old(self):
        from unittest.mock import MagicMock, patch
        from django.conf import settings
        from django.core.cache import cache
        from .email_config_service import decrypt_secret, get_effective_smtp_settings
        from .models import EmailConfiguration, EmailConfigurationHistory

        cache.clear()
        self.client.force_login(self.admin)
        url = reverse("adminapp:email_settings")
        secret_pw_1 = "abcd efgh ijkl mnop"
        secret_pw_2 = "wrong-app-password-99"

        # 1. Valid SMTP save succeeds & encrypts password
        fake_smtp = MagicMock()
        with patch("adminapp.email_config_service.smtplib.SMTP", return_value=fake_smtp):
            resp = self.client.post(
                url,
                {
                    "action": "save_config",
                    "smtp_host": "smtp.gmail.com",
                    "smtp_port": "587",
                    "use_tls": "on",
                    "sender_email": "newalerts@gmail.com",
                    "app_password": secret_pw_1,
                },
                follow=True,
            )
        self.assertContains(resp, "newalerts@gmail.com")
        self.assertNotContains(resp, secret_pw_1)  # NEVER exposed in browser HTML!

        cfg = EmailConfiguration.objects.get(is_active=True)
        self.assertEqual(cfg.sender_email, "newalerts@gmail.com")
        self.assertNotEqual(cfg.encrypted_app_password, secret_pw_1)  # NEVER plaintext in DB!
        self.assertEqual(decrypt_secret(cfg.encrypted_app_password), secret_pw_1)
        self.assertEqual(settings.EMAIL_HOST_USER, "newalerts@gmail.com")
        self.assertEqual(settings.DEFAULT_FROM_EMAIL, "newalerts@gmail.com")

        # History records change WITHOUT password
        hist = EmailConfigurationHistory.objects.first()
        self.assertEqual(hist.new_sender_email, "newalerts@gmail.com")
        self.assertEqual(hist.test_status, "Success")
        self.assertNotIn(secret_pw_1, hist.notes)

        # 2. Incorrect App Password fails and PRESERVES previous active config!
        import smtplib
        bad_smtp = MagicMock()
        bad_smtp.login.side_effect = smtplib.SMTPAuthenticationError(535, b"Bad credentials")
        with patch("adminapp.email_config_service.smtplib.SMTP", return_value=bad_smtp):
            bad_resp = self.client.post(
                url,
                {
                    "action": "save_config",
                    "smtp_host": "smtp.gmail.com",
                    "smtp_port": "587",
                    "use_tls": "on",
                    "sender_email": "broken@gmail.com",
                    "app_password": secret_pw_2,
                },
            )
        self.assertContains(bad_resp, "Previous active configuration was preserved")
        self.assertNotContains(bad_resp, secret_pw_2)
        eff = get_effective_smtp_settings()
        self.assertEqual(eff["sender_email"], "newalerts@gmail.com")
        self.assertEqual(eff["password"], secret_pw_1)

        # 3. Changing sender email with BLANK password is rejected cleanly
        blank_resp = self.client.post(
            url,
            {
                "action": "save_config",
                "smtp_host": "smtp.gmail.com",
                "smtp_port": "587",
                "use_tls": "on",
                "sender_email": "another@gmail.com",
                "app_password": "",
            },
        )
        self.assertContains(blank_resp, "Please enter the Gmail App Password")

        # 4. Separate Test SMTP Connection (active config) & Send Test Email
        with patch("adminapp.email_config_service.smtplib.SMTP", return_value=fake_smtp):
            tc = self.client.post(url, {"action": "test_connection"}, follow=True)
            self.assertContains(tc, "authentication succeeded")

        fake_conn = MagicMock()
        with patch("django.core.mail.get_connection", return_value=fake_conn), patch(
            "django.core.mail.EmailMultiAlternatives.send", return_value=1
        ):
            te = self.client.post(
                url,
                {
                    "action": "send_test",
                    "recipient_email": "qa@example.com",
                    "test_subject": "IntelliCareer SMTP Configuration Test",
                    "test_message": "Your IntelliCareer Gmail SMTP configuration is working successfully.",
                },
                follow=True,
            )
        self.assertContains(te, "qa@example.com")
        self.assertNotContains(te, secret_pw_1)



