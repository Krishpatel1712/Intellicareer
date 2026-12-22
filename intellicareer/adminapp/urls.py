"""URL routing for Admin & Platform Management Module (/adminapp/)."""

from django.urls import include, path
from django.views.generic import RedirectView

from . import views

app_name = "adminapp"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="adminapp:dashboard", permanent=False), name="root"),
    path("dashboard/", views.dashboard_view, name="dashboard"),
    path("students/", views.students_view, name="students"),
    path("students/<int:user_id>/", views.student_detail_view, name="student_detail"),
    path("students/<int:user_id>/edit/", views.student_edit_view, name="student_edit"),
    path("students/<int:user_id>/delete/", views.student_delete_view, name="student_delete"),
    path("recruiters/", views.recruiters_view, name="recruiters"),
    path("users/", views.users_view, name="users"),
    path("companies/", views.companies_view, name="companies"),
    path("companies/<int:company_id>/", views.company_detail_view, name="company_detail"),
    path("companies/<int:company_id>/delete/", views.company_delete_view, name="company_delete"),
    path("jobs/", views.jobs_view, name="jobs"),
    path("internships/", views.internships_view, name="internships"),
    path("postings/add/<str:opp_type>/", views.opportunity_add_view, name="opportunity_add"),
    path("postings/<int:opp_id>/edit/", views.opportunity_edit_view, name="opportunity_edit"),
    path("postings/<int:opp_id>/delete/", views.opportunity_delete_view, name="opportunity_delete"),
    path("applications/", views.applications_view, name="applications"),
    path("certificates/", views.certificates_view, name="certificates"),
    path("reports/", views.reports_view, name="reports"),
    path("reports/export/", views.export_report_view, name="export_report"),
    path("notifications/", views.notifications_view, name="notifications"),
    path("activity-logs/", views.activity_logs_view, name="activity_logs"),
    path("profile/", views.profile_view, name="profile"),
    path("logout/", views.admin_logout_view, name="logout"),
    path("api/", include("adminapp.api_urls")),
]
