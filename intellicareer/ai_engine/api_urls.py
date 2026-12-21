"""DRF API URLs mounted at /ai/api/."""

from django.urls import path

from . import analytics_api, api_views

urlpatterns = [
    path("capabilities/", api_views.api_capabilities, name="api_capabilities"),
    path("resume/parse/", api_views.api_parse_resume, name="api_parse_resume"),
    path("resume/score/", api_views.api_score_resume, name="api_score_resume"),
    path("jd-analysis/<int:opportunity_id>/", api_views.api_jd_analysis, name="api_jd_analysis"),
    path("match/job/", api_views.api_match_job, name="api_match_job"),
    path("skill-gap/", api_views.api_skill_gap, name="api_skill_gap"),
    path("rank-candidates/<int:opportunity_id>/", api_views.api_rank_candidates, name="api_rank_candidates"),
    path("recommendations/jobs/", api_views.api_recommend_jobs, name="api_recommend_jobs"),
    path("recommendations/careers/", api_views.api_recommend_careers, name="api_recommend_careers"),
    path("recommendations/courses/", api_views.api_recommend_courses, name="api_recommend_courses"),
    path("interview/questions/", api_views.api_generate_questions, name="api_generate_questions"),
    path("interview/evaluate/", api_views.api_evaluate_answer, name="api_evaluate_answer"),
    path("interview/transcribe/", api_views.api_transcribe_audio, name="api_transcribe_audio"),
    path("interview/report/<int:session_id>/", api_views.api_interview_report, name="api_interview_report"),
    path("market-insights/", api_views.api_market_insights, name="api_market_insights"),

    # Job Market Intelligence & Analytics APIs
    path("analytics/bundle/", analytics_api.api_analytics_bundle, name="api_analytics_bundle"),
    path("analytics/overview/", analytics_api.api_analytics_overview, name="api_analytics_overview"),
    path("analytics/salary/", analytics_api.api_analytics_salary, name="api_analytics_salary"),
    path("analytics/industries/", analytics_api.api_analytics_industries, name="api_analytics_industries"),
    path("analytics/skills/", analytics_api.api_analytics_skills, name="api_analytics_skills"),
    path("analytics/roles/", analytics_api.api_analytics_roles, name="api_analytics_roles"),
    path("analytics/work-modes/", analytics_api.api_analytics_work_modes, name="api_analytics_work_modes"),
    path("analytics/experience/", analytics_api.api_analytics_experience, name="api_analytics_experience"),
    path("analytics/locations/", analytics_api.api_analytics_locations, name="api_analytics_locations"),
    path("analytics/ai-adoption/", analytics_api.api_analytics_ai_adoption, name="api_analytics_ai_adoption"),
    path("analytics/projections/", analytics_api.api_analytics_projections, name="api_analytics_projections"),
    path("analytics/career-insights/", analytics_api.api_analytics_career_insights, name="api_analytics_career_insights"),
    path("analytics/snapshots/", analytics_api.api_analytics_snapshots, name="api_analytics_snapshots"),
    path("analytics/reports/", analytics_api.api_analytics_reports, name="api_analytics_reports"),
]
