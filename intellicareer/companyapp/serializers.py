"""DRF Serializers for IntelliTalent AI Recruiter / Company Module."""

from rest_framework import serializers

from accountapp.models import Application, Opportunity
from studentapp.models import Assessment, AssessmentQuestion, AssessmentResult

from .models import (
    CandidateScreeningScore,
    CommunicationLog,
    CompanyNotification,
    CompanyProfile,
    Interview,
    InterviewFeedback,
    RecruiterAptitudeAssignment,
    RecruiterNote,
)


class CompanyProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanyProfile
        fields = [
            "id", "company_name", "company_email", "contact_number", "website_url",
            "industry", "description", "location", "company_size", "established_year",
            "address", "linkedin_url", "twitter_url", "github_url",
            "profile_completed", "updated_at",
        ]


class RecruiterOpportunitySerializer(serializers.ModelSerializer):
    applicant_count = serializers.IntegerField(source="applications.count", read_only=True)

    class Meta:
        model = Opportunity
        fields = [
            "id", "slug", "opportunity_type", "title", "company", "category",
            "location", "work_mode", "job_type", "experience", "salary",
            "duration", "stipend", "qualification", "vacancies", "deadline",
            "listing_status", "skills", "description", "responsibilities",
            "requirements", "is_active", "applicant_count", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "slug", "company", "created_at", "updated_at"]


class CandidateScreeningSerializer(serializers.ModelSerializer):
    candidate_name = serializers.CharField(source="application.full_name", read_only=True)
    candidate_email = serializers.CharField(source="application.email", read_only=True)
    job_title = serializers.CharField(source="opportunity.title", read_only=True)

    class Meta:
        model = CandidateScreeningScore
        fields = [
            "id", "application", "candidate_name", "candidate_email", "opportunity", "job_title",
            "overall_score", "skill_match_pct", "tfidf_similarity_pct",
            "education_match_score", "experience_match_score", "projects_certs_score",
            "matching_skills", "missing_skills", "strengths", "improvement_areas",
            "explanation", "scoring_method", "screened_at",
        ]


class RecruiterApplicationSerializer(serializers.ModelSerializer):
    opportunity_title = serializers.CharField(source="opportunity.title", read_only=True)
    ai_screening = CandidateScreeningSerializer(read_only=True)

    class Meta:
        model = Application
        fields = [
            "id", "opportunity", "opportunity_title", "applicant",
            "full_name", "email", "note", "status", "ai_screening",
            "created_at", "updated_at",
        ]


class RecruiterNoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = RecruiterNote
        fields = ["id", "candidate", "application", "note", "created_at"]
        read_only_fields = ["id", "created_at"]


class AssessmentQuestionAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssessmentQuestion
        fields = [
            "id", "assessment", "question_text",
            "option_a", "option_b", "option_c", "option_d",
            "correct_option", "explanation", "order",
        ]


class RecruiterAptitudeSerializer(serializers.ModelSerializer):
    title = serializers.CharField(source="assessment.title", read_only=True)
    slug = serializers.CharField(source="assessment.slug", read_only=True)
    duration_minutes = serializers.IntegerField(source="assessment.duration_minutes", read_only=True)
    question_count = serializers.IntegerField(source="assessment.questions.count", read_only=True)

    class Meta:
        model = RecruiterAptitudeAssignment
        fields = [
            "id", "assessment", "title", "slug", "opportunity",
            "category", "duration_minutes", "passing_score_pct",
            "question_count", "is_published", "is_closed", "created_at",
        ]


class InterviewFeedbackSerializer(serializers.ModelSerializer):
    class Meta:
        model = InterviewFeedback
        fields = [
            "id", "round_number", "interview_type",
            "technical_score", "communication_score", "problem_solving_score",
            "outcome", "comments", "updated_at",
        ]


class RecruiterInterviewSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    opportunity_title = serializers.CharField(source="opportunity.title", read_only=True)
    feedback = InterviewFeedbackSerializer(read_only=True)

    class Meta:
        model = Interview
        fields = [
            "id", "student", "student_name", "opportunity", "opportunity_title",
            "application", "interview_date", "interview_time", "mode",
            "meeting_link", "location", "notes", "status", "feedback",
            "created_at", "updated_at",
        ]

    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.username


class CommunicationLogSerializer(serializers.ModelSerializer):
    candidate_name = serializers.SerializerMethodField()

    class Meta:
        model = CommunicationLog
        fields = ["id", "candidate", "candidate_name", "application", "comm_type", "subject", "message", "email_sent", "sent_at"]
        read_only_fields = ["id", "email_sent", "sent_at"]

    def get_candidate_name(self, obj):
        return obj.candidate.get_full_name() or obj.candidate.username


class CompanyNotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanyNotification
        fields = ["id", "title", "message", "category", "link_url", "is_read", "created_at"]
