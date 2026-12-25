"""URL routing for Admin & Platform Management Module (/adminapp/)."""

from django.urls import include, path

from . import views

app_name = "adminapp"

urlpatterns = [
    path("", views.admin_login_view, name="login"),
    path("dashboard/", views.dashboard_view, name="dashboard"),
    path("students/", views.students_view, name="students"),
    path("students/<int:user_id>/", views.student_detail_view, name="student_detail"),
    path("students/<int:user_id>/edit/", views.student_edit_view, name="student_edit"),
    path("students/<int:user_id>/delete/", views.student_delete_view, name="student_delete"),
    path("recruiters/", views.recruiters_view, name="recruiters"),
    path("users/", views.users_view, name="users"),
    path("users/<int:user_id>/", views.user_detail_view, name="user_detail"),
    path("companies/", views.companies_view, name="companies"),
    path("companies/import-csv/", views.companies_import_csv_view, name="companies_import_csv"),
    path("companies/import-csv/sample/", views.companies_sample_csv_view, name="companies_sample_csv"),
    path("companies/import-csv/errors/", views.companies_import_errors_csv_view, name="companies_import_errors_csv"),
    path("companies/<int:company_id>/", views.company_detail_view, name="company_detail"),
    path("companies/<int:company_id>/toggle-active/", views.company_toggle_active_view, name="company_toggle_active"),
    path("companies/<int:company_id>/delete/", views.company_delete_view, name="company_delete"),
    path("ahmedabad-companies/", views.ahmedabad_companies_view, name="ahmedabad_companies"),
    path("ahmedabad-companies/import/", views.ahmedabad_companies_import_view, name="ahmedabad_companies_import"),
    path("ahmedabad-companies/<int:pk>/toggle/", views.ahmedabad_company_toggle_view, name="ahmedabad_company_toggle"),
    path("ahmedabad-companies/<int:pk>/delete/", views.ahmedabad_company_delete_view, name="ahmedabad_company_delete"),
    path("internship-companies/", views.internship_companies_view, name="internship_companies"),
    path("jobs/", views.jobs_view, name="jobs"),
    path("internships/", views.internships_view, name="internships"),
    path("postings/add/<str:opp_type>/", views.opportunity_add_view, name="opportunity_add"),
    path("postings/<int:opp_id>/edit/", views.opportunity_edit_view, name="opportunity_edit"),
    path("postings/<int:opp_id>/delete/", views.opportunity_delete_view, name="opportunity_delete"),
    path("applications/", views.applications_view, name="applications"),
    path("contact-messages/", views.contact_messages_view, name="contact_messages"),
    path("certificates/", views.certificates_view, name="certificates"),
    path("reports/", views.reports_view, name="reports"),
    path("reports/export/", views.export_report_view, name="export_report"),
    path("notifications/", views.notifications_view, name="notifications"),
    path("email-settings/", views.email_settings_view, name="email_settings"),
    path("activity-logs/", views.activity_logs_view, name="activity_logs"),
    path("profile/", views.profile_view, name="profile"),
    path("logout/", views.admin_logout_view, name="logout"),
    path("api/", include("adminapp.api_urls")),
]
