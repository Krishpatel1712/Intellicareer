"""URL routing for IntelliCareer accountapp."""

from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views

app_name = "accountapp"

urlpatterns = [
    # Public Landing Page & Database-Backed Directories
    path("", views.home_view, name="home"),
    path("jobs/", views.jobs_view, name="jobs"),
    path("jobs/<slug:slug>/", views.job_detail_view, name="job_detail"),
    path("internships/", views.internships_view, name="internships"),
    path("internships/<slug:slug>/", views.internship_detail_view, name="internship_detail"),
    path("apply/<str:kind>/<slug:slug>/", views.apply_login_prompt_view, name="apply_redirect"),
    path("companies/", views.companies_list_view, name="companies"),
    path("companies/ahmedabad/", views.ahmedabad_directory_public_view, name="ahmedabad_directory"),
    path("companies/<int:company_id>/", views.company_public_detail_view, name="company_detail"),
    path("career-guidance/", views.career_guidance_view, name="career_guidance"),
    path("skills/<slug:slug>/", views.skill_detail_public_view, name="skill_detail"),
    path("skills/notes/<int:note_id>/", views.note_reader_view, name="note_reader"),
    path("resume-builder/", views.resume_builder_view, name="resume_builder"),
    path("resume-builder/delete/", views.resume_delete_view, name="resume_delete"),
    path("about/", views.about_view, name="about"),
    path("contact/", views.contact_view, name="contact"),

    # Authentication & Onboarding
    path("login/", views.login_view, name="login"),
    path("login/verify-otp/", views.login_otp_verify_view, name="login_otp_verify"),
    path("login/verify-otp/resend/", views.login_otp_resend_view, name="login_otp_resend"),
    path("signup/", views.signup_view, name="signup"),
    path("logout/", views.logout_view, name="logout"),
    path("verify-email/", views.verify_email_view, name="verify_email"),
    path("verify-email/resend/", views.resend_otp_view, name="resend_otp"),
    path("account/security/", views.security_center_view, name="security_center"),
    path("account/sessions/<int:session_id>/terminate/", views.terminate_session_view, name="terminate_session"),
    path("account/sessions/logout-all/", views.logout_all_devices_view, name="logout_all_devices"),
    path("account/session/status/", views.session_status_view, name="session_status"),
    path("account/session/extend/", views.session_extend_view, name="session_extend"),
    path("auth/google/", views.google_oauth_view, name="google_oauth"),
    path("auth/google/callback/", views.google_oauth_callback_view, name="google_oauth_callback"),
    path("auth/google/role/", views.google_select_role_view, name="google_select_role"),
    path("auth/google/register/student/", views.google_register_student_view, name="google_register_student"),
    path("auth/google/register/company/", views.google_register_company_view, name="google_register_company"),
    path("auth/google/cancel/", views.google_oauth_cancel_view, name="google_oauth_cancel"),
    path("complete-profile/", views.complete_profile_view, name="complete_profile"),

    # Real Django Password Reset ("Forgot Password?")
    path(
        "forgot-password/",
        auth_views.PasswordResetView.as_view(
            template_name="accountapp/forgot_password.html",
            success_url=reverse_lazy("accountapp:password_reset_done"),
            email_template_name="accountapp/password_reset_email.txt",
            html_email_template_name="emails/password_reset_email.html",
            subject_template_name="accountapp/password_reset_subject.txt",
            extra_context={"active_nav": "login"},
        ),
        name="forgot_password",
    ),
    path("forgot-password/otp/", views.forgot_password_otp_view, name="forgot_password_otp"),
    path(
        "forgot-password/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="accountapp/password_reset_done.html",
            extra_context={"active_nav": "login"},
        ),
        name="password_reset_done",
    ),
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accountapp/password_reset_confirm.html",
            success_url=reverse_lazy("accountapp:login"),
            extra_context={"active_nav": "login"},
        ),
        name="password_reset_confirm",
    ),

    # Student Application & Saved Bookmark Actions
    path("saved/toggle/<slug:slug>/", views.saved_toggle_view, name="saved_toggle"),
    path("applications/<int:pk>/withdraw/", views.application_withdraw_view, name="application_withdraw"),

    # Recruiter / Admin Opportunity & Application CRUD
    path("opportunities/create/", views.opportunity_create_view, name="opportunity_create"),
    path("opportunities/<slug:slug>/edit/", views.opportunity_edit_view, name="opportunity_edit"),
    path("opportunities/<slug:slug>/delete/", views.opportunity_delete_view, name="opportunity_delete"),
    path("applications/<int:pk>/status/", views.application_status_update_view, name="application_status_update"),

    # Admin Contact Message Management
    path("contact-messages/<int:pk>/status/", views.contact_message_status_view, name="contact_message_status"),
    path("contact-messages/<int:pk>/delete/", views.contact_message_delete_view, name="contact_message_delete"),

    # Protected Role-Based Dashboards
    path("dashboard/", views.dashboard_redirect_view, name="dashboard_redirect"),
    path("dashboard/student/", views.student_dashboard_view, name="student_dashboard"),
    path("dashboard/recruiter/", views.recruiter_dashboard_view, name="recruiter_dashboard"),
    path("dashboard/admin/", views.admin_dashboard_view, name="admin_dashboard"),
]
