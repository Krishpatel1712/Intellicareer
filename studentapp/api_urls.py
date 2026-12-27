"""DRF REST API URL routes mounted at /student/api/."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from . import api_views

router = DefaultRouter()
router.register("skills", api_views.SkillViewSet, basename="api-skill")
router.register("education", api_views.EducationViewSet, basename="api-education")
router.register("experience", api_views.ExperienceViewSet, basename="api-experience")
router.register("projects", api_views.ProjectViewSet, basename="api-project")

urlpatterns = [
    # JWT Auth endpoints
    path("token/", TokenObtainPairView.as_view(), name="api_token_obtain"),
    path("token/refresh/", TokenRefreshView.as_view(), name="api_token_refresh"),

    # Profile & Structured Portfolio CRUD
    path("profile/", api_views.api_student_profile, name="api_profile"),
    path("", include(router.urls)),

    # Jobs & Applications
    path("jobs/", api_views.api_jobs_list, name="api_jobs"),
    path("applications/", api_views.api_applications, name="api_applications"),

    # AI Resume Upload, Parsing & Scoring
    path("resumes/", api_views.api_resumes, name="api_resumes"),
    path("resumes/analyze/", api_views.api_resume_analyze, name="api_resume_analyze"),

    # Aptitude Tests (answer-key protected)
    path("assessments/", api_views.api_assessments, name="api_assessments"),
    path("assessments/<slug:slug>/", api_views.api_assessment_detail, name="api_assessment_detail"),

    # AI Recommendations & Market Insights
    path("recommendations/jobs/", api_views.api_job_recommendations, name="api_job_recs"),
    path("recommendations/careers/", api_views.api_career_recommendations, name="api_career_recs"),
    path("recommendations/courses/", api_views.api_course_recommendations, name="api_course_recs"),
    path("insights/", api_views.api_job_insights, name="api_insights"),

    # AI Mock Interviews
    path("mock-interviews/", api_views.api_mock_interviews, name="api_mock_interviews"),
    path("mock-interviews/questions/<int:question_id>/answer/", api_views.api_mock_answer, name="api_mock_answer"),

    # Certificate Verification & Notifications
    path("certificates/", api_views.api_certificates, name="api_certificates"),
    path("notifications/", api_views.api_notifications, name="api_notifications"),
]
