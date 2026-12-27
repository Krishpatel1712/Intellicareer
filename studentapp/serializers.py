"""DRF Serializers for IntelliTalent AI Student Module."""

from rest_framework import serializers

from accountapp.models import Application, Opportunity, UserProfile

from .models import (
    Assessment,
    AssessmentQuestion,
    AssessmentResult,
    CareerRecommendation,
    Certificate,
    CertificateVerification,
    CourseRecommendation,
    Education,
    Experience,
    MockInterviewAnswer,
    MockInterviewQuestion,
    MockInterviewSession,
    Notification,
    Project,
    ResumeAnalysis,
    Skill,
    StudentDetails,
    UploadedResume,
)


class StudentProfileSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()
    email = serializers.EmailField(source="user.email", read_only=True)
    college = serializers.CharField(source="user.profile.college", read_only=True)
    degree = serializers.CharField(source="user.profile.degree", read_only=True)
    phone = serializers.CharField(source="user.profile.phone", read_only=True)
    skills = serializers.CharField(source="user.profile.skills", read_only=True)
    completion_percentage = serializers.SerializerMethodField()

    class Meta:
        model = StudentDetails
        fields = [
            "id", "full_name", "email", "phone", "college", "degree", "skills",
            "date_of_birth", "gender", "address", "city", "state", "branch",
            "passing_year", "cgpa", "soft_skills", "projects",
            "linkedin_url", "github_url", "completion_percentage", "updated_at",
        ]

    def get_full_name(self, obj):
        return obj.user.get_full_name() or obj.user.username

    def get_completion_percentage(self, obj):
        return obj.completion_percentage()


class SkillSerializer(serializers.ModelSerializer):
    class Meta:
        model = Skill
        fields = ["id", "name", "category", "proficiency", "created_at"]
        read_only_fields = ["id", "created_at"]


class EducationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Education
        fields = ["id", "institution", "degree", "field_of_study", "start_year", "graduation_year", "grade", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class ExperienceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Experience
        fields = ["id", "role_title", "company", "location", "start_date", "end_date", "description", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ["id", "title", "tech_stack", "description", "project_url", "achievement", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class OpportunitySerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.title", read_only=True, default="")
    skill_list = serializers.ListField(read_only=True)

    class Meta:
        model = Opportunity
        fields = [
            "id", "slug", "opportunity_type", "title", "company", "category_name",
            "location", "work_mode", "job_type", "experience", "salary",
            "duration", "stipend", "qualification", "vacancies", "deadline",
            "listing_status", "skills", "skill_list", "description",
            "responsibilities", "requirements", "is_sample", "created_at",
        ]


class ApplicationSerializer(serializers.ModelSerializer):
    opportunity_title = serializers.CharField(source="opportunity.title", read_only=True)
    company = serializers.CharField(source="opportunity.company", read_only=True)
    opportunity_type = serializers.CharField(source="opportunity.opportunity_type", read_only=True)

    class Meta:
        model = Application
        fields = [
            "id", "opportunity", "opportunity_title", "company", "opportunity_type",
            "full_name", "email", "note", "status", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "status", "created_at", "updated_at"]


class UploadedResumeSerializer(serializers.ModelSerializer):
    class Meta:
        model = UploadedResume
        fields = [
            "id", "original_filename", "file_type", "file_size_bytes",
            "extraction_method", "parsed_data", "is_current", "uploaded_at", "updated_at",
        ]
        read_only_fields = ["id", "original_filename", "file_type", "file_size_bytes", "extraction_method", "uploaded_at", "updated_at"]


class ResumeAnalysisSerializer(serializers.ModelSerializer):
    target_title = serializers.CharField(source="target_opportunity.title", read_only=True, default="")

    class Meta:
        model = ResumeAnalysis
        fields = [
            "id", "uploaded_resume", "target_opportunity", "target_title",
            "overall_score", "technical_score", "soft_skills_score", "education_score",
            "experience_score", "projects_score", "certifications_score", "job_match_score",
            "strengths", "weaknesses", "suggestions", "recommended_skills",
            "criteria_breakdown", "scoring_method", "created_at",
        ]


class AssessmentQuestionPublicSerializer(serializers.ModelSerializer):
    """Exposes MCQ questions WITHOUT correct_option or explanation (answer-key protection)."""

    class Meta:
        model = AssessmentQuestion
        fields = ["id", "question_text", "option_a", "option_b", "option_c", "option_d", "order"]


class AssessmentSerializer(serializers.ModelSerializer):
    question_count = serializers.IntegerField(source="questions.count", read_only=True)

    class Meta:
        model = Assessment
        fields = ["id", "slug", "title", "description", "difficulty", "duration_minutes", "question_count"]


class AssessmentResultSerializer(serializers.ModelSerializer):
    assessment_title = serializers.CharField(source="assessment.title", read_only=True)

    class Meta:
        model = AssessmentResult
        fields = ["id", "assessment", "assessment_title", "score", "total_questions", "percentage", "taken_at"]


class CareerRecommendationSerializer(serializers.ModelSerializer):
    class Meta:
        model = CareerRecommendation
        fields = ["id", "input_skills", "recommendations", "method", "created_at"]


class CourseRecommendationSerializer(serializers.ModelSerializer):
    class Meta:
        model = CourseRecommendation
        fields = ["id", "career_target", "missing_skills", "courses", "created_at"]


class MockInterviewAnswerSerializer(serializers.ModelSerializer):
    class Meta:
        model = MockInterviewAnswer
        fields = [
            "id", "transcript", "transcription_provider",
            "accuracy_score", "relevance_score", "completeness_score", "overall_score",
            "feedback", "strengths", "improvements", "evaluation_provider", "submitted_at",
        ]


class MockInterviewQuestionSerializer(serializers.ModelSerializer):
    answer = MockInterviewAnswerSerializer(read_only=True)

    class Meta:
        model = MockInterviewQuestion
        fields = ["id", "order", "topic", "question_text", "answer"]


class MockInterviewSessionSerializer(serializers.ModelSerializer):
    questions = MockInterviewQuestionSerializer(many=True, read_only=True)

    class Meta:
        model = MockInterviewSession
        fields = [
            "id", "job_role", "job_description", "question_count", "status",
            "generation_provider", "overall_score", "summary_feedback",
            "questions", "created_at", "completed_at",
        ]


class CertificateVerificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = CertificateVerification
        fields = [
            "id", "status", "candidate_name_found", "course_name_found",
            "issuer_found", "reason", "checks_performed", "verified_at",
        ]


class CertificateSerializer(serializers.ModelSerializer):
    verification = CertificateVerificationSerializer(read_only=True)

    class Meta:
        model = Certificate
        fields = [
            "id", "original_filename", "certificate_id_input", "issuer_input",
            "course_name_input", "extraction_method", "verification", "uploaded_at",
        ]


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "title", "message", "category", "link_url", "is_read", "created_at"]
