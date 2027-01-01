"""CompanyApp database models.

Reuses accountapp's Opportunity, JobCategory, Application, UserProfile, and Resume
plus studentapp's StudentDetails, StudentSettings, and Notification to avoid duplication.
"""

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accountapp.models import Application, Opportunity


class CompanyProfile(models.Model):
    """Stores company branding, contact, and profile information for a Recruiter user."""

    SIZE_CHOICES = [
        ("", "Select company size"),
        ("1-10", "1–10 employees"),
        ("11-50", "11–50 employees"),
        ("51-200", "51–200 employees"),
        ("201-500", "201–500 employees"),
        ("500+", "500+ employees"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_profile",
    )
    company_name = models.CharField(max_length=180)
    logo = models.ImageField(upload_to="company_logos/", blank=True, null=True)
    company_email = models.EmailField(blank=True)
    contact_number = models.CharField(max_length=24, blank=True)
    website_url = models.URLField(blank=True)
    careers_url = models.URLField(blank=True)
    industry = models.CharField(max_length=120, blank=True)
    company_type = models.CharField(max_length=60, blank=True)
    description = models.TextField(blank=True)
    location = models.CharField(max_length=140, blank=True)
    city = models.CharField(max_length=100, blank=True, db_index=True)
    state = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, blank=True, db_index=True)
    company_size = models.CharField(max_length=24, choices=SIZE_CHOICES, blank=True)
    established_year = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        validators=[MinValueValidator(1850), MaxValueValidator(2030)],
    )
    address = models.CharField(max_length=255, blank=True)
    linkedin_url = models.URLField(blank=True)
    twitter_url = models.URLField(blank=True)
    github_url = models.URLField(blank=True)
    profile_completed = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)
    is_reference_profile = models.BooleanField(default=False, db_index=True)
    last_verified_at = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["company_name"]
        indexes = [models.Index(fields=["company_name", "location"])]

    def __str__(self) -> str:
        return self.company_name or self.user.username

    @property
    def initials(self) -> str:
        name = (self.company_name or self.user.username).strip()
        parts = name.split()
        return ("".join(p[0] for p in parts[:2]).upper() if len(parts) >= 2 else name[:2].upper()) or "CO"

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.company_name:
            self.company_name = self.company_name.strip()
            qs = CompanyProfile.objects.filter(company_name__iexact=self.company_name)
            if self.pk:
                qs = qs.exclude(pk=self.pk)
            if qs.exists():
                raise ValidationError({"company_name": "A company with this name already exists."})
        if self.company_email:
            self.company_email = self.company_email.strip().lower()
            qs_e = CompanyProfile.objects.filter(company_email__iexact=self.company_email)
            if self.pk:
                qs_e = qs_e.exclude(pk=self.pk)
            if qs_e.exists():
                raise ValidationError({"company_email": "A company with this email address already exists."})

    @property
    def jobs(self):
        return self.opportunities.filter(opportunity_type=Opportunity.TYPE_JOB)

    @property
    def internships(self):
        return self.opportunities.filter(opportunity_type=Opportunity.TYPE_INTERNSHIP)

    @property
    def verification_status(self) -> str:
        rec = getattr(self, "verification_record", None)
        return rec.status if rec else "Pending"

    @property
    def display_location(self) -> str:
        parts = [p.strip() for p in (self.city, self.state, self.country) if p and p.strip()]
        if parts:
            return ", ".join(parts)
        return self.location or "Global"

    @property
    def logo_bg(self) -> str:
        palette = ["#2563EB", "#7C3AED", "#059669", "#D97706", "#0284C7", "#DB2777", "#4F46E5"]
        name = self.company_name or self.user.username or "IC"
        return palette[sum(ord(ch) for ch in name) % len(palette)]


