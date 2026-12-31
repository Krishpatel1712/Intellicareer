"""Database models for IntelliCareer accountapp.

Covers authentication profiles, categories, unified job/internship listings,
applications, saved bookmarks, resumes, and contact messages.
"""

from django.conf import settings
from django.db import models
from django.utils.text import slugify


class UserProfile(models.Model):
    """Stores verified user role and onboarding profile status."""

    ROLE_STUDENT = "student"
    ROLE_RECRUITER = "recruiter"
    ROLE_ADMIN = "admin"

    ROLE_CHOICES = [
        (ROLE_STUDENT, "Student"),
        (ROLE_RECRUITER, "Recruiter"),
        (ROLE_ADMIN, "Admin"),
    ]

    # Public signup strictly allows only Student and Recruiter roles.
    PUBLIC_ALLOWED_ROLES = {ROLE_STUDENT, ROLE_RECRUITER}

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default=ROLE_STUDENT,
    )
    phone = models.CharField(max_length=24, blank=True)
    location = models.CharField(max_length=120, blank=True)
    # Student onboarding details
    college = models.CharField(max_length=180, blank=True)
    degree = models.CharField(max_length=120, blank=True)
    skills = models.CharField(max_length=300, blank=True)
    headline = models.CharField(max_length=180, blank=True)
    # Recruiter details
    company_name = models.CharField(max_length=180, blank=True)
    # Unified user metadata & auth method tracking (additive, zero data loss)
    METHOD_EMAIL = "email"
    METHOD_GOOGLE = "google"
    REGISTRATION_METHOD_CHOICES = [
        (METHOD_EMAIL, "Email"),
        (METHOD_GOOGLE, "Google"),
    ]
    full_name = models.CharField(max_length=180, blank=True)
    profile_picture = models.ImageField(upload_to="user_avatars/", blank=True, null=True)
    profile_picture_url = models.URLField(max_length=500, blank=True)
    email_verified = models.BooleanField(default=False, db_index=True)
    registration_method = models.CharField(
        max_length=20,
        choices=REGISTRATION_METHOD_CHOICES,
        default=METHOD_EMAIL,
        db_index=True,
    )
    is_google_account = models.BooleanField(default=False, db_index=True)
    profile_completed = models.BooleanField(default=False)
    accepted_terms = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["role", "registration_method"])]

    def __str__(self) -> str:
        return f"{self.user.username} ({self.get_role_display()})"

    @property
    def display_full_name(self) -> str:
        return self.full_name or self.user.get_full_name() or self.user.username

    @property
    def avatar_src(self) -> str:
        if self.profile_picture:
            return self.profile_picture.url
        return self.profile_picture_url or ""

    @property
    def skill_list(self) -> list[str]:
        return [s.strip() for s in self.skills.split(",") if s.strip()]


class JobCategory(models.Model):
    """Career category driving Explore Opportunities cards and directory filters."""

    slug = models.SlugField(max_length=80, unique=True)
    title = models.CharField(max_length=100)
    description = models.TextField()
    skills = models.CharField(max_length=220, blank=True)
    icon = models.CharField(max_length=40, default="briefcase")
    accent = models.CharField(max_length=24, default="blue")
    display_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Job categories"
        ordering = ["display_order", "title"]

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)[:80]
        super().save(*args, **kwargs)

    @property
    def skill_list(self) -> list[str]:
        return [s.strip() for s in self.skills.split(",") if s.strip()]


