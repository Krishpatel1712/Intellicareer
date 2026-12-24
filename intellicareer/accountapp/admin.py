from django.contrib import admin

from .models import (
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
)


@admin.register(SocialAccount)
class SocialAccountAdmin(admin.ModelAdmin):
    list_display = ("user", "provider", "email", "email_verified", "last_login_at", "created_at")
    list_filter = ("provider", "email_verified")
    search_fields = ("email", "google_sub", "full_name", "user__username")


@admin.register(LoginHistory)
class LoginHistoryAdmin(admin.ModelAdmin):
    list_display = ("user", "attempted_email", "login_method", "status", "browser_info", "device_info", "created_at")
    list_filter = ("login_method", "status")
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
