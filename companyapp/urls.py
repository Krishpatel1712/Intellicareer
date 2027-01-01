"""URL routing for IntelliCareer Company / Recruiter Dashboard (companyapp)."""

from django.urls import include, path
from django.views.generic import RedirectView

from . import ai_views, interview_views, messaging_views, views

app_name = "companyapp"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="companyapp:dashboard", permanent=False), name="root"),
    path("dashboard/", views.dashboard_view, name="dashboard"),
    path("profile/", views.company_profile_view, name="company_profile"),
    path("profile/edit/", views.edit_company_profile_view, name="edit_company_profile"),

    # Jobs CRUD & Management
    path("jobs/post/", views.post_job_view, name="post_job"),
    path("jobs/", views.manage_jobs_view, name="manage_jobs"),
    path("jobs/<slug:slug>/edit/", views.edit_job_view, name="edit_job"),
    path("jobs/<slug:slug>/status/", views.update_listing_status_view, name="update_job_status"),
    path("jobs/<slug:slug>/delete/", views.delete_listing_view, name="delete_job"),

    # Internships CRUD & Management
    path("internships/post/", views.post_internship_view, name="post_internship"),
    path("internships/", views.manage_internships_view, name="manage_internships"),
    path("internships/<slug:slug>/edit/", views.edit_internship_view, name="edit_internship"),
    path("internships/<slug:slug>/status/", views.update_listing_status_view, name="update_internship_status"),
    path("internships/<slug:slug>/delete/", views.delete_listing_view, name="delete_internship"),

    # Shared Opportunity Detail View for Company
    path("listings/<slug:slug>/", views.listing_detail_view, name="listing_detail"),

    # Applications & Applicants
    path("applications/", views.applications_view, name="applications"),
    path("applications/<int:pk>/", views.application_detail_view, name="application_detail"),
    path("applications/<int:pk>/status/", views.update_application_status_view, name="update_application_status"),

    # Find Candidates & Resume Download
    path("candidates/", views.find_candidates_view, name="find_candidates"),
    path("candidates/<int:user_id>/", views.candidate_detail_view, name="candidate_detail"),
    path("candidates/<int:user_id>/resume.pdf", views.download_candidate_resume_view, name="download_candidate_resume"),

    # Interview Management
    path("interviews/", views.interviews_view, name="interviews"),
    path("interviews/schedule/", views.schedule_interview_view, name="schedule_interview"),
    path("interviews/<int:pk>/edit/", views.edit_interview_view, name="edit_interview"),
    path("interviews/<int:pk>/status/", views.update_interview_status_view, name="update_interview_status"),
    path("interviews/<int:pk>/cancel/", views.cancel_interview_view, name="cancel_interview"),
    path("interviews/room/<str:token>/", interview_views.video_interview_room_view, name="video_room"),
    path("interviews/room/<str:token>/signal/send/", interview_views.interview_signal_send_view, name="video_signal_send"),
    path("interviews/room/<str:token>/signal/poll/", interview_views.interview_signal_poll_view, name="video_signal_poll"),

    # Reports, Notifications, Settings & Logout
    path("reports/", views.reports_view, name="reports"),
    path("notifications/", views.notifications_view, name="notifications"),
    path("notifications/<int:pk>/read/", views.notification_mark_read_view, name="notification_mark_read"),
    path("notifications/read-all/", views.notifications_mark_all_read_view, name="notifications_mark_all_read"),
    path("settings/", views.settings_view, name="settings"),
    path("logout/", views.company_logout_view, name="logout"),

    # IntelliTalent AI Recruiter Modules
    path("screening/", ai_views.ai_screening_view, name="ai_screening"),
    path("aptitude-tests/", ai_views.aptitude_tests_view, name="aptitude_tests"),
    path("interviews/<int:pk>/feedback/", ai_views.interview_feedback_view, name="interview_feedback"),
    path("communications/", ai_views.communications_view, name="communications"),
    path("messages/", messaging_views.company_messages_view, name="messages"),
    path("messages/send/<int:user_id>/", messaging_views.send_direct_message_view, name="send_direct_message"),
    path("candidates/<int:user_id>/notes/add/", ai_views.add_recruiter_note_view, name="add_recruiter_note"),

    # Django REST Framework + JWT API
    path("api/", include("companyapp.api_urls")),
]