class Opportunity(models.Model):
    """Unified database model for both Job and Internship listings."""

    TYPE_JOB = "job"
    TYPE_INTERNSHIP = "internship"
    TYPE_CHOICES = [
        (TYPE_JOB, "Job"),
        (TYPE_INTERNSHIP, "Internship"),
    ]

    MODE_REMOTE = "Remote"
    MODE_HYBRID = "Hybrid"
    MODE_ONSITE = "On-site"
    WORK_MODE_CHOICES = [
        (MODE_REMOTE, "Remote"),
        (MODE_HYBRID, "Hybrid"),
        (MODE_ONSITE, "On-site"),
    ]

    opportunity_type = models.CharField(
        max_length=20,
        choices=TYPE_CHOICES,
        default=TYPE_JOB,
    )
    slug = models.SlugField(max_length=140, unique=True)
    title = models.CharField(max_length=150)
    company_profile = models.ForeignKey(
        "companyapp.CompanyProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="opportunities",
    )
    company = models.CharField(max_length=150)
    company_initials = models.CharField(max_length=4, blank=True)
    logo_bg = models.CharField(max_length=20, default="#2563EB")
    category = models.ForeignKey(
        JobCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="opportunities",
    )
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="posted_opportunities",
    )
    location = models.CharField(max_length=140)
    work_mode = models.CharField(
        max_length=20,
        choices=WORK_MODE_CHOICES,
        default=MODE_HYBRID,
    )
    # Job-specific fields
    job_type = models.CharField(max_length=60, blank=True, default="Full-Time")
    experience = models.CharField(max_length=80, blank=True, default="0–2 Years")
    salary = models.CharField(max_length=80, blank=True)
    # Internship-specific fields
    duration = models.CharField(max_length=60, blank=True)
    stipend = models.CharField(max_length=80, blank=True)
    # Shared description & structured lists (stored cleanly as text)
    skills = models.CharField(max_length=300, help_text="Comma-separated skills")
    description = models.TextField()
    responsibilities = models.TextField(blank=True, help_text="One item per line")
    requirements = models.TextField(blank=True, help_text="One item per line")
    # Additional company-posting metadata (optional, backward-compatible)
    qualification = models.CharField(max_length=180, blank=True)
    vacancies = models.PositiveSmallIntegerField(default=1)
    deadline = models.DateField(blank=True, null=True)
    STATUS_DRAFT = "Draft"
    STATUS_ACTIVE = "Active"
    STATUS_CLOSED = "Closed"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_ACTIVE, "Active"),
        (STATUS_CLOSED, "Closed"),
    ]
    listing_status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_ACTIVE,
    )
    APP_MODE_INTERNAL = "internal"
    APP_MODE_EXTERNAL = "external"
    APP_MODE_CHOICES = [
        (APP_MODE_INTERNAL, "Internal IntelliCareer Application"),
        (APP_MODE_EXTERNAL, "Official External Website"),
    ]
    is_featured = models.BooleanField(default=False)
    is_sample = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    application_mode = models.CharField(
        max_length=16,
        choices=APP_MODE_CHOICES,
        default=APP_MODE_INTERNAL,
    )
    official_source_url = models.URLField(blank=True)
    last_verified_at = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Opportunities"
        ordering = ["-is_featured", "-created_at"]

    def __str__(self) -> str:
        return f"{self.title} — {self.company} ({self.get_opportunity_type_display()})"

    def save(self, *args, **kwargs):
        # Always attach to the poster's single centralized CompanyProfile (never create duplicates)
        if not self.company_profile_id and self.posted_by_id:
            from companyapp.models import CompanyProfile
            cp = CompanyProfile.objects.filter(user_id=self.posted_by_id).first()
            if cp:
                self.company_profile = cp
        if self.company_profile_id and self.company_profile:
            self.company = self.company_profile.company_name
        if not self.slug:
            base = slugify(f"{self.title}-{self.company}")[:120] or "opportunity"
            slug = base
            counter = 1
            while Opportunity.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base[:110]}-{counter}"
                counter += 1
            self.slug = slug
        if not self.company_initials and self.company:
            parts = self.company.split()
            self.company_initials = (
                "".join(p[0] for p in parts[:2]).upper() if len(parts) >= 2 else self.company[:2].upper()
            )
        super().save(*args, **kwargs)

    @property
    def skill_list(self) -> list[str]:
        return [s.strip() for s in self.skills.split(",") if s.strip()]

    @property
    def responsibility_list(self) -> list[str]:
        return [ln.strip() for ln in self.responsibilities.splitlines() if ln.strip()]

    @property
    def requirement_list(self) -> list[str]:
        return [ln.strip() for ln in self.requirements.splitlines() if ln.strip()]

    @property
    def is_expired(self) -> bool:
        from datetime import date
        return bool(self.deadline and self.deadline < date.today())

    @property
    def posted(self) -> str:
        if self.is_sample:
            return "Sample Internship" if self.opportunity_type == self.TYPE_INTERNSHIP else "Sample Listing"
        return self.created_at.strftime("%d %b %Y")


