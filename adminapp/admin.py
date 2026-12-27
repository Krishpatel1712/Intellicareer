from django.contrib import admin

from .models import (
    AdminActivityLog,
    AdminNotification,
    CertificateReviewRecord,
    CompanyVerificationRecord,
    ContentReport,
    DirectoryCompany,
    EmailConfiguration,
    EmailConfigurationHistory,
    JobModerationRecord,
)


@admin.register(EmailConfiguration)
class EmailConfigurationAdmin(admin.ModelAdmin):
    list_display = ("sender_email", "smtp_host", "smtp_port", "use_tls", "is_active", "last_test_status", "updated_at")
    list_filter = ("is_active", "use_tls", "last_test_status")
    exclude = ("encrypted_app_password",)


@admin.register(EmailConfigurationHistory)
class EmailConfigurationHistoryAdmin(admin.ModelAdmin):
    list_display = ("created_at", "admin_user", "previous_sender_email", "new_sender_email", "test_status")
    list_filter = ("test_status",)
    readonly_fields = ("admin_user", "previous_sender_email", "new_sender_email", "smtp_host", "smtp_port", "use_tls", "test_status", "notes", "created_at")


@admin.register(DirectoryCompany)
class DirectoryCompanyAdmin(admin.ModelAdmin):
    list_display = ("company_name", "industry", "city", "has_jobs", "has_internships", "is_approved", "is_active")
    list_filter = ("industry", "city", "has_jobs", "has_internships", "is_approved", "is_active")
    search_fields = ("company_name", "location", "website_url", "description")


@admin.register(AdminNotification)
class AdminNotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "is_read", "created_at")
    list_filter = ("category", "is_read")



@admin.register(AdminActivityLog)
class AdminActivityLogAdmin(admin.ModelAdmin):
    list_display = ("action_type", "target_type", "target_label", "admin_user", "created_at")
    list_filter = ("action_type", "target_type")
    search_fields = ("target_label", "description")


@admin.register(CompanyVerificationRecord)
class CompanyVerificationRecordAdmin(admin.ModelAdmin):
    list_display = ("company_profile", "status", "reviewed_by", "updated_at")
    list_filter = ("status",)


@admin.register(JobModerationRecord)
class JobModerationRecordAdmin(admin.ModelAdmin):
    list_display = ("opportunity", "status", "reviewed_by", "updated_at")
    list_filter = ("status",)


@admin.register(CertificateReviewRecord)
class CertificateReviewRecordAdmin(admin.ModelAdmin):
    list_display = ("certificate", "status", "reviewed_by", "reviewed_at")
    list_filter = ("status",)


@admin.register(ContentReport)
class ContentReportAdmin(admin.ModelAdmin):
    list_display = ("target_type", "status", "reported_by", "resolved_by", "created_at")
    list_filter = ("target_type", "status")
