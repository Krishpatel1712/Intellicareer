"""End-to-end tests covering all 15 IntelliCareer upgrade modules."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from accountapp.models import Application, JobCategory, Opportunity, UserProfile
from companyapp.management.commands.create_demo_companies import DEMO_COMPANIES
from companyapp.models import CompanyNotification, CompanyProfile, DirectMessage
from studentapp.models import (
    Course,
    CourseEnrollment,
    CourseNote,
    CourseQuiz,
    CourseQuizResult,
    CourseVideo,
    Lesson,
    LessonProgress,
    Notification,
    StudentDetails,
    UploadedResume,
)

User = get_user_model()


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_ASYNC=False,
)
class IntelliCareerFullUpgradeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_categories")
        call_command("create_demo_companies")
        call_command("create_demo_companies")  # idempotency check
        call_command("seed_courses")
        call_command("seed_courses")  # idempotency check

        cls.admin = User.objects.create_superuser("test_adm", "adm@intellicareer.test", "AdminStrong!123")
        UserProfile.objects.create(user=cls.admin, role=UserProfile.ROLE_ADMIN, profile_completed=True)

        cls.student = User.objects.create_user(
            "test_stu", "stu@intellicareer.test", "StudentPass!123", first_name="Aarav", last_name="Patel"
        )
        UserProfile.objects.create(
            user=cls.student,
            role=UserProfile.ROLE_STUDENT,
            phone="9876543210",
            college="GTU",
            degree="B.Tech",
            skills="Python, Django, SQL",
            profile_completed=True,
        )
        StudentDetails.objects.create(user=cls.student, city="Ahmedabad", state="Gujarat")

    def test_01_all_10_demo_companies_created_and_can_login(self):
        self.assertEqual(CompanyProfile.objects.count(), 10)
        self.assertEqual(CompanyProfile.objects.filter(company_type="Job Company").count(), 5)
        self.assertEqual(CompanyProfile.objects.filter(company_type="Internship Company").count(), 5)
        self.assertEqual(Opportunity.objects.filter(opportunity_type=Opportunity.TYPE_JOB).count(), 5)
        self.assertEqual(Opportunity.objects.filter(opportunity_type=Opportunity.TYPE_INTERNSHIP).count(), 5)

        for entry in DEMO_COMPANIES:
            c = Client()
            resp = c.post(
                reverse("accountapp:login"),
                {"email": entry["email"], "password": entry["password"]},
            )
            self.assertEqual(resp.status_code, 302, f"Login failed for {entry['email']}")
            self.assertIn(reverse("companyapp:dashboard"), resp["Location"])
            dash = c.get(reverse("companyapp:dashboard"))
            self.assertEqual(dash.status_code, 200)
            self.assertContains(dash, entry["company_name"])
            self.assertContains(dash, "Unread Messages")

    def test_02_company_isolation_and_dashboard_stats(self):
        u_a = User.objects.get(email="hr@technova.demo")
        u_b = User.objects.get(email="hr@codecraft.demo")
        job_b = Opportunity.objects.get(posted_by=u_b, opportunity_type=Opportunity.TYPE_JOB)

        self.client.force_login(u_a)
        # Company A cannot edit or delete Company B's job
        self.assertEqual(self.client.get(reverse("companyapp:edit_job", args=[job_b.slug])).status_code, 404)
        self.assertEqual(self.client.post(reverse("companyapp:delete_job", args=[job_b.slug])).status_code, 404)

    def test_03_student_profile_experience_and_resume_upload(self):
        self.client.force_login(self.student)
        pdf = SimpleUploadedFile("aarav_cv.pdf", b"%PDF-1.4 dummy", content_type="application/pdf")
        resp = self.client.post(
            reverse("studentapp:my_profile"),
            {
                "full_name": "Aarav Patel",
                "phone": "9876543210",
                "city": "Ahmedabad",
                "state": "Gujarat",
                "college": "GTU",
                "degree": "B.Tech",
                "branch": "Computer Engineering",
                "passing_year": "2026",
                "cgpa": "8.7",
                "skills": "Python, Django, MySQL",
                "experience_summary": "3 months Python Django Internship",
                "resume_file": pdf,
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Profile updated successfully")
        sd = StudentDetails.objects.get(user=self.student)
        self.assertEqual(sd.experience_summary, "3 months Python Django Internship")
        self.assertTrue(UploadedResume.objects.filter(user=self.student, is_current=True).exists())

    def test_04_advanced_job_and_internship_search(self):
        self.client.force_login(self.student)
        rj = self.client.get(
            reverse("studentapp:find_jobs"),
            {"q": "Django", "skills": "Python", "location": "Ahmedabad", "work_mode": "Hybrid", "salary": "4"},
        )
        self.assertEqual(rj.status_code, 200)
        job_titles = [j.title for j in rj.context["jobs"]]
        self.assertIn("Python Django Developer", job_titles)
        self.assertNotIn("Java Backend Engineer", job_titles)

        ri = self.client.get(
            reverse("studentapp:find_internships"),
            {"skills": "HTML", "duration": "6", "work_mode": "Remote", "stipend": "12,000"},
        )
        self.assertEqual(ri.status_code, 200)
        intern_titles = [i.title for i in ri.context["internships"]]
        self.assertIn("Web Development Intern", intern_titles)
        self.assertNotIn("Mobile App Development Intern", intern_titles)

    def test_05_apply_duplicate_prevention_notifications_and_messaging(self):
        self.client.force_login(self.student)
        job = Opportunity.objects.get(title="Python Django Developer")
        intern = Opportunity.objects.get(title="Python Django Intern")

        # Apply for job & internship
        r1 = self.client.post(reverse("studentapp:apply_opportunity", args=[job.slug]), {"note": "Ready to join!"}, follow=True)
        self.assertContains(r1, "Your application has been submitted successfully through IntelliCareer.")
        # Duplicate apply blocked
        r_dup = self.client.post(reverse("studentapp:apply_opportunity", args=[job.slug]), {"note": "Again"}, follow=True)
        self.assertContains(r_dup, "already applied")
        self.assertEqual(Application.objects.filter(opportunity=job, applicant=self.student).count(), 1)

        app_obj = Application.objects.get(opportunity=job, applicant=self.student)
        self.assertEqual(app_obj.status, Application.STATUS_PENDING)

        # Apply for internship too
        self.client.post(reverse("studentapp:apply_opportunity", args=[intern.slug]), {"note": "Excited!"}, follow=True)
        self.assertEqual(Application.objects.filter(applicant=self.student).count(), 2)

        # TechNova received notification
        technova = User.objects.get(email="hr@technova.demo")
        self.assertTrue(CompanyNotification.objects.filter(company=technova, title__icontains=job.title).exists())

        # CodeCraft (other company) CANNOT view TechNova's application!
        codecraft = User.objects.get(email="hr@codecraft.demo")
        self.client.force_login(codecraft)
        self.assertEqual(self.client.get(reverse("companyapp:application_detail", args=[app_obj.id])).status_code, 404)

        # TechNova updates status to Shortlisted & sends direct message to student
        self.client.force_login(technova)
        self.client.post(reverse("companyapp:update_application_status", args=[app_obj.id]), {"status": "Shortlisted"})
        app_obj.refresh_from_db()
        self.assertEqual(app_obj.status, "Shortlisted")

        self.client.post(
            reverse("companyapp:send_direct_message", args=[self.student.id]),
            {"application_id": app_obj.id, "subject": "Interview Invite", "body": "Please confirm your availability."},
        )
        self.assertEqual(DirectMessage.objects.filter(sender=technova, recipient=self.student, is_read=False).count(), 1)
        self.assertTrue(Notification.objects.filter(user=self.student, title__icontains="TechNova Solutions").exists())

        # Student sees unread message, opens thread (marks read), and replies
        self.client.force_login(self.student)
        inbox = self.client.get(f"{reverse('studentapp:messages')}?with={technova.id}")
        self.assertEqual(inbox.status_code, 200)
        self.assertContains(inbox, "Please confirm your availability.")
        self.assertEqual(DirectMessage.objects.filter(sender=technova, recipient=self.student, is_read=False).count(), 0)

        self.client.post(
            reverse("studentapp:messages"),
            {"recipient_id": technova.id, "subject": "Re: Interview Invite", "body": "I am available tomorrow at 11 AM."},
        )
        self.assertEqual(DirectMessage.objects.filter(sender=self.student, recipient=technova, is_read=False).count(), 1)

        # TechNova sees unread count = 1 on dashboard and reads reply
        self.client.force_login(technova)
        co_dash = self.client.get(reverse("companyapp:dashboard"))
        self.assertEqual(co_dash.context["unread_messages_count"], 1)
        co_inbox = self.client.get(f"{reverse('companyapp:messages')}?with={self.student.id}")
        self.assertContains(co_inbox, "I am available tomorrow at 11 AM.")
        self.assertEqual(DirectMessage.objects.filter(sender=self.student, recipient=technova, is_read=False).count(), 0)

    def test_06_courses_videos_protected_pdf_notes_progress_and_quiz(self):
        self.assertEqual(Course.objects.count(), 8)
        self.assertEqual(Lesson.objects.count(), 24)
        self.assertEqual(CourseVideo.objects.count(), 24)
        self.assertEqual(CourseNote.objects.count(), 24)
        self.assertEqual(CourseQuiz.objects.count(), 8)

        course = Course.objects.get(slug="python-django")
        lessons = list(course.lessons.order_by("order"))
        note = lessons[0].notes.first()
        quiz = course.quizzes.first()

        # Public Services page lists all 8 courses
        pub = self.client.get(reverse("accountapp:career_guidance"))
        self.assertEqual(pub.status_code, 200)
        self.assertContains(pub, "Python Django")
        self.assertContains(pub, "Git and GitHub")

        # Anonymous user blocked from protected PDF notes
        self.assertEqual(self.client.get(note.pdf_file.url).status_code, 403)

        self.client.force_login(self.student)
        # Unenrolled student blocked from protected PDF notes
        self.assertEqual(self.client.get(note.pdf_file.url).status_code, 403)

        # Enroll in course
        self.client.post(reverse("studentapp:course_enroll", args=[course.slug]))
        self.assertTrue(CourseEnrollment.objects.filter(student=self.student, course=course).exists())

        # Enrolled student can download PDF notes & watch video lecture (safe youtube-nocookie embed)
        pdf_resp = self.client.get(note.pdf_file.url)
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp["Content-Type"], "application/pdf")

        watch = self.client.get(reverse("studentapp:lesson_watch", args=[course.slug, lessons[0].id]))
        self.assertEqual(watch.status_code, 200)
        self.assertContains(watch, "youtube-nocookie.com/embed/")

        # Complete all 3 lessons -> 100% progress + enrollment.completed_at set
        for l in lessons:
            self.client.post(reverse("studentapp:lesson_complete", args=[course.slug, l.id]))
        self.assertEqual(course.completion_for_user(self.student)["pct"], 100)
        enr = CourseEnrollment.objects.get(student=self.student, course=course)
        self.assertIsNotNone(enr.completed_at)
        self.assertEqual(LessonProgress.objects.filter(student=self.student, lesson__course=course, is_completed=True).count(), 3)

        # Take quiz with all correct answers -> 100% Passed
        payload = {f"q_{q.id}": q.correct_option for q in quiz.questions.all()}
        qr = self.client.post(reverse("studentapp:course_quiz", args=[course.slug, quiz.id]), payload)
        self.assertEqual(qr.status_code, 200)
        self.assertContains(qr, "Passed")
        saved = CourseQuizResult.objects.get(student=self.student, quiz=quiz)
        self.assertEqual(float(saved.percentage), 100.0)
        self.assertTrue(saved.passed)

    def test_07_admin_management_and_rbac(self):
        # Student & company blocked from admin learning/messages/categories
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("adminapp:courses")).status_code, 302)
        self.assertEqual(self.client.get(reverse("adminapp:messages")).status_code, 302)
        self.assertEqual(self.client.get(reverse("adminapp:categories")).status_code, 302)

        # Admin can manage courses, categories, and messages
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("adminapp:courses")), "Python Django")
        self.assertEqual(self.client.get(reverse("adminapp:messages")).status_code, 200)
        self.assertContains(self.client.get(reverse("adminapp:categories")), "Python Development")

        self.client.post(
            reverse("adminapp:courses"),
            {
                "action": "create",
                "title": "System Design Basics",
                "level": "Intermediate",
                "duration": "3 Weeks",
                "instructor": "Admin Mentor",
                "description": "Learn scalable architecture patterns.",
            },
        )
        new_c = Course.objects.get(title="System Design Basics")
        self.assertEqual(self.client.get(reverse("adminapp:course_manage", args=[new_c.id])).status_code, 200)
        self.assertTrue(JobCategory.objects.exists())

    def test_08_homepage_dual_actions_student_companies_and_app_filters(self):
        # Homepage shows all 5 live jobs + all 5 live internships with Visit Company Website & IntelliCareer Apply Now
        home = self.client.get(reverse("accountapp:home"))
        self.assertEqual(home.status_code, 200)
        self.assertEqual(home.context["live_jobs_count"], 5)
        self.assertEqual(home.context["live_internships_count"], 5)
        self.assertContains(home, "Visit Company Website")
        self.assertContains(home, "Apply Now")
        self.assertContains(home, "https://technova.demo")
        self.assertContains(home, "https://skillbridge.demo")

        # Student dashboard shows separate Companies Hiring for Jobs & Companies Offering Internships
        self.client.force_login(self.student)
        dash = self.client.get(reverse("studentapp:dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, "Companies Hiring for Jobs")
        self.assertContains(dash, "Companies Offering Internships")
        self.assertContains(dash, "TechNova Solutions")
        self.assertContains(dash, "SkillBridge Technologies")

        # Apply through IntelliCareer & verify exact success message + My Applications filters
        job = Opportunity.objects.get(title="Python Django Developer")
        r_app = self.client.post(reverse("studentapp:apply_opportunity", args=[job.slug]), {"note": "Applying"}, follow=True)
        self.assertContains(r_app, "Your application has been submitted successfully through IntelliCareer.")

        from datetime import date
        f_ok = self.client.get(
            reverse("studentapp:my_applications"),
            {"company": "TechNova", "type": "job", "status": "Pending", "date": date.today().isoformat()},
        )
        self.assertContains(f_ok, "Python Django Developer")
        f_miss = self.client.get(
            reverse("studentapp:my_applications"),
            {"company": "SkillBridge", "type": "job", "status": "Pending"},
        )
        self.assertContains(f_miss, "No applications found")

    def test_09_database_history_activity_log_and_admin_db_views(self):
        from accountapp.models import ActivityLog, LoginHistory
        from companyapp.models import CompanyJoinHistory

        call_command("sync_database_history")
        call_command("sync_database_history")  # idempotent check

        # All 10 demo companies recorded in CompanyJoinHistory with zero duplicates
        self.assertEqual(CompanyJoinHistory.objects.count(), 10)
        self.assertEqual(CompanyJoinHistory.objects.filter(company_name="TechNova Solutions").count(), 1)

        # Password hashes use PBKDF2, never plaintext
        for u in User.objects.all():
            self.assertTrue(u.password.startswith("pbkdf2_sha256$"), f"Non-hashed password for {u.username}")

        # Log in as student -> LoginHistory has role=student + ActivityLog records Student Login
        self.client.post(reverse("accountapp:login"), {"email": "stu@intellicareer.test", "password": "StudentPass!123"})
        self.assertTrue(LoginHistory.objects.filter(user=self.student, user_role="student", status="Success").exists())
        self.assertTrue(ActivityLog.objects.filter(user=self.student, activity_type="Student Login").exists())

        # Student blocked from Admin DB management views
        self.assertEqual(self.client.get(reverse("adminapp:company_joins")).status_code, 302)
        self.assertEqual(self.client.get(reverse("adminapp:login_history")).status_code, 302)
        self.assertEqual(self.client.get(reverse("adminapp:platform_activity")).status_code, 302)

        # Admin sees all 3 DB management pages & live KPI counts
        self.client.force_login(self.admin)
        cj = self.client.get(reverse("adminapp:company_joins"))
        self.assertEqual(cj.status_code, 200)
        self.assertContains(cj, "TechNova Solutions")
        self.assertEqual(cj.context["kpi_companies"], 10)
        self.assertEqual(cj.context["kpi_job_companies"], 5)
        self.assertEqual(cj.context["kpi_internship_companies"], 5)
        self.assertEqual(cj.context["kpi_courses"], 8)

        lh = self.client.get(reverse("adminapp:login_history"), {"role": "student"})
        self.assertEqual(lh.status_code, 200)
        self.assertContains(lh, "stu@intellicareer.test")

        pa = self.client.get(reverse("adminapp:platform_activity"), {"activity_type": "Student Login"})
        self.assertEqual(pa.status_code, 200)
        self.assertContains(pa, "Student Login")

    def test_10_all_11_skill_learning_pages_notes_and_admin_skills(self):
        from studentapp.models import LearningResource, LearningSkill

        call_command("seed_skills")
        call_command("seed_skills")  # idempotent check
        self.assertEqual(LearningSkill.objects.count(), 11)
        self.assertGreaterEqual(LearningResource.objects.count(), 25)

        expected_slugs = [
            "python", "django", "html", "css", "javascript",
            "react", "mysql", "bootstrap", "rest-api", "git-github", "web-development",
        ]
        # Service Page lists all 11 clickable skill links
        svc = self.client.get(reverse("accountapp:career_guidance"))
        self.assertEqual(svc.status_code, 200)
        for slug in expected_slugs:
            self.assertContains(svc, reverse("accountapp:skill_detail", args=[slug]))

        # Every skill page opens cleanly with videos, thumbnails, notes, links, and practice section
        from django.utils.html import escape
        for slug in expected_slugs:
            sk = LearningSkill.objects.get(slug=slug)
            resp = self.client.get(reverse("accountapp:skill_detail", args=[slug]))
            self.assertEqual(resp.status_code, 200, f"Skill page failed for {slug}")
            self.assertContains(resp, f"Learn {escape(sk.name)}")
            self.assertContains(resp, "youtube-nocookie.com/embed/")
            self.assertContains(resp, "i.ytimg.com/vi/")
            self.assertContains(resp, "Read Notes")
            self.assertContains(resp, "Useful Learning Links")
            self.assertContains(resp, "Coding Questions")
            self.assertGreaterEqual(len(resp.context["resources"]), 2)

        # Read Notes inline viewer shows rich explanations + interview Qs
        py_note = CourseNote.objects.filter(course__skill__slug="python").first()
        self.assertIsNotNone(py_note)
        nr = self.client.get(reverse("accountapp:note_reader", args=[py_note.id]))
        self.assertEqual(nr.status_code, 200)
        self.assertContains(nr, "SYNTAX &amp; CODE EXAMPLE")
        self.assertContains(nr, "INTERVIEW QUESTIONS")

        # Admin Skills Hub RBAC
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("adminapp:skills")).status_code, 302)
        self.client.force_login(self.admin)
        adm_sk = self.client.get(reverse("adminapp:skills"))
        self.assertEqual(adm_sk.status_code, 200)
        self.assertContains(adm_sk, "Python")
        self.assertContains(adm_sk, "Django")
