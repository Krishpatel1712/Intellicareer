"""URL routing for IntelliCareer Student Dashboard & IntelliTalent AI REST API."""

from django.urls import include, path
from django.views.generic import RedirectView

from . import ai_views, views

app_name = "studentapp"

urlpatterns = [
    # Core Student Dashboard Pages
    path("", RedirectView.as_view(pattern_name="studentapp:dashboard", permanent=False), name="root"),
    path("dashboard/", views.dashboard_view, name="dashboard"),
    path("profile/", views.my_profile_view, name="my_profile"),
    path("jobs/", views.find_jobs_view, name="find_jobs"),
    path("jobs/<slug:slug>/", views.opportunity_detail_view, {"opp_type": "job"}, name="job_detail"),
    path("internships/", views.find_internships_view, name="find_internships"),
    path("internships/<slug:slug>/", views.opportunity_detail_view, {"opp_type": "internship"}, name="internship_detail"),
    path("opportunities/<slug:slug>/apply/", views.apply_opportunity_view, name="apply_opportunity"),
    path("opportunities/<slug:slug>/save/", views.toggle_saved_view, name="toggle_saved"),
    path("applications/", views.my_applications_view, name="my_applications"),
    path("applications/<int:pk>/withdraw/", views.withdraw_application_view, name="withdraw_application"),
    path("saved-jobs/", views.saved_jobs_view, name="saved_jobs"),
    path("resume-builder/", views.resume_builder_view, name="resume_builder"),
    path("resume-builder/download-pdf/", views.resume_download_pdf_view, name="resume_download_pdf"),
    path("career-guidance/", views.career_guidance_view, name="career_guidance"),
    path("skill-assessment/", views.skill_assessment_view, name="skill_assessment"),
    path("skill-assessment/<slug:slug>/", views.take_assessment_view, name="take_assessment"),
    path("notifications/", views.notifications_view, name="notifications"),
    path("notifications/<int:pk>/read/", views.notification_mark_read_view, name="notification_mark_read"),
    path("notifications/read-all/", views.notifications_mark_all_read_view, name="notifications_mark_all_read"),
    path("settings/", views.settings_view, name="settings"),
    path("logout/", views.student_logout_view, name="logout"),

    # IntelliTalent AI Module Pages (same Student Dashboard theme)
    path("ai-resume/", ai_views.ai_resume_analyzer_view, name="ai_resume"),
    path("ai-recommendations/", ai_views.ai_recommendations_view, name="ai_recommendations"),
    path("job-insights/", ai_views.job_insights_view, name="job_insights"),
    path("mock-interview/", ai_views.mock_interview_view, name="mock_interview"),
    path("mock-interview/<int:session_id>/", ai_views.mock_interview_session_view, name="mock_interview_session"),
    path("certificates/", ai_views.certificate_verification_view, name="certificates"),

    # Django REST Framework + JWT API
    path("api/", include("studentapp.api_urls")),
]
