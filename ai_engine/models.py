"""Minimal, zero-duplication database models for centralized AI results.

Reuses existing models from accountapp, studentapp, and companyapp for:
- UploadedResume, ResumeAnalysis
- Opportunity, Application, CandidateScreeningScore
- CareerRecommendation, CourseRecommendation
- MockInterviewSession, MockInterviewQuestion, MockInterviewAnswer
- Certificate, CertificateVerification
"""

from django.conf import settings
from django.db import models


class JobDescriptionAnalysis(models.Model):
    """Structured AI-extracted requirement profile for an Opportunity."""

    opportunity = models.OneToOneField(
        "accountapp.Opportunity",
        on_delete=models.CASCADE,
        related_name="jd_analysis",
    )
    analyzed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="jd_analyses",
    )
    technical_skills = models.JSONField(default=list)
    soft_skills = models.JSONField(default=list)
    education_requirements = models.JSONField(default=list)
    experience_requirements = models.CharField(max_length=180, blank=True)
    preferred_qualifications = models.JSONField(default=list)
    responsibilities = models.JSONField(default=list)
    keywords = models.JSONField(default=list)
    extraction_method = models.CharField(max_length=140, blank=True)
    reviewed_by_recruiter = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Job description analyses"
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"JD Analysis — {self.opportunity.title}"


class SkillGapAnalysis(models.Model):
    """Stores student skill gap comparisons, roadmaps, and course links."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="skill_gap_analyses",
    )
    opportunity = models.ForeignKey(
        "accountapp.Opportunity",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="skill_gap_analyses",
    )
    target_role = models.CharField(max_length=160)
    coverage_pct = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    matching_skills = models.JSONField(default=list)
    missing_technical_skills = models.JSONField(default=list)
    missing_soft_skills = models.JSONField(default=list)
    prioritized_gaps = models.JSONField(default=list)
    learning_roadmap = models.JSONField(default=list)
    recommended_courses = models.JSONField(default=list)
    method = models.CharField(max_length=140, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Skill gap analyses"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"SkillGap — {self.user.username} → {self.target_role} ({self.coverage_pct}%)"


class InterviewPerformanceReport(models.Model):
    """Aggregated performance report for a MockInterviewSession."""

    session = models.OneToOneField(
        "studentapp.MockInterviewSession",
        on_delete=models.CASCADE,
        related_name="performance_report",
    )
    total_questions = models.PositiveSmallIntegerField(default=0)
    answered_questions = models.PositiveSmallIntegerField(default=0)
    overall_score = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    question_breakdown = models.JSONField(default=list)
    strong_areas = models.JSONField(default=list)
    weak_areas = models.JSONField(default=list)
    technical_skill_gaps = models.JSONField(default=list)
    recommendations = models.JSONField(default=list)
    limitations_note = models.TextField(blank=True)
    generated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-generated_at"]

    def __str__(self) -> str:
        return f"InterviewReport — {self.session.job_role} ({self.overall_score}/100)"


class JobMarketSnapshot(models.Model):
    """Point-in-time statistical snapshot of real DB postings & dataset metrics.

    Accumulated snapshots provide genuine historical series for trend analysis
    and cautious Scikit-learn projections (never fabricated).
    """

    source_label = models.CharField(max_length=80, default="combined_live_and_sample")
    total_jobs = models.PositiveIntegerField(default=0)
    total_companies = models.PositiveIntegerField(default=0)
    total_industries = models.PositiveIntegerField(default=0)
    remote_pct = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    hybrid_pct = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    onsite_pct = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    avg_salary_usd = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    top_skills_json = models.JSONField(default=dict)
    role_counts_json = models.JSONField(default=dict)
    industry_counts_json = models.JSONField(default=dict)
    captured_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-captured_at"]
        indexes = [models.Index(fields=["source_label", "captured_at"])]

    def __str__(self) -> str:
        return f"MarketSnapshot ({self.source_label}) — {self.captured_at:%Y-%m-%d %H:%M}"


class AnalyticsReport(models.Model):
    """Saved filtered Job Market Intelligence report generated by a user."""

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="analytics_reports",
    )
    title = models.CharField(max_length=180)
    filters_json = models.JSONField(default=dict)
    data_source = models.CharField(max_length=80, default="combined")
    summary_json = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title} ({self.created_by.username})"