class Interview(models.Model):
    """Interview scheduled by a Company user for a Student candidate."""

    MODE_ONLINE = "Online"
    MODE_OFFLINE = "Offline"
    MODE_CHOICES = [
        (MODE_ONLINE, "Online"),
        (MODE_OFFLINE, "Offline"),
    ]

    STATUS_SCHEDULED = "Scheduled"
    STATUS_RESCHEDULED = "Rescheduled"
    STATUS_COMPLETED = "Completed"
    STATUS_CANCELLED = "Cancelled"
    STATUS_CHOICES = [
        (STATUS_SCHEDULED, "Scheduled"),
        (STATUS_RESCHEDULED, "Rescheduled"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    company = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="scheduled_interviews",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_interviews",
    )
    opportunity = models.ForeignKey(
        Opportunity,
        on_delete=models.CASCADE,
        related_name="interviews",
    )
    application = models.ForeignKey(
        Application,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="interviews",
    )
    interview_date = models.DateField()
    interview_time = models.TimeField()
    mode = models.CharField(max_length=16, choices=MODE_CHOICES, default=MODE_ONLINE)
    meeting_link = models.URLField(blank=True)
    location = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_SCHEDULED)
    room_token = models.CharField(max_length=64, unique=True, null=True, blank=True, db_index=True)
    RESPONSE_CHOICES = [
        ("Pending", "Pending"),
        ("Accepted", "Accepted"),
        ("Declined", "Declined"),
    ]
    student_response = models.CharField(max_length=20, choices=RESPONSE_CHOICES, default="Pending")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["interview_date", "interview_time"]
        indexes = [models.Index(fields=["company", "status", "interview_date"])]

    def save(self, *args, **kwargs):
        if not self.room_token:
            import secrets
            self.room_token = secrets.token_urlsafe(24)[:48]
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.opportunity.title} — {self.student.username} ({self.interview_date})"


class InterviewSignal(models.Model):
    """Secure database-backed WebRTC signaling message (SDP offer/answer, ICE, leave).

    Enables real-time video interview signaling natively on WSGI/Gunicorn without requiring Redis.
    """

    interview = models.ForeignKey(Interview, on_delete=models.CASCADE, related_name="signals")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="interview_signals")
    signal_type = models.CharField(max_length=16, db_index=True)
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.signal_type} by {self.sender.username} (iv#{self.interview_id})"


class CompanyNotification(models.Model):
    """Notification feed for Company / Recruiter users."""

    CATEGORY_APPLICATION = "application"
    CATEGORY_INTERVIEW = "interview"
    CATEGORY_STATUS = "status"
    CATEGORY_DEADLINE = "deadline"
    CATEGORY_CHOICES = [
        (CATEGORY_APPLICATION, "New Application"),
        (CATEGORY_INTERVIEW, "Interview Update"),
        (CATEGORY_STATUS, "Status Change"),
        (CATEGORY_DEADLINE, "Deadline Reminder"),
    ]

    company = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_notifications",
    )
    title = models.CharField(max_length=160)
    message = models.TextField()
    category = models.CharField(max_length=24, choices=CATEGORY_CHOICES, default=CATEGORY_APPLICATION)
    link_url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["company", "is_read"])]

    def __str__(self) -> str:
        return f"{self.company.username}: {self.title}"


class CompanySettings(models.Model):
    """Notification and account preferences for Company users."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_settings",
    )
    email_on_application = models.BooleanField(default=True)
    interview_alerts = models.BooleanField(default=True)
    deadline_reminders = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Company settings"

    def __str__(self) -> str:
        return f"CompanySettings — {self.user.username}"


# ===========================================================================
# IntelliTalent AI — Extended Recruiter / HR Models (Zero Duplication)
# ===========================================================================

class CandidateScreeningScore(models.Model):
    """Stores explainable AI candidate-to-job matching scores (never auto-rejects)."""

    company = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="candidate_scores"
    )
    application = models.OneToOneField(
        Application, on_delete=models.CASCADE, related_name="ai_screening"
    )
    opportunity = models.ForeignKey(
        Opportunity, on_delete=models.CASCADE, related_name="ai_screenings"
    )
    overall_score = models.DecimalField(max_digits=5, decimal_places=1)
    skill_match_pct = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    tfidf_similarity_pct = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    education_match_score = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    experience_match_score = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    projects_certs_score = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    matching_skills = models.JSONField(default=list)
    missing_skills = models.JSONField(default=list)
    strengths = models.JSONField(default=list)
    improvement_areas = models.JSONField(default=list)
    explanation = models.TextField(blank=True)
    scoring_method = models.CharField(
        max_length=140, default="TF-IDF Cosine Similarity + Transparent Rubric"
    )
    screened_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-overall_score", "-screened_at"]

    def __str__(self) -> str:
        return f"{self.application.full_name} → {self.opportunity.title}: {self.overall_score}%"


class RecruiterNote(models.Model):
    """Private recruiter notes about a candidate/application (strictly company-scoped)."""

    company = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recruiter_notes"
    )
    candidate = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notes_from_recruiters"
    )
    application = models.ForeignKey(
        Application, on_delete=models.SET_NULL, null=True, blank=True, related_name="recruiter_notes"
    )
    note = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Note by {self.company.username} on {self.candidate.username}"


class RecruiterAptitudeAssignment(models.Model):
    """Links a reusable studentapp.Assessment to a recruiter's job posting & pass rules."""

    CATEGORY_CHOICES = [
        ("Logical Reasoning", "Logical Reasoning"),
        ("Quantitative Aptitude", "Quantitative Aptitude"),
        ("Verbal Ability", "Verbal Ability"),
        ("Technical Knowledge", "Technical Knowledge"),
        ("Programming Fundamentals", "Programming Fundamentals"),
    ]

    company = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="aptitude_assignments"
    )
    assessment = models.OneToOneField(
        "studentapp.Assessment", on_delete=models.CASCADE, related_name="recruiter_meta"
    )
    opportunity = models.ForeignKey(
        Opportunity, on_delete=models.SET_NULL, null=True, blank=True, related_name="aptitude_assignments"
    )
    category = models.CharField(max_length=40, choices=CATEGORY_CHOICES, default="Technical Knowledge")
    passing_score_pct = models.PositiveSmallIntegerField(default=60)
    is_published = models.BooleanField(default=True)
    is_closed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.assessment.title} ({self.category})"