class Application(models.Model):
    """Persists student/candidate applications submitted for jobs or internships."""

    STATUS_PENDING = "Pending"
    STATUS_APPLIED = "Applied"
    STATUS_SUBMITTED = "Submitted"
    STATUS_REVIEW = "Under Review"
    STATUS_SHORTLISTED = "Shortlisted"
    STATUS_INTERVIEW = "Interview Scheduled"
    STATUS_SELECTED = "Selected"
    STATUS_REJECTED = "Rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPLIED, "Applied"),
        (STATUS_SUBMITTED, "Submitted"),
        (STATUS_REVIEW, "Under Review"),
        (STATUS_SHORTLISTED, "Shortlisted"),
        (STATUS_INTERVIEW, "Interview Scheduled"),
        (STATUS_SELECTED, "Selected"),
        (STATUS_REJECTED, "Rejected"),
    ]

    application_code = models.CharField(max_length=24, unique=True, blank=True, null=True, db_index=True)
    opportunity = models.ForeignKey(
        Opportunity,
        on_delete=models.CASCADE,
        related_name="applications",
    )
    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="applications",
    )
    full_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=24, blank=True)
    qualification = models.CharField(max_length=180, blank=True)
    skills = models.CharField(max_length=300, blank=True)
    resume_file = models.FileField(upload_to="application_resumes/", blank=True, null=True)
    cover_letter = models.TextField(blank=True)
    additional_info = models.TextField(blank=True)
    note = models.TextField(blank=True)
    status = models.CharField(
        max_length=24,
        choices=STATUS_CHOICES,
        default=STATUS_SUBMITTED,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["opportunity", "applicant"],
                condition=models.Q(applicant__isnull=False),
                name="unique_applicant_per_opportunity",
            )
        ]

    def __str__(self) -> str:
        return f"{self.full_name} → {self.opportunity.title} ({self.status})"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.application_code:
            code = f"IC-APP-{self.pk:05d}"
            Application.objects.filter(pk=self.pk).update(application_code=code)
            self.application_code = code


class SavedOpportunity(models.Model):
    """Stores bookmarked jobs and internships for authenticated users."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_opportunities",
    )
    opportunity = models.ForeignKey(
        Opportunity,
        on_delete=models.CASCADE,
        related_name="saved_by",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "opportunity"],
                name="unique_saved_opportunity_per_user",
            )
        ]

    def __str__(self) -> str:
        return f"{self.user.username} saved {self.opportunity.title}"


class Resume(models.Model):
    """Stores persistent Resume Builder content for each authenticated user."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="resume",
    )
    full_name = models.CharField(max_length=150, blank=True)
    headline = models.CharField(max_length=200, blank=True)
    contact_info = models.CharField(max_length=250, blank=True)
    summary = models.TextField(blank=True)
    education = models.TextField(blank=True)
    skills = models.CharField(max_length=400, blank=True)
    projects = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Resume — {self.full_name or self.user.username}"


class ContactMessage(models.Model):
    """Stores messages submitted via the Contact Us page."""

    STATUS_NEW = "New"
    STATUS_REVIEWED = "Reviewed"
    STATUS_RESOLVED = "Resolved"
    STATUS_CHOICES = [
        (STATUS_NEW, "New"),
        (STATUS_REVIEWED, "Reviewed"),
        (STATUS_RESOLVED, "Resolved"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="contact_messages",
    )
    name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=24, blank=True)
    subject = models.CharField(max_length=120, default="General Inquiry")
    message = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_NEW,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.subject} from {self.name} ({self.status})"


class SocialAccount(models.Model):
    """Stores linked Google OAuth identity metadata (never stores passwords, secrets, or tokens)."""

    PROVIDER_GOOGLE = "google"
    PROVIDER_CHOICES = [(PROVIDER_GOOGLE, "Google")]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="social_accounts",
    )
    provider = models.CharField(max_length=32, choices=PROVIDER_CHOICES, default=PROVIDER_GOOGLE, db_index=True)
    google_sub = models.CharField(max_length=128, unique=True, db_index=True)
    email = models.EmailField(db_index=True)
    email_verified = models.BooleanField(default=False)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    full_name = models.CharField(max_length=180, blank=True)
    picture_url = models.URLField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_login_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_login_at", "-created_at"]
        indexes = [models.Index(fields=["provider", "email"])]

    def __str__(self) -> str:
        return f"{self.get_provider_display()} — {self.email}"


