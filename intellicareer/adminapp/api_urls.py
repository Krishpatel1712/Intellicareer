"""DRF API routes mounted at /adminapp/api/."""

from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from . import api_views

urlpatterns = [
    path("token/", TokenObtainPairView.as_view(), name="api_token_obtain"),
    path("token/refresh/", TokenRefreshView.as_view(), name="api_token_refresh"),
    path("dashboard/", api_views.api_admin_dashboard, name="api_dashboard"),
    path("users/", api_views.api_admin_users, name="api_users"),
    path("users/<int:user_id>/toggle/", api_views.api_admin_toggle_user, name="api_toggle_user"),
    path("companies/", api_views.api_admin_companies, name="api_companies"),
    path("companies/<int:company_id>/verify/", api_views.api_admin_verify_company, name="api_verify_company"),
    path("jobs/", api_views.api_admin_jobs, name="api_jobs"),
    path("jobs/<int:job_id>/moderate/", api_views.api_admin_moderate_job, name="api_moderate_job"),
    path("certificates/", api_views.api_admin_certificates, name="api_certificates"),
    path("certificates/<int:cert_id>/review/", api_views.api_admin_review_certificate, name="api_review_certificate"),
    path("reports/", api_views.api_admin_reports, name="api_reports"),
    path("reports/<int:report_id>/resolve/", api_views.api_admin_resolve_report, name="api_resolve_report"),
    path("activity-logs/", api_views.api_admin_logs, name="api_logs"),
    path("export/", api_views.api_admin_export_report, name="api_export"),
    path("students/", api_views.api_admin_students, name="api_students"),
    path("recruiters/", api_views.api_admin_recruiters, name="api_recruiters"),
    path("applications/", api_views.api_admin_applications, name="api_applications"),
    path("applications/<int:app_id>/status/", api_views.api_admin_update_application_status, name="api_app_status"),
    path("notifications/", api_views.api_admin_notifications, name="api_notifications"),
    path("notifications/<int:notif_id>/read/", api_views.api_admin_mark_notification_read, name="api_notif_read"),
    path("notifications/read-all/", api_views.api_admin_mark_all_notifications_read, name="api_notif_read_all"),
]