class InterviewFeedback(models.Model):
    """Structured recruiter evaluation & outcome for a scheduled Interview."""

    OUTCOME_CHOICES = [
        ("Pending", "Pending Decision"),
        ("Next Round", "Next Round"),
        ("Selected", "Selected"),
        ("Rejected", "Rejected"),
    ]

    interview = models.OneToOneField(Interview, on_delete=models.CASCADE, related_name="feedback")
    round_number = models.PositiveSmallIntegerField(default=1)
    interview_type = models.CharField(max_length=40, default="Technical Interview")
    technical_score = models.PositiveSmallIntegerField(
        default=0, validators=[MinValueValidator(0), MaxValueValidator(10)]
    )
    communication_score = models.PositiveSmallIntegerField(
        default=0, validators=[MinValueValidator(0), MaxValueValidator(10)]
    )
    problem_solving_score = models.PositiveSmallIntegerField(
        default=0, validators=[MinValueValidator(0), MaxValueValidator(10)]
    )
    outcome = models.CharField(max_length=20, choices=OUTCOME_CHOICES, default="Pending")
    comments = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Feedback — {self.interview} ({self.outcome})"


class CommunicationLog(models.Model):
    """Stores email & platform messages sent from recruiters to candidates."""

    COMM_CHOICES = [
        ("Application Update", "Application Update"),
        ("Interview Invitation", "Interview Invitation"),
        ("Aptitude Test Invitation", "Aptitude Test Invitation"),
        ("Shortlisted", "Shortlisted Notification"),
        ("Rejection", "Rejection Notification"),
        ("Selection", "Selection Notification"),
    ]

    company = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_communications"
    )
    candidate = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="received_communications"
    )
    application = models.ForeignKey(
        Application, on_delete=models.SET_NULL, null=True, blank=True, related_name="communications"
    )
    comm_type = models.CharField(max_length=40, choices=COMM_CHOICES, default="Application Update")
    subject = models.CharField(max_length=180)
    message = models.TextField()
    email_sent = models.BooleanField(default=False)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-sent_at"]

    def __str__(self) -> str:
        return f"{self.comm_type} → {self.candidate.username}"


class DirectMessage(models.Model):
    """Two-way database-backed messaging between Students and Companies."""

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_direct_messages",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_direct_messages",
    )
    application = models.ForeignKey(
        Application,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="direct_messages",
    )
    opportunity = models.ForeignKey(
        Opportunity,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="direct_messages",
    )
    subject = models.CharField(max_length=180, blank=True)
    body = models.TextField()
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["recipient", "is_read", "-created_at"]),
            models.Index(fields=["sender", "recipient", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.sender.username} → {self.recipient.username}: {(self.subject or self.body)[:40]}"


class CompanyJoinHistory(models.Model):
    """One-to-one joining/registration history record for every company in IntelliCareer."""

    company_profile = models.OneToOneField(
        CompanyProfile,
        on_delete=models.CASCADE,
        related_name="join_history",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_join_records",
    )
    company_name = models.CharField(max_length=180, db_index=True)
    company_email = models.EmailField(blank=True, db_index=True)
    company_type = models.CharField(max_length=60, blank=True, db_index=True)
    industry = models.CharField(max_length=120, blank=True)
    website_url = models.URLField(blank=True)
    verification_status = models.CharField(max_length=24, default="Pending", db_index=True)
    account_status = models.CharField(max_length=24, default="Active", db_index=True)
    joined_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Company join histories"
        ordering = ["-joined_at"]

    def __str__(self) -> str:
        return f"{self.company_name} ({self.verification_status})"