class LoginHistory(models.Model):
    """Tracks successful and failed authentication attempts without storing passwords or tokens."""

    METHOD_EMAIL = "email"
    METHOD_GOOGLE = "google"
    METHOD_OTP = "otp"
    METHOD_CHOICES = [
        (METHOD_EMAIL, "Email"),
        (METHOD_GOOGLE, "Google"),
        (METHOD_OTP, "Email OTP"),
    ]

    STATUS_SUCCESS = "Success"
    STATUS_FAILED = "Failed"
    STATUS_LOCKED = "Locked"
    STATUS_SUSPICIOUS = "Suspicious"
    STATUS_LOGOUT = "Logout"
    STATUS_CHOICES = [
        (STATUS_SUCCESS, "Success"),
        (STATUS_FAILED, "Failed"),
        (STATUS_LOCKED, "Locked"),
        (STATUS_SUSPICIOUS, "Suspicious"),
        (STATUS_LOGOUT, "Logout"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="login_history",
    )
    attempted_email = models.EmailField(blank=True, db_index=True)
    user_role = models.CharField(max_length=24, blank=True, db_index=True)
    login_method = models.CharField(max_length=20, choices=METHOD_CHOICES, default=METHOD_EMAIL, db_index=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_SUCCESS, db_index=True)
    browser_info = models.CharField(max_length=120, blank=True)
    device_info = models.CharField(max_length=120, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name_plural = "Login histories"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "status", "created_at"])]

    def __str__(self) -> str:
        who = self.user.username if self.user else (self.attempted_email or "unknown")
        return f"{who} [{self.login_method}] — {self.status} ({self.created_at:%Y-%m-%d %H:%M})"


class RegistrationHistory(models.Model):
    """One-to-one signup audit record preventing duplicate registration rows."""

    STATUS_PENDING = "Pending"
    STATUS_VERIFIED = "Verified"
    VERIFICATION_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_VERIFIED, "Verified"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="registration_record",
    )
    registration_method = models.CharField(
        max_length=20,
        choices=UserProfile.REGISTRATION_METHOD_CHOICES,
        default=UserProfile.METHOD_EMAIL,
        db_index=True,
    )
    verification_status = models.CharField(
        max_length=24,
        choices=VERIFICATION_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Registration histories"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.user.username} via {self.registration_method} ({self.verification_status})"


class UserSession(models.Model):
    """Tracks active authenticated sessions securely without exposing raw session keys.

    Stores only the SHA-256 hash of Django's session key so a read-only dump never leaks live session tokens.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tracked_sessions",
    )
    session_key_hash = models.CharField(max_length=64, unique=True, db_index=True)
    session_key_prefix = models.CharField(max_length=6, blank=True)
    login_method = models.CharField(
        max_length=20,
        choices=LoginHistory.METHOD_CHOICES,
        default=LoginHistory.METHOD_EMAIL,
    )
    browser_info = models.CharField(max_length=120, blank=True)
    device_info = models.CharField(max_length=120, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    location = models.CharField(max_length=120, blank=True, default="Unknown")
    is_remembered = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_active_at = models.DateTimeField(auto_now=True, db_index=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    logged_out_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_active_at"]
        indexes = [models.Index(fields=["user", "is_active", "last_active_at"])]

    def __str__(self) -> str:
        state = "Active" if self.is_active else "Ended"
        return f"{self.user.username} — {self.browser_info} / {self.device_info} ({state})"


class ActivityLog(models.Model):
    """Unified platform-wide audit trail for Student, Company, and Admin actions.

    Never stores passwords, password hashes, tokens, or authentication secrets.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activity_logs",
    )
    user_role = models.CharField(max_length=24, blank=True, db_index=True)
    activity_type = models.CharField(max_length=60, db_index=True)
    description = models.TextField()
    related_object_type = models.CharField(max_length=60, blank=True, db_index=True)
    related_object_id = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["activity_type", "-created_at"]),
            models.Index(fields=["user_role", "-created_at"]),
        ]

    def __str__(self) -> str:
        who = self.user.username if self.user else "system"
        return f"[{self.activity_type}] {who}: {self.description[:60]}"
