from django.contrib import admin

from .models import (
    AnalyticsReport,
    InterviewPerformanceReport,
    JobDescriptionAnalysis,
    JobMarketSnapshot,
    SkillGapAnalysis,
)


@admin.register(JobDescriptionAnalysis)
class JobDescriptionAnalysisAdmin(admin.ModelAdmin):
    list_display = ("opportunity", "experience_requirements", "reviewed_by_recruiter", "updated_at")
    list_filter = ("reviewed_by_recruiter",)
    search_fields = ("opportunity__title", "opportunity__company")


@admin.register(SkillGapAnalysis)
class SkillGapAnalysisAdmin(admin.ModelAdmin):
    list_display = ("user", "target_role", "coverage_pct", "created_at")
    search_fields = ("user__username", "target_role")


@admin.register(InterviewPerformanceReport)
class InterviewPerformanceReportAdmin(admin.ModelAdmin):
    list_display = ("session", "answered_questions", "total_questions", "overall_score", "generated_at")


@admin.register(JobMarketSnapshot)
class JobMarketSnapshotAdmin(admin.ModelAdmin):
    list_display = ("source_label", "total_jobs", "total_companies", "total_industries", "avg_salary_usd", "captured_at")
    list_filter = ("source_label",)


@admin.register(AnalyticsReport)
class AnalyticsReportAdmin(admin.ModelAdmin):
    list_display = ("title", "created_by", "data_source", "created_at")
    list_filter = ("data_source",)

