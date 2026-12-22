"""Minimal Admin & Platform Management models for IntelliTalent AI.

Reuses existing User, UserProfile, CompanyProfile, Opportunity, Application,
Certificate, CertificateVerification, and notification models across the project.
"""

from django.conf import settings
from django.db import models


class AdminActivityLog(models.Model):
    """Immutable audit log of administrative actions across the platform."""

    admin_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="admin_activity_logs",
    )
    action_type = models.CharField(max_length=60, db_index=True)
    target_type = models.CharField(max_length=40, db_index=True)
    target_id = models.PositiveIntegerField(null=True, blank=True)
    target_label = models.CharField(max_length=200, blank=True)
    description = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["target_type", "created_at"])]

    def __str__(self) -> str:
        actor = self.admin_user.username if self.admin_user else "system"
        return f"[{self.action_type}] {self.target_label} by {actor}"


class CompanyVerificationRecord(models.Model):
    """Manual admin verification status for a registered company profile."""

    STATUS_PENDING = "Pending"
    STATUS_APPROVED = "Approved"
    STATUS_REJECTED = "Rejected"
    STATUS_CHANGES = "Changes Requested"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_CHANGES, "Changes Requested"),
    ]

    company_profile = models.OneToOneField(
        "companyapp.CompanyProfile",
        on_delete=models.CASCADE,
        related_name="verification_record",
    )
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_companies",
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.company_profile.company_name} — {self.status}"


class JobModerationRecord(models.Model):
    """Admin moderation status and decision notes for a job/internship posting."""

    STATUS_PENDING = "Pending"
    STATUS_APPROVED = "Approved"
    STATUS_REJECTED = "Rejected"
    STATUS_CLOSED = "Closed"
    STATUS_DEACTIVATED = "Deactivated"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending Review"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_CLOSED, "Closed"),
        (STATUS_DEACTIVATED, "Deactivated"),
    ]

    opportunity = models.OneToOneField(
        "accountapp.Opportunity",
        on_delete=models.CASCADE,
        related_name="moderation_record",
    )
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_APPROVED, db_index=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="moderated_jobs",
    )
    notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.opportunity.title} — {self.status}"


class CertificateReviewRecord(models.Model):
    """Manual admin review outcome for a student Certificate.

    OCR / text matching alone never marks a certificate as manually approved.
    """

    STATUS_PENDING = "Pending"
    STATUS_APPROVED = "Approved"
    STATUS_REJECTED = "Rejected"
    STATUS_INFO = "Info Requested"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending Manual Review"),
        (STATUS_APPROVED, "Manually Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_INFO, "Additional Info Requested"),
    ]

    certificate = models.OneToOneField(
        "studentapp.Certificate",
        on_delete=models.CASCADE,
        related_name="admin_review",
    )
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_certificates",
    )
    evidence_notes = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.certificate.original_filename} — {self.status}"


class ContentReport(models.Model):
    """Tracks reported or suspicious user accounts or job postings."""

    TARGET_USER = "user"
    TARGET_JOB = "job"
    TARGET_CHOICES = [
        (TARGET_USER, "User Account"),
        (TARGET_JOB, "Job Posting"),
    ]

    STATUS_OPEN = "Open"
    STATUS_REVIEW = "Under Review"
    STATUS_RESOLVED = "Resolved"
    STATUS_DISMISSED = "Dismissed"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_REVIEW, "Under Review"),
        (STATUS_RESOLVED, "Resolved"),
        (STATUS_DISMISSED, "Dismissed"),
    ]

    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submitted_reports",
    )
    target_type = models.CharField(max_length=16, choices=TARGET_CHOICES, db_index=True)
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="reports_against",
    )
    target_opportunity = models.ForeignKey(
        "accountapp.Opportunity",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="reports_against",
    )
    reason = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)
    admin_notes = models.TextField(blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_reports",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Report ({self.target_type}) — {self.status}"


class AdminNotification(models.Model):
    """Per-platform administrative alert feed (registrations, jobs, certs, reports)."""

    CATEGORY_REGISTRATION = "registration"
    CATEGORY_COMPANY = "company"
    CATEGORY_JOB = "job"
    CATEGORY_CERTIFICATE = "certificate"
    CATEGORY_REPORT = "report"
    CATEGORY_CHOICES = [
        (CATEGORY_REGISTRATION, "Registration"),
        (CATEGORY_COMPANY, "Company Verification"),
        (CATEGORY_JOB, "Job Review"),
        (CATEGORY_CERTIFICATE, "Certificate Review"),
        (CATEGORY_REPORT, "Reported Content"),
    ]

    title = models.CharField(max_length=180)
    message = models.TextField()
    category = models.CharField(max_length=24, choices=CATEGORY_CHOICES, default=CATEGORY_REPORT, db_index=True)
    link_url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"[{self.category}] {self.title}"

