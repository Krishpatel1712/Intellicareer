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
    profile_completed = models.BooleanField(default=False)
    accepted_terms = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.user.username} ({self.get_role_display()})"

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
    is_featured = models.BooleanField(default=False)
    is_sample = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Opportunities"
        ordering = ["-is_featured", "-created_at"]

    def __str__(self) -> str:
        return f"{self.title} — {self.company} ({self.get_opportunity_type_display()})"

    def save(self, *args, **kwargs):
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
