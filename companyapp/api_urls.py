"""DRF REST API routes mounted at /company/api/."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from . import api_views

router = DefaultRouter()
router.register("jobs", api_views.RecruiterJobViewSet, basename="api-company-job")
router.register("notes", api_views.RecruiterNoteViewSet, basename="api-company-note")
router.register("interviews", api_views.RecruiterInterviewViewSet, basename="api-company-interview")

urlpatterns = [
    path("token/", TokenObtainPairView.as_view(), name="api_token_obtain"),
    path("token/refresh/", TokenRefreshView.as_view(), name="api_token_refresh"),
    path("profile/", api_views.api_company_profile, name="api_profile"),
    path("", include(router.urls)),
    path("applications/", api_views.api_applications, name="api_applications"),
    path("applications/<int:pk>/screen/", api_views.api_screen_application, name="api_screen_application"),
    path("screening/rankings/", api_views.api_rankings, name="api_rankings"),
    path("aptitude-tests/", api_views.api_aptitude_tests, name="api_aptitude_tests"),
    path("aptitude-tests/<int:assignment_id>/questions/", api_views.api_add_aptitude_question, name="api_add_aptitude_question"),
    path("interviews/<int:interview_id>/feedback/", api_views.api_interview_feedback, name="api_interview_feedback"),
    path("communications/", api_views.api_communications, name="api_communications"),
    path("analytics/", api_views.api_analytics, name="api_analytics"),
    path("notifications/", api_views.api_notifications, name="api_notifications"),
]
