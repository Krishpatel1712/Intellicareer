"""DRF serializers for Admin & Platform Management (zero password/private data exposure)."""

from django.contrib.auth.models import User
from rest_framework import serializers

from accountapp.models import Opportunity, UserProfile
from companyapp.models import CompanyProfile
from studentapp.models import Certificate

from .models import (
    AdminActivityLog,
    CertificateReviewRecord,
    CompanyVerificationRecord,
    ContentReport,
    JobModerationRecord,
)


class AdminUserListSerializer(serializers.ModelSerializer):
    """Exposes only platform-administration fields (no password hash or sensitive PII)."""

    role = serializers.SerializerMethodField()
    company_name = serializers.SerializerMethodField()
    college = serializers.SerializerMethodField()
    location = serializers.SerializerMethodField()
    profile_completed = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "email",
            "is_active",
            "date_joined",
            "last_login",
            "role",
            "company_name",
            "college",
            "location",
            "profile_completed",
        ]

    def _profile(self, obj):
        return getattr(obj, "profile", None)

    def get_role(self, obj):
        p = self._profile(obj)
        if obj.is_superuser or obj.is_staff:
            return UserProfile.ROLE_ADMIN
        return p.role if p else UserProfile.ROLE_STUDENT

    def get_company_name(self, obj):
        p = self._profile(obj)
        return p.company_name if p else ""

    def get_college(self, obj):
        p = self._profile(obj)
        return p.college if p else ""

    def get_location(self, obj):
        p = self._profile(obj)
        return p.location if p else ""

    def get_profile_completed(self, obj):
        p = self._profile(obj)
        return bool(p.profile_completed) if p else False


class CompanyVerificationSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company_profile.company_name", read_only=True)
    industry = serializers.CharField(source="company_profile.industry", read_only=True)
    location = serializers.CharField(source="company_profile.location", read_only=True)
    owner_username = serializers.CharField(source="company_profile.user.username", read_only=True)
    reviewer = serializers.CharField(source="reviewed_by.username", read_only=True, default="")

    class Meta:
        model = CompanyVerificationRecord
        fields = [
            "id",
            "company_profile",
            "company_name",
            "industry",
            "location",
            "owner_username",
            "status",
            "reviewer",
            "notes",
            "updated_at",
        ]


class AdminCompanyListSerializer(serializers.ModelSerializer):
    owner_username = serializers.CharField(source="user.username", read_only=True)
    owner_active = serializers.BooleanField(source="user.is_active", read_only=True)
    verification_status = serializers.SerializerMethodField()
    verification_notes = serializers.SerializerMethodField()
    jobs_posted_count = serializers.SerializerMethodField()

    class Meta:
        model = CompanyProfile
        fields = [
            "id",
            "user",
            "owner_username",
            "owner_active",
            "company_name",
            "company_email",
            "website_url",
            "industry",
            "location",
            "company_size",
            "verification_status",
            "verification_notes",
            "jobs_posted_count",
            "created_at",
        ]

    def get_verification_status(self, obj):
        rec = getattr(obj, "verification_record", None)
        return rec.status if rec else CompanyVerificationRecord.STATUS_PENDING

    def get_verification_notes(self, obj):
        rec = getattr(obj, "verification_record", None)
        return rec.notes if rec else ""

    def get_jobs_posted_count(self, obj):
        if hasattr(obj, "jobs_count_annotated"):
            return obj.jobs_count_annotated
        return Opportunity.objects.filter(posted_by=obj.user).count()


class AdminJobListSerializer(serializers.ModelSerializer):
    category_title = serializers.CharField(source="category.title", read_only=True, default="")
    moderation_status = serializers.SerializerMethodField()
    moderation_notes = serializers.SerializerMethodField()
    application_count = serializers.SerializerMethodField()

    class Meta:
        model = Opportunity
        fields = [
            "id",
            "slug",
            "title",
            "company",
            "opportunity_type",
            "category_title",
            "location",
            "work_mode",
            "listing_status",
            "is_active",
            "moderation_status",
            "moderation_notes",
            "application_count",
            "created_at",
        ]

    def get_moderation_status(self, obj):
        rec = getattr(obj, "moderation_record", None)
        return rec.status if rec else JobModerationRecord.STATUS_APPROVED

    def get_moderation_notes(self, obj):
        rec = getattr(obj, "moderation_record", None)
        return rec.notes if rec else ""

    def get_application_count(self, obj):
        if hasattr(obj, "app_count_annotated"):
            return obj.app_count_annotated
        return obj.applications.count()


class AdminCertificateListSerializer(serializers.ModelSerializer):
    student_username = serializers.CharField(source="user.username", read_only=True)
    student_name = serializers.SerializerMethodField()
    ocr_status = serializers.SerializerMethodField()
    ocr_reason = serializers.SerializerMethodField()
    admin_status = serializers.SerializerMethodField()
    evidence_notes = serializers.SerializerMethodField()
    reviewer = serializers.SerializerMethodField()

    class Meta:
        model = Certificate
        fields = [
            "id",
            "student_username",
            "student_name",
            "original_filename",
            "issuer_input",
            "course_name_input",
            "certificate_id_input",
            "extraction_method",
            "ocr_status",
            "ocr_reason",
            "admin_status",
            "evidence_notes",
            "reviewer",
            "uploaded_at",
        ]

    def get_student_name(self, obj):
        return obj.user.get_full_name() or obj.user.username

    def get_ocr_status(self, obj):
        v = getattr(obj, "verification", None)
        return v.status if v else "none"

    def get_ocr_reason(self, obj):
        v = getattr(obj, "verification", None)
        return v.reason if v else "No automated extraction recorded."

    def get_admin_status(self, obj):
        r = getattr(obj, "admin_review", None)
        return r.status if r else CertificateReviewRecord.STATUS_PENDING

    def get_evidence_notes(self, obj):
        r = getattr(obj, "admin_review", None)
        return r.evidence_notes if r else ""

    def get_reviewer(self, obj):
        r = getattr(obj, "admin_review", None)
        return r.reviewed_by.username if (r and r.reviewed_by) else ""


class ContentReportSerializer(serializers.ModelSerializer):
    reported_by_username = serializers.CharField(source="reported_by.username", read_only=True, default="")
    target_user_username = serializers.CharField(source="target_user.username", read_only=True, default="")
    target_job_title = serializers.CharField(source="target_opportunity.title", read_only=True, default="")

    class Meta:
        model = ContentReport
        fields = [
            "id",
            "reported_by_username",
            "target_type",
            "target_user",
            "target_user_username",
            "target_opportunity",
            "target_job_title",
            "reason",
            "status",
            "admin_notes",
            "created_at",
            "updated_at",
        ]


class AdminActivityLogSerializer(serializers.ModelSerializer):
    admin_username = serializers.CharField(source="admin_user.username", read_only=True, default="system")

    class Meta:
        model = AdminActivityLog
        fields = [
            "id",
            "admin_username",
            "action_type",
            "target_type",
            "target_id",
            "target_label",
            "description",
            "created_at",
        ]
