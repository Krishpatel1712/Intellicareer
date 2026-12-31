from django.contrib import admin

from .models import CompanyNotification, CompanyProfile, CompanySettings, Interview


@admin.register(CompanyProfile)
class CompanyProfileAdmin(admin.ModelAdmin):
    list_display = ("company_name", "user", "industry", "location", "company_size", "profile_completed", "updated_at")
    list_filter = ("company_size", "profile_completed", "industry")
    search_fields = ("company_name", "company_email", "location", "user__username", "user__email")


@admin.register(Interview)
class InterviewAdmin(admin.ModelAdmin):
    list_display = ("opportunity", "student", "company", "interview_date", "interview_time", "mode", "status")
    list_filter = ("mode", "status", "interview_date")
    search_fields = ("opportunity__title", "student__username", "company__username")


@admin.register(CompanyNotification)
class CompanyNotificationAdmin(admin.ModelAdmin):
    list_display = ("company", "title", "category", "is_read", "created_at")
    list_filter = ("category", "is_read")
    search_fields = ("company__username", "title", "message")


@admin.register(CompanySettings)
class CompanySettingsAdmin(admin.ModelAdmin):
    list_display = ("user", "email_on_application", "interview_alerts", "deadline_reminders", "updated_at")

from .models import (
    CandidateScreeningScore,
    CommunicationLog,
    CompanyJoinHistory,
    DirectMessage,
    InterviewFeedback,
    RecruiterAptitudeAssignment,
    RecruiterNote,
)

for _m in (
    CandidateScreeningScore,
    RecruiterNote,
    RecruiterAptitudeAssignment,
    InterviewFeedback,
    CommunicationLog,
    DirectMessage,
    CompanyJoinHistory,
):
    if not admin.site.is_registered(_m):
        admin.site.register(_m)
