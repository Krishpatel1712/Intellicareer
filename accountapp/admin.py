from django.contrib import admin

from .models import (
    ActivityLog,
    Application,
    ContactMessage,
    JobCategory,
    LoginHistory,
    Opportunity,
    RegistrationHistory,
    Resume,
    SavedOpportunity,
    SocialAccount,
    UserProfile,
    UserSession,
)


@admin.register(UserSession)
class UserSessionAdmin(admin.ModelAdmin):
    list_display = ("user", "browser_info", "device_info", "location", "login_method", "is_remembered", "is_active", "last_active_at")
    list_filter = ("is_active", "is_remembered", "login_method")
    search_fields = ("user__username", "user__email", "browser_info", "device_info", "location")
    readonly_fields = ("session_key_hash", "session_key_prefix")


@admin.register(SocialAccount)
class SocialAccountAdmin(admin.ModelAdmin):
    list_display = ("user", "provider", "email", "email_verified", "last_login_at", "created_at")
    list_filter = ("provider", "email_verified")
    search_fields = ("email", "google_sub", "full_name", "user__username")


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("activity_type", "user", "user_role", "related_object_type", "related_object_id", "created_at")
    list_filter = ("activity_type", "user_role")
    search_fields = ("description", "user__username", "user__email")


@admin.register(LoginHistory)
class LoginHistoryAdmin(admin.ModelAdmin):
    list_display = ("user", "attempted_email", "user_role", "login_method", "status", "browser_info", "device_info", "created_at")
    list_filter = ("login_method", "status", "user_role")
    search_fields = ("attempted_email", "user__username", "user__email")


@admin.register(RegistrationHistory)
class RegistrationHistoryAdmin(admin.ModelAdmin):
    list_display = ("user", "registration_method", "verification_status", "created_at")
    list_filter = ("registration_method", "verification_status")
    search_fields = ("user__username", "user__email")


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "profile_completed", "accepted_terms", "created_at")
    list_filter = ("role", "profile_completed")
    search_fields = ("user__username", "user__email", "user__first_name", "college", "company_name")


@admin.register(JobCategory)
class JobCategoryAdmin(admin.ModelAdmin):
    list_display = ("title", "slug", "accent", "display_order")
    prepopulated_fields = {"slug": ("title",)}
    ordering = ("display_order", "title")


@admin.register(Opportunity)
class OpportunityAdmin(admin.ModelAdmin):
    list_display = ("title", "company", "opportunity_type", "work_mode", "is_featured", "is_sample", "is_active", "created_at")
    list_filter = ("opportunity_type", "work_mode", "is_featured", "is_sample", "is_active", "category")
    search_fields = ("title", "company", "location", "skills")
    prepopulated_fields = {"slug": ("title",)}


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ("full_name", "email", "opportunity", "status", "created_at")
    list_filter = ("status", "opportunity__opportunity_type")
    search_fields = ("full_name", "email", "opportunity__title", "opportunity__company")


@admin.register(SavedOpportunity)
class SavedOpportunityAdmin(admin.ModelAdmin):
    list_display = ("user", "opportunity", "created_at")
    search_fields = ("user__username", "user__email", "opportunity__title")


@admin.register(Resume)
class ResumeAdmin(admin.ModelAdmin):
    list_display = ("user", "full_name", "headline", "updated_at")
    search_fields = ("user__username", "user__email", "full_name", "skills")


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "subject", "status", "created_at")
    list_filter = ("status", "subject")
    search_fields = ("name", "email", "subject", "message")
