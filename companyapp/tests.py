"""Tests for WebRTC video interviews, signaling, student responses, notifications, and analytics."""

import json
from datetime import date, time, timedelta

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from accountapp.models import ActivityLog, Opportunity, UserProfile
from adminapp.models import CompanyVerificationRecord
from companyapp.models import CompanyNotification, CompanyProfile, Interview, InterviewSignal
from studentapp.models import Notification as StudentNotification


class VideoInterviewAndAnalyticsTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin_iv",
            email="admin_iv@intellicareer.in",
            password="AdminPassword!123",
        )
        UserProfile.objects.create(user=self.admin, role=UserProfile.ROLE_ADMIN, profile_completed=True)

        self.company_user = User.objects.create_user(
            username="co_iv",
            email="hr@coiv.com",
            password="CompanyPassword!123",
            first_name="HR",
            last_name="Team",
        )
        UserProfile.objects.create(
            user=self.company_user,
            role=UserProfile.ROLE_RECRUITER,
            company_name="CoIV Tech",
            profile_completed=True,
        )
        self.company = CompanyProfile.objects.create(
            user=self.company_user,
            company_name="CoIV Tech",
            company_email="hr@coiv.com",
            industry="Software",
            city="Bengaluru",
            state="Karnataka",
            profile_completed=True,
            is_active=True,
        )
        CompanyVerificationRecord.objects.create(
            company_profile=self.company,
            status=CompanyVerificationRecord.STATUS_PENDING,
        )

        self.student = User.objects.create_user(
            username="stu_iv",
            email="stu_iv@example.com",
            password="StudentPassword!123",
            first_name="Meera",
            last_name="Joshi",
        )
        UserProfile.objects.create(
            user=self.student,
            role=UserProfile.ROLE_STUDENT,
            skills="Python, Django",
            profile_completed=True,
        )

        self.other_student = User.objects.create_user(
            username="other_iv",
            email="other_iv@example.com",
            password="StudentPassword!123",
        )
        UserProfile.objects.create(
            user=self.other_student,
            role=UserProfile.ROLE_STUDENT,
            profile_completed=True,
        )

        self.opp = Opportunity.objects.create(
            opportunity_type=Opportunity.TYPE_JOB,
            title="Backend Developer",
            company="CoIV Tech",
            posted_by=self.company_user,
            company_profile=self.company,
            location="Bengaluru",
            skills="Python, Django, MySQL",
            description="Backend role",
            is_active=True,
            listing_status=Opportunity.STATUS_ACTIVE,
        )

        self.iv = Interview.objects.create(
            company=self.company_user,
            student=self.student,
            opportunity=self.opp,
            interview_date=date.today() + timedelta(days=2),
            interview_time=time(14, 30),
            mode=Interview.MODE_ONLINE,
            status=Interview.STATUS_SCHEDULED,
        )

    def test_company_approval_creates_deduplicated_student_notifications(self):
        c = Client()
        c.force_login(self.admin)
        url = reverse("adminapp:companies")

        # First approval notifies both active students once each
        resp = c.post(url, {"company_id": self.company.id, "status": "Approved", "notes": "Verified"})
        self.assertEqual(resp.status_code, 302)
        title = f"New Company Joined: {self.company.company_name}"
        self.assertEqual(StudentNotification.objects.filter(title=title).count(), 2)

        # Re-saving Approved must NOT duplicate notifications
        c.post(url, {"company_id": self.company.id, "status": "Approved", "notes": "Re-saved"})
        self.assertEqual(StudentNotification.objects.filter(title=title).count(), 2)

    def test_schedule_online_interview_autogenerates_room_link(self):
        c = Client()
        c.force_login(self.company_user)
        resp = c.post(
            reverse("companyapp:schedule_interview"),
            {
                "student": self.student.id,
                "opportunity": self.opp.id,
                "interview_date": (date.today() + timedelta(days=3)).isoformat(),
                "interview_time": "10:00",
                "mode": Interview.MODE_ONLINE,
                "meeting_link": "",
                "location": "",
                "notes": "Technical round",
                "status": Interview.STATUS_SCHEDULED,
            },
        )
        self.assertEqual(resp.status_code, 302)
        created = Interview.objects.exclude(pk=self.iv.pk).get()
        self.assertTrue(created.room_token)
        self.assertIn(created.room_token, created.meeting_link)
        notif = StudentNotification.objects.filter(user=self.student, title__icontains=self.opp.title).first()
        self.assertIsNotNone(notif)
        self.assertIn(created.room_token, notif.link_url)

    def test_video_room_rbac_and_signaling(self):
        room_url = reverse("companyapp:video_room", args=[self.iv.room_token])
        send_url = reverse("companyapp:video_signal_send", args=[self.iv.room_token])
        poll_url = reverse("companyapp:video_signal_poll", args=[self.iv.room_token])

        # Anonymous redirects to login
        anon = Client()
        self.assertEqual(anon.get(room_url).status_code, 302)

        # Unrelated student forbidden on room, send, poll
        other = Client()
        other.force_login(self.other_student)
        self.assertEqual(other.get(room_url).status_code, 403)
        self.assertEqual(
            other.post(send_url, data=json.dumps({"signal_type": "offer", "payload": {}}), content_type="application/json").status_code,
            403,
        )
        self.assertEqual(other.get(poll_url).status_code, 403)

        # Admin gets observer view
        admin_c = Client()
        admin_c.force_login(self.admin)
        admin_resp = admin_c.get(room_url)
        self.assertEqual(admin_resp.status_code, 200)
        self.assertContains(admin_resp, "Admin Observer Mode")

        # Two separate sessions: company and student exchange SDP offer/answer/ICE
        co_c = Client()
        co_c.force_login(self.company_user)
        stu_c = Client()
        stu_c.force_login(self.student)

        self.assertEqual(co_c.get(room_url).status_code, 200)
        self.assertEqual(stu_c.get(room_url).status_code, 200)

        # Invalid signal_type rejected
        bad = co_c.post(send_url, data=json.dumps({"signal_type": "hack", "payload": {}}), content_type="application/json")
        self.assertEqual(bad.status_code, 400)

        # Company sends offer
        s1 = co_c.post(
            send_url,
            data=json.dumps({"signal_type": "offer", "payload": {"type": "offer", "sdp": "v=0-offer"}}),
            content_type="application/json",
        )
        self.assertEqual(s1.status_code, 200)
        offer_id = s1.json()["id"]

        # Company does NOT receive its own offer
        self.assertEqual(co_c.get(poll_url).json()["signals"], [])

        # Student receives offer
        stu_poll = stu_c.get(poll_url).json()
        self.assertEqual(len(stu_poll["signals"]), 1)
        self.assertEqual(stu_poll["signals"][0]["signal_type"], "offer")
        self.assertEqual(stu_poll["signals"][0]["id"], offer_id)

        # Student sends answer & company polls
        s2 = stu_c.post(
            send_url,
            data=json.dumps({"signal_type": "answer", "payload": {"type": "answer", "sdp": "v=0-answer"}}),
            content_type="application/json",
        )
        self.assertEqual(s2.status_code, 200)
        co_poll = co_c.get(f"{poll_url}?after={offer_id}").json()
        self.assertEqual(len(co_poll["signals"]), 1)
        self.assertEqual(co_poll["signals"][0]["signal_type"], "answer")
        self.assertEqual(InterviewSignal.objects.filter(interview=self.iv).count(), 2)

    def test_student_interview_accept_decline(self):
        url = reverse("studentapp:interview_respond", args=[self.iv.pk])

        # Unrelated student cannot respond
        other = Client()
        other.force_login(self.other_student)
        self.assertEqual(other.post(url, {"response": "Accepted"}).status_code, 404)

        # Invited student accepts
        stu_c = Client()
        stu_c.force_login(self.student)
        resp = stu_c.post(url, {"response": "Accepted"})
        self.assertEqual(resp.status_code, 302)
        self.iv.refresh_from_db()
        self.assertEqual(self.iv.student_response, "Accepted")
        self.assertTrue(CompanyNotification.objects.filter(company=self.company_user, title__icontains="Accepted").exists())
        self.assertTrue(ActivityLog.objects.filter(user=self.student, activity_type="Interview Accepted").exists())

        # Student dashboard renders Upcoming Interviews & Join Video Room
        dash = stu_c.get(reverse("studentapp:dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, "Upcoming Interviews")
        self.assertContains(dash, "Join Video Room")

    def test_admin_interviews_and_analytics_ranges(self):
        c = Client()
        c.force_login(self.admin)

        iv_resp = c.get(reverse("adminapp:interviews"), {"q": "Backend", "status": "Scheduled", "mode": "Online"})
        self.assertEqual(iv_resp.status_code, 200)
        self.assertContains(iv_resp, "Backend Developer")
        self.assertContains(iv_resp, "Observe")

        # All 5 date ranges return 200 and embed valid chart JSON
        analytics_url = reverse("adminapp:analytics")
        today = date.today()
        params_list = [
            {"range": "today"},
            {"range": "7d"},
            {"range": "30d"},
            {"range": "90d"},
            {"range": "custom", "start": (today - timedelta(days=10)).isoformat(), "end": today.isoformat(), "group": "weekly"},
        ]
        for params in params_list:
            resp = c.get(analytics_url, params)
            self.assertEqual(resp.status_code, 200, f"Failed for {params}")
            self.assertContains(resp, "analyticsChartData")
            self.assertContains(resp, "Job Market Insights")
