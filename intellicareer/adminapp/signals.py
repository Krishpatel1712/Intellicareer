"""Zero-touch Django signals to generate AdminNotification entries for key platform events."""

from django.db.models.signals import post_save
from django.dispatch import receiver

from accountapp.models import Opportunity, UserProfile
from companyapp.models import CompanyProfile
from studentapp.models import Certificate

from .models import AdminNotification, ContentReport


@receiver(post_save, sender=UserProfile)
def notify_new_user_profile(sender, instance: UserProfile, created: bool, **kwargs):
    if not created:
        return
    if instance.role == UserProfile.ROLE_RECRUITER:
        AdminNotification.objects.create(
            title=f"New recruiter registered: {instance.user.username}",
            message=f"Recruiter account '{instance.user.email}' joined IntelliCareer.",
            category=AdminNotification.CATEGORY_REGISTRATION,
            link_url="/adminapp/recruiters/",
        )


@receiver(post_save, sender=CompanyProfile)
def notify_new_company_profile(sender, instance: CompanyProfile, created: bool, **kwargs):
    if created:
        AdminNotification.objects.create(
            title=f"New company profile: {instance.company_name}",
            message=f"Company '{instance.company_name}' is ready for verification review.",
            category=AdminNotification.CATEGORY_COMPANY,
            link_url="/adminapp/companies/",
        )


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
