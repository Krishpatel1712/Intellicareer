"""DRF serializers for centralized AI Engine endpoints."""

from rest_framework import serializers

from .models import InterviewPerformanceReport, JobDescriptionAnalysis, SkillGapAnalysis


class JobDescriptionAnalysisSerializer(serializers.ModelSerializer):
    opportunity_title = serializers.CharField(source="opportunity.title", read_only=True)
    opportunity_slug = serializers.CharField(source="opportunity.slug", read_only=True)

    class Meta:
        model = JobDescriptionAnalysis
        fields = [
            "id",
            "opportunity",
            "opportunity_title",
            "opportunity_slug",
            "technical_skills",
            "soft_skills",
            "education_requirements",
            "experience_requirements",
            "preferred_qualifications",
            "responsibilities",
            "keywords",
            "extraction_method",
            "reviewed_by_recruiter",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["opportunity", "extraction_method", "created_at", "updated_at"]


class SkillGapAnalysisSerializer(serializers.ModelSerializer):
    class Meta:
        model = SkillGapAnalysis
        fields = [
            "id",
            "opportunity",
            "target_role",
            "coverage_pct",
            "matching_skills",
            "missing_technical_skills",
            "missing_soft_skills",
            "prioritized_gaps",
            "learning_roadmap",
            "recommended_courses",
            "method",
            "created_at",
        ]


class InterviewPerformanceReportSerializer(serializers.ModelSerializer):
    job_role = serializers.CharField(source="session.job_role", read_only=True)

    class Meta:
        model = InterviewPerformanceReport
        fields = [
            "id",
            "session",
            "job_role",
            "total_questions",
            "answered_questions",
            "overall_score",
            "question_breakdown",
            "strong_areas",
            "weak_areas",
            "technical_skill_gaps",
            "recommendations",
            "limitations_note",
            "generated_at",
        ]
