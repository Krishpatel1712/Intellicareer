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


class DirectoryCompany(models.Model):
    """Curated public IT company directory (kept separate from registered CompanyProfile accounts)."""

    INDUSTRY_SOFTWARE = "Software Development"
    INDUSTRY_WEB = "Web Development"
    INDUSTRY_MOBILE = "Mobile App Development"
    INDUSTRY_SERVICES = "IT Services"
    INDUSTRY_CLOUD = "Cloud Computing"
    INDUSTRY_CYBER = "Cybersecurity"
    INDUSTRY_BLOCKCHAIN = "Blockchain Development"
    INDUSTRY_DATA = "Data Analytics"
    INDUSTRY_AI = "AI and Technology"
    INDUSTRY_MARKETING = "Digital Marketing"
    INDUSTRY_OTHER = "Other"

    INDUSTRY_CHOICES = [
        (INDUSTRY_SOFTWARE, "Software Development"),
        (INDUSTRY_WEB, "Web Development"),
        (INDUSTRY_MOBILE, "Mobile App Development"),
        (INDUSTRY_SERVICES, "IT Services"),
        (INDUSTRY_CLOUD, "Cloud Computing"),
        (INDUSTRY_CYBER, "Cybersecurity"),
        (INDUSTRY_BLOCKCHAIN, "Blockchain Development"),
        (INDUSTRY_DATA, "Data Analytics"),
        (INDUSTRY_AI, "AI and Technology"),
        (INDUSTRY_MARKETING, "Digital Marketing"),
        (INDUSTRY_OTHER, "Other"),
    ]

    company_name = models.CharField(max_length=180, unique=True)
    logo = models.ImageField(upload_to="directory_logos/", blank=True, null=True)
    website_url = models.URLField(blank=True)
    location = models.CharField(max_length=180, blank=True)
    city = models.CharField(max_length=100, default="Ahmedabad", db_index=True)
    state = models.CharField(max_length=100, default="Gujarat")
    industry = models.CharField(max_length=80, choices=INDUSTRY_CHOICES, default=INDUSTRY_SOFTWARE, db_index=True)
    description = models.TextField(blank=True)
    has_jobs = models.BooleanField(default=True, db_index=True)
    has_internships = models.BooleanField(default=False, db_index=True)
    source_url = models.URLField(blank=True, help_text="Official website or verifiable source URL")
    is_approved = models.BooleanField(default=True, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Directory companies"
        ordering = ["company_name"]
        indexes = [models.Index(fields=["city", "industry", "is_approved"])]

    def __str__(self) -> str:
        return f"{self.company_name} ({self.industry} — {self.city})"

    @property
    def initials(self) -> str:
        parts = self.company_name.strip().split()
        return ("".join(p[0] for p in parts[:2]).upper() if len(parts) >= 2 else self.company_name[:2].upper()) or "IT"

    @property
    def logo_bg(self) -> str:
        palette = ["#2563EB", "#7C3AED", "#059669", "#D97706", "#0284C7", "#DB2777", "#4F46E5"]
        return palette[sum(ord(ch) for ch in self.company_name) % len(palette)]


class EmailConfiguration(models.Model):
    """Stores active runtime SMTP configuration with Fernet-encrypted App Password (never plaintext)."""

    smtp_host = models.CharField(max_length=255, default="smtp.gmail.com")
    smtp_port = models.PositiveIntegerField(default=587)
    use_tls = models.BooleanField(default=True)
    sender_email = models.EmailField()
    encrypted_app_password = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    last_test_at = models.DateTimeField(null=True, blank=True)
    last_test_status = models.CharField(max_length=24, blank=True)
    last_test_message = models.CharField(max_length=255, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_email_configs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.sender_email} ({self.smtp_host}:{self.smtp_port})"


class EmailConfigurationHistory(models.Model):
    """Immutable audit history of SMTP configuration changes & tests (never stores passwords)."""

    admin_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="email_config_history",
    )
    previous_sender_email = models.EmailField(blank=True)
    new_sender_email = models.EmailField(blank=True)
    smtp_host = models.CharField(max_length=255, blank=True)
    smtp_port = models.PositiveIntegerField(default=587)
    use_tls = models.BooleanField(default=True)
    test_status = models.CharField(max_length=32, default="Success")
    notes = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name_plural = "Email configuration histories"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.previous_sender_email or 'env'} -> {self.new_sender_email} ({self.test_status})"

