"""URL routing for IntelliTalent AI centralized engine (/ai/)."""

from django.urls import include, path

from . import views

app_name = "ai_engine"

urlpatterns = [
    path("student/skill-gap/", views.student_skill_gap_view, name="student_skill_gap"),
    path("company/jd-analyzer/", views.company_jd_analyzer_view, name="company_jd_analyzer"),
    path("interview-report/<int:session_id>/", views.interview_report_view, name="interview_report"),
    path("market-intelligence/", views.market_intelligence_view, name="market_intelligence"),
    path("api/", include("ai_engine.api_urls")),
]
