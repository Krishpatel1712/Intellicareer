"""Zero-touch Django signals to generate AdminNotification entries for key platform events."""

from django.db.models.signals import post_save
from django.dispatch import receiver

from accountapp.models import Application, ContactMessage, Opportunity, UserProfile
from companyapp.models import CompanyProfile
from studentapp.models import Certificate

from .models import AdminNotification, ContentReport


def _safe_admin_email(title: str, message: str, link_url: str) -> None:
    try:
        from accountapp.email_service import send_admin_alert_email
        send_admin_alert_email(title, message, link_url)
    except Exception:
        pass


@receiver(post_save, sender=UserProfile)
def notify_new_user_profile(sender, instance: UserProfile, created: bool, **kwargs):
    if not created:
        return
    if instance.role == UserProfile.ROLE_RECRUITER:
        title = f"New recruiter registered: {instance.user.username}"
        msg = f"Recruiter account '{instance.user.email}' joined IntelliCareer."
        link = "/adminapp/companies/"
        AdminNotification.objects.create(
            title=title,
            message=msg,
            category=AdminNotification.CATEGORY_REGISTRATION,
            link_url=link,
        )
        _safe_admin_email(title, msg, link)
    elif instance.role == UserProfile.ROLE_STUDENT:
        title = f"New student registered: {instance.user.username}"
        msg = f"Student account '{instance.user.email}' joined IntelliCareer."
        link = "/adminapp/students/"
        AdminNotification.objects.create(
            title=title,
            message=msg,
            category=AdminNotification.CATEGORY_REGISTRATION,
            link_url=link,
        )
        _safe_admin_email(title, msg, link)


@receiver(post_save, sender=CompanyProfile)
def notify_new_company_profile(sender, instance: CompanyProfile, created: bool, **kwargs):
    if created:
        title = f"New company awaiting approval: {instance.company_name}"
        msg = f"Company '{instance.company_name}' is ready for verification review."
        link = "/adminapp/companies/"
        AdminNotification.objects.create(
            title=title,
            message=msg,
            category=AdminNotification.CATEGORY_COMPANY,
            link_url=link,
        )
        _safe_admin_email(title, msg, link)


@receiver(post_save, sender=Application)
def notify_new_application(sender, instance: Application, created: bool, **kwargs):
    if created:
        title = f"New application: {instance.full_name} → {instance.opportunity.title}"
        msg = f"{instance.full_name} ({instance.email}) applied for {instance.opportunity.title} at {instance.opportunity.company}."
        link = "/adminapp/applications/"
        AdminNotification.objects.create(
            title=title[:180],
            message=msg,
            category=AdminNotification.CATEGORY_JOB,
            link_url=link,
        )
        _safe_admin_email(title[:160], msg, link)


@receiver(post_save, sender=Opportunity)
def notify_new_opportunity(sender, instance: Opportunity, created: bool, **kwargs):
    if created and not instance.is_sample:
        AdminNotification.objects.create(
            title=f"New posting: {instance.title}",
            message=f"{instance.company} posted a new {instance.get_opportunity_type_display().lower()}.",
            category=AdminNotification.CATEGORY_JOB,
            link_url="/adminapp/jobs/",
        )


@receiver(post_save, sender=Certificate)
def notify_new_certificate(sender, instance: Certificate, created: bool, **kwargs):
    if created:
        AdminNotification.objects.create(
            title=f"Certificate awaiting review: {instance.original_filename}",
            message=f"{instance.user.username} uploaded a certificate for manual verification.",
            category=AdminNotification.CATEGORY_CERTIFICATE,
            link_url="/adminapp/certificates/",
        )


@receiver(post_save, sender=ContentReport)
def notify_new_content_report(sender, instance: ContentReport, created: bool, **kwargs):
    if created:
        AdminNotification.objects.create(
            title=f"New {instance.get_target_type_display()} report",
            message=instance.reason[:200],
            category=AdminNotification.CATEGORY_REPORT,
            link_url="/adminapp/reports/",
        )


@receiver(post_save, sender=ContactMessage)
def notify_new_contact_message(sender, instance: ContactMessage, created: bool, **kwargs):
    if created:
        AdminNotification.objects.create(
            title=f"New contact message: {instance.subject}"[:180],
            message=f"From {instance.name} ({instance.email}): {instance.message[:180]}",
            category=AdminNotification.CATEGORY_REPORT,
            link_url="/adminapp/contact-messages/",
        )
