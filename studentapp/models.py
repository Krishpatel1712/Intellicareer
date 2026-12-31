"""StudentApp database models.

Reuses accountapp's UserProfile, JobCategory, Opportunity, Application,
SavedOpportunity, and Resume models to avoid duplicate schemas.
"""

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accountapp.models import Resume as AccountResume


class StudentDetails(models.Model):
    """Extended academic, photo, and social profile details for a Student user."""

    GENDER_CHOICES = [
        ("", "Prefer not to say"),
        ("Male", "Male"),
        ("Female", "Female"),
        ("Other", "Other"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_details",
    )
    profile_photo = models.ImageField(
        upload_to="student_photos/",
        blank=True,
        null=True,
    )
    date_of_birth = models.DateField(blank=True, null=True)
    gender = models.CharField(max_length=20, choices=GENDER_CHOICES, blank=True)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    branch = models.CharField(max_length=120, blank=True)
    passing_year = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        validators=[MinValueValidator(1990), MaxValueValidator(2035)],
    )
    cgpa = models.CharField(max_length=24, blank=True)
    experience_summary = models.TextField(blank=True)
    soft_skills = models.CharField(max_length=300, blank=True)
    projects = models.TextField(blank=True)
    linkedin_url = models.URLField(blank=True)
    github_url = models.URLField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Student details"

    def __str__(self) -> str:
        return f"StudentDetails — {self.user.username}"

    @property
    def soft_skill_list(self) -> list[str]:
        return [s.strip() for s in self.soft_skills.split(",") if s.strip()]

    def completion_percentage(self, user_profile=None) -> int:
        """Compute real dynamic profile completion percentage across key fields."""
        u = self.user
        p = user_profile or getattr(u, "profile", None)
        checks = [
            bool(u.first_name),
            bool(u.email),
            bool(p and p.phone),
            bool(self.profile_photo),
            bool(self.date_of_birth),
            bool(self.city),
            bool(self.state),
            bool(p and p.college),
            bool(p and p.degree),
            bool(self.branch),
            bool(self.passing_year),
            bool(self.cgpa),
            bool(p and p.skills),
            bool(self.soft_skills),
            bool(self.projects),
            bool(self.linkedin_url or self.github_url),
        ]
        filled = sum(1 for item in checks if item)
        return round((filled / len(checks)) * 100)


class StudentResumeExtra(models.Model):
    """Extends accountapp.Resume with extra sections for the Student Resume Builder."""

    resume = models.OneToOneField(
        AccountResume,
        on_delete=models.CASCADE,
        related_name="student_extra",
    )
    soft_skills = models.CharField(max_length=300, blank=True)
    experience = models.TextField(blank=True)
    certifications = models.TextField(blank=True)
    achievements = models.TextField(blank=True)
    linkedin_url = models.URLField(blank=True)
    github_url = models.URLField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"ResumeExtra — {self.resume.user.username}"


class Assessment(models.Model):
    """MCQ skill assessment category."""

    DIFFICULTY_CHOICES = [
        ("Beginner", "Beginner"),
        ("Intermediate", "Intermediate"),
        ("Advanced", "Advanced"),
    ]

    slug = models.SlugField(max_length=80, unique=True)
    title = models.CharField(max_length=120)
    description = models.TextField()
    difficulty = models.CharField(max_length=20, choices=DIFFICULTY_CHOICES, default="Beginner")
    duration_minutes = models.PositiveSmallIntegerField(default=10)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["title"]

    def __str__(self) -> str:
        return self.title


class AssessmentQuestion(models.Model):
    """Multiple-choice question belonging to a skill assessment."""

    OPTION_CHOICES = [("A", "A"), ("B", "B"), ("C", "C"), ("D", "D")]

    assessment = models.ForeignKey(
        Assessment,
        on_delete=models.CASCADE,
        related_name="questions",
    )
    question_text = models.TextField()
    option_a = models.CharField(max_length=255)
    option_b = models.CharField(max_length=255)
    option_c = models.CharField(max_length=255)
    option_d = models.CharField(max_length=255)
    correct_option = models.CharField(max_length=1, choices=OPTION_CHOICES)
    explanation = models.TextField(blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return f"[{self.assessment.title}] {self.question_text[:60]}"

    def get_option_text(self, code: str) -> str:
        mapping = {
            "A": self.option_a,
            "B": self.option_b,
            "C": self.option_c,
            "D": self.option_d,
        }
        return mapping.get(code, "")


class AssessmentResult(models.Model):
    """Stores a student's submitted assessment attempt and calculated score."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="assessment_results",
    )
    assessment = models.ForeignKey(
        Assessment,
        on_delete=models.CASCADE,
        related_name="results",
    )
    score = models.PositiveSmallIntegerField()
    total_questions = models.PositiveSmallIntegerField()
    percentage = models.DecimalField(max_digits=5, decimal_places=1)
    answers_json = models.JSONField(default=dict)
    taken_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-taken_at"]

    def __str__(self) -> str:
        return f"{self.user.username} — {self.assessment.title}: {self.score}/{self.total_questions}"


class Notification(models.Model):
    """Per-student notification feed."""

    CATEGORY_APPLICATION = "application"
    CATEGORY_INTERVIEW = "interview"
    CATEGORY_RECOMMENDATION = "recommendation"
    CATEGORY_SYSTEM = "system"
    CATEGORY_CHOICES = [
        (CATEGORY_APPLICATION, "Application Update"),
        (CATEGORY_INTERVIEW, "Interview"),
        (CATEGORY_RECOMMENDATION, "Recommendation"),
        (CATEGORY_SYSTEM, "System"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_notifications",
    )
    title = models.CharField(max_length=150)
    message = models.TextField()
    category = models.CharField(max_length=24, choices=CATEGORY_CHOICES, default=CATEGORY_SYSTEM)
    link_url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.user.username}: {self.title}"


class StudentSettings(models.Model):
    """Notification and privacy preferences per student."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_settings",
    )
    email_notifications = models.BooleanField(default=True)
    job_alerts = models.BooleanField(default=True)
    interview_reminders = models.BooleanField(default=True)
    profile_visible_to_recruiters = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Student settings"

    def __str__(self) -> str:
        return f"Settings — {self.user.username}"


# ===========================================================================
# IntelliTalent AI — Extended Student Module Models (Normalized, MySQL-ready)
# ===========================================================================

class Skill(models.Model):
    """Structured technical or soft skill linked to a student."""

    CATEGORY_TECHNICAL = "technical"
    CATEGORY_SOFT = "soft"
    CATEGORY_CHOICES = [
        (CATEGORY_TECHNICAL, "Technical"),
        (CATEGORY_SOFT, "Soft Skill"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student_skills")
    name = models.CharField(max_length=80)
    category = models.CharField(max_length=16, choices=CATEGORY_CHOICES, default=CATEGORY_TECHNICAL)
    proficiency = models.CharField(max_length=24, blank=True, default="Intermediate")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["category", "name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "name"], name="unique_skill_per_student")
        ]

    def __str__(self) -> str:
        return f"{self.user.username}: {self.name}"


class Education(models.Model):
    """Structured academic history entry for a student."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="educations")
    institution = models.CharField(max_length=180)
    degree = models.CharField(max_length=120)
    field_of_study = models.CharField(max_length=120, blank=True)
    start_year = models.PositiveSmallIntegerField(blank=True, null=True)
    graduation_year = models.PositiveSmallIntegerField(blank=True, null=True)
    grade = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-graduation_year", "-id"]

    def __str__(self) -> str:
        return f"{self.degree} — {self.institution}"


class Experience(models.Model):
    """Work or internship experience entry."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="experiences")
    role_title = models.CharField(max_length=150)
    company = models.CharField(max_length=150)
    location = models.CharField(max_length=120, blank=True)
    start_date = models.CharField(max_length=40, blank=True)
    end_date = models.CharField(max_length=40, blank=True, default="Present")
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self) -> str:
        return f"{self.role_title} @ {self.company}"


class Project(models.Model):
    """Student academic or personal project entry."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student_projects")
    title = models.CharField(max_length=160)
    tech_stack = models.CharField(max_length=250, blank=True)
    description = models.TextField(blank=True)
    project_url = models.URLField(blank=True)
    achievement = models.CharField(max_length=250, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title


class UploadedResume(models.Model):
    """Stores uploaded PDF/DOCX resume files, extracted text, and editable parsed JSON."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="uploaded_resumes")
    file = models.FileField(upload_to="resumes/uploads/")
    original_filename = models.CharField(max_length=200)
    file_type = models.CharField(max_length=16)
    file_size_bytes = models.PositiveIntegerField(default=0)
    extraction_method = models.CharField(max_length=120, blank=True)
    extracted_text = models.TextField(blank=True)
    parsed_data = models.JSONField(default=dict)
    is_current = models.BooleanField(default=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self) -> str:
        return f"{self.user.username} — {self.original_filename}"


class ResumeAnalysis(models.Model):
    """Explainable AI/ML resume evaluation and optional job-specific matching score."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="resume_analyses")
    uploaded_resume = models.ForeignKey(
        UploadedResume, on_delete=models.CASCADE, related_name="analyses"
    )
    target_opportunity = models.ForeignKey(
        "accountapp.Opportunity", on_delete=models.SET_NULL, null=True, blank=True, related_name="resume_analyses"
    )
    overall_score = models.DecimalField(max_digits=5, decimal_places=1)
    technical_score = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    soft_skills_score = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    education_score = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    experience_score = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    projects_score = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    certifications_score = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    job_match_score = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    strengths = models.JSONField(default=list)
    weaknesses = models.JSONField(default=list)
    suggestions = models.JSONField(default=list)
    recommended_skills = models.JSONField(default=list)
    criteria_breakdown = models.JSONField(default=dict)
    scoring_method = models.CharField(max_length=120, default="TF-IDF Cosine Similarity + Explainable Rubric")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.user.username} Score: {self.overall_score}/100"


class CareerRecommendation(models.Model):
    """Stores AI/similarity-based career path recommendations generated for a student."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="career_recommendations")
    input_skills = models.CharField(max_length=500, blank=True)
    recommendations = models.JSONField(default=list)
    method = models.CharField(max_length=120, default="TF-IDF Cosine Similarity")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"CareerRec — {self.user.username} ({self.created_at:%d %b %Y})"


class CourseRecommendation(models.Model):
    """Stores course recommendation history linked to student skill gaps."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="course_recommendations")
    career_target = models.CharField(max_length=150, blank=True)
    missing_skills = models.JSONField(default=list)
    courses = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"CourseRec — {self.user.username} ({self.career_target or 'General'})"


class MockInterviewSession(models.Model):
    """AI Mock Interview session for a chosen job role or job description."""

    STATUS_ACTIVE = "active"
    STATUS_COMPLETED = "completed"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, "In Progress"),
        (STATUS_COMPLETED, "Completed"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mock_interviews")
    job_role = models.CharField(max_length=160)
    job_description = models.TextField(blank=True)
    question_count = models.PositiveSmallIntegerField(default=5)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    generation_provider = models.CharField(max_length=120, blank=True)
    overall_score = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    summary_feedback = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"MockInterview — {self.user.username} ({self.job_role})"


class MockInterviewQuestion(models.Model):
    """Unique question belonging to a MockInterviewSession."""

    session = models.ForeignKey(MockInterviewSession, on_delete=models.CASCADE, related_name="questions")
    order = models.PositiveSmallIntegerField(default=1)
    topic = models.CharField(max_length=80, blank=True)
    question_text = models.TextField()
    expected_keywords = models.JSONField(default=list)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return f"Q{self.order}: {self.question_text[:60]}"


class MockInterviewAnswer(models.Model):
    """Student text/audio/video answer with transparent transcript & evaluation."""

    question = models.OneToOneField(MockInterviewQuestion, on_delete=models.CASCADE, related_name="answer")
    audio_file = models.FileField(upload_to="mock_interviews/audio/", blank=True, null=True)
    video_file = models.FileField(upload_to="mock_interviews/video/", blank=True, null=True)
    transcript = models.TextField(blank=True)
    transcription_provider = models.CharField(max_length=120, blank=True)
    accuracy_score = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    relevance_score = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    completeness_score = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    overall_score = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    feedback = models.TextField(blank=True)
    strengths = models.JSONField(default=list)
    improvements = models.JSONField(default=list)
    evaluation_provider = models.CharField(max_length=120, blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Answer for Q{self.question.order} ({self.overall_score})"


class Certificate(models.Model):
    """Uploaded student certificate document."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="certificates")
    file = models.FileField(upload_to="certificates/")
    original_filename = models.CharField(max_length=200)
    certificate_id_input = models.CharField(max_length=120, blank=True)
    issuer_input = models.CharField(max_length=150, blank=True)
    course_name_input = models.CharField(max_length=180, blank=True)
    extracted_text = models.TextField(blank=True)
    extraction_method = models.CharField(max_length=120, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self) -> str:
        return f"{self.user.username} — {self.original_filename}"


class CertificateVerification(models.Model):
    """Verification outcome and transparent reason for an uploaded certificate."""

    STATUS_VERIFIED = "verified"
    STATUS_UNVERIFIED = "unverified"
    STATUS_UNABLE = "unable_to_verify"
    STATUS_CHOICES = [
        (STATUS_VERIFIED, "Verified"),
        (STATUS_UNVERIFIED, "Unverified"),
        (STATUS_UNABLE, "Unable to Verify"),
    ]

    certificate = models.OneToOneField(Certificate, on_delete=models.CASCADE, related_name="verification")
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_UNABLE)
    candidate_name_found = models.CharField(max_length=160, blank=True)
    course_name_found = models.CharField(max_length=200, blank=True)
    issuer_found = models.CharField(max_length=160, blank=True)
    reason = models.TextField()
    checks_performed = models.JSONField(default=dict)
    verified_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"{self.certificate.original_filename} -> {self.status}"


# ===========================================================================
# E-Learning & Career Services Models (Courses, Videos, PDF Notes, Quizzes)
# ===========================================================================

class LearningSkill(models.Model):
    """Dedicated skill hub powering the Service/Skills learning pages (Python, Django, HTML, etc.)."""

    LEVEL_CHOICES = [
        ("Beginner", "Beginner"),
        ("Intermediate", "Intermediate"),
        ("Advanced", "Advanced"),
    ]

    slug = models.SlugField(max_length=80, unique=True)
    name = models.CharField(max_length=120)
    short_label = models.CharField(max_length=40, blank=True)
    icon_label = models.CharField(max_length=8, blank=True)
    accent_color = models.CharField(max_length=20, default="#2563EB")
    description = models.TextField()
    what_you_learn = models.TextField(blank=True, help_text="One item per line")
    level = models.CharField(max_length=24, choices=LEVEL_CHOICES, default="Beginner")
    duration = models.CharField(max_length=60, default="4 Weeks")
    prerequisites = models.CharField(max_length=255, blank=True)
    career_opportunities = models.TextField(blank=True, help_text="One item per line")
    related_roles = models.CharField(max_length=300, blank=True, help_text="Comma-separated roles")
    coding_questions = models.TextField(blank=True, help_text="One question per line")
    practical_assignments = models.TextField(blank=True, help_text="One assignment per line")
    mini_projects = models.TextField(blank=True, help_text="One project per line")
    is_published = models.BooleanField(default=True, db_index=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self) -> str:
        return self.name

    @property
    def initials(self) -> str:
        return (self.icon_label or self.name[:2]).upper()

    @property
    def learn_points(self) -> list[str]:
        return [ln.strip() for ln in (self.what_you_learn or "").splitlines() if ln.strip()]

    @property
    def career_list(self) -> list[str]:
        return [ln.strip() for ln in (self.career_opportunities or "").splitlines() if ln.strip()]

    @property
    def role_list(self) -> list[str]:
        return [r.strip() for r in (self.related_roles or "").split(",") if r.strip()]

    @property
    def coding_list(self) -> list[str]:
        return [ln.strip() for ln in (self.coding_questions or "").splitlines() if ln.strip()]

    @property
    def assignment_list(self) -> list[str]:
        return [ln.strip() for ln in (self.practical_assignments or "").splitlines() if ln.strip()]

    @property
    def project_list(self) -> list[str]:
        return [ln.strip() for ln in (self.mini_projects or "").splitlines() if ln.strip()]


class LearningResource(models.Model):
    """Verified external learning links associated with a LearningSkill."""

    skill = models.ForeignKey(LearningSkill, on_delete=models.CASCADE, related_name="resources")
    title = models.CharField(max_length=180)
    url = models.URLField(max_length=400)
    description = models.TextField(blank=True)
    resource_type = models.CharField(max_length=60, default="Official Documentation")
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(fields=["skill", "url"], name="unique_resource_url_per_skill")
        ]

    def __str__(self) -> str:
        return f"{self.skill.name} — {self.title}"


class Course(models.Model):
    """Structured online learning course offered on IntelliCareer."""

    LEVEL_BEGINNER = "Beginner"
    LEVEL_INTERMEDIATE = "Intermediate"
    LEVEL_ADVANCED = "Advanced"
    LEVEL_CHOICES = [
        (LEVEL_BEGINNER, "Beginner"),
        (LEVEL_INTERMEDIATE, "Intermediate"),
        (LEVEL_ADVANCED, "Advanced"),
    ]

    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=120, unique=True)
    skill = models.ForeignKey(
        LearningSkill,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="courses",
    )
    category = models.ForeignKey(
        "accountapp.JobCategory",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="courses",
    )
    description = models.TextField()
    thumbnail = models.ImageField(upload_to="course_thumbnails/", blank=True, null=True)
    accent_color = models.CharField(max_length=20, default="#2563EB")
    instructor = models.CharField(max_length=120, default="IntelliCareer Faculty")
    level = models.CharField(max_length=24, choices=LEVEL_CHOICES, default=LEVEL_BEGINNER)
    duration = models.CharField(max_length=60, default="4 Weeks")
    is_published = models.BooleanField(default=True, db_index=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "title"]

    def __str__(self) -> str:
        return self.title

    @property
    def initials(self) -> str:
        parts = [p for p in self.title.split() if p]
        return ("".join(p[0] for p in parts[:2]).upper()) or "IC"

    def completion_for_user(self, user) -> dict:
        total_lessons = self.lessons.count()
        if not user or not getattr(user, "is_authenticated", False) or total_lessons == 0:
            return {"total": total_lessons, "completed": 0, "pending": total_lessons, "pct": 0}
        completed = LessonProgress.objects.filter(
            student=user, lesson__course=self, is_completed=True
        ).count()
        pct = round((completed / total_lessons) * 100)
        return {
            "total": total_lessons,
            "completed": completed,
            "pending": max(0, total_lessons - completed),
            "pct": pct,
        }


class Lesson(models.Model):
    """Ordered module/lesson belonging to a Course."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="lessons")
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    topics = models.TextField(blank=True, help_text="Comma-separated or one topic per line")
    practice_exercise = models.TextField(blank=True)
    order = models.PositiveSmallIntegerField(default=1)
    duration_minutes = models.PositiveSmallIntegerField(default=20)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(fields=["course", "title"], name="unique_lesson_title_per_course")
        ]

    def __str__(self) -> str:
        return f"{self.course.title} — {self.order}. {self.title}"

    @property
    def topic_list(self) -> list[str]:
        raw = (self.topics or "").replace("\r", "\n")
        items: list[str] = []
        for line in raw.splitlines():
            for part in line.split(","):
                t = part.strip()
                if t:
                    items.append(t)
        return items


class CourseVideo(models.Model):
    """Uploaded video file or safe YouTube lecture linked to a Course & Lesson."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="videos")
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="videos")
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    video_file = models.FileField(upload_to="course_videos/", blank=True, null=True)
    youtube_url = models.URLField(max_length=400, blank=True)
    channel_name = models.CharField(max_length=120, blank=True, default="Verified YouTube Educator")
    level = models.CharField(max_length=24, choices=Course.LEVEL_CHOICES, default="Beginner")
    embed_allowed = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=1)
    duration_minutes = models.PositiveSmallIntegerField(default=15)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_course_videos",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return f"{self.course.title} — {self.title}"

    @property
    def youtube_video_id(self) -> str:
        import re

        url = (self.youtube_url or "").strip()
        if not url:
            return ""
        m = re.search(
            r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/embed/|youtube\.com/shorts/)([A-Za-z0-9_-]{11})",
            url,
        )
        return m.group(1) if m else ""

    @property
    def youtube_embed_url(self) -> str:
        """Strictly extract a valid 11-char YouTube video ID and return safe nocookie embed URL."""
        vid = self.youtube_video_id
        if vid and self.embed_allowed:
            return f"https://www.youtube-nocookie.com/embed/{vid}?rel=0"
        return ""

    @property
    def youtube_thumbnail_url(self) -> str:
        """Real YouTube thumbnail derived directly from verified YouTube video ID."""
        vid = self.youtube_video_id
        return f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else ""


class CourseNote(models.Model):
    """Authorized downloadable PDF notes attached to a Course & Lesson."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="notes")
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="notes")
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    readable_content = models.TextField(blank=True, help_text="Structured readable study notes shown in-app and exported to PDF")
    pdf_file = models.FileField(upload_to="course_notes/")
    order = models.PositiveSmallIntegerField(default=1)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_course_notes",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return f"{self.course.title} — {self.title} (PDF)"

    @property
    def file_size_label(self) -> str:
        try:
            size = self.pdf_file.size
        except Exception:
            return "PDF"
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.1f} MB"


class CourseEnrollment(models.Model):
    """Tracks a student's enrollment in a Course."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="course_enrollments"
    )
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="enrollments")
    enrolled_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-enrolled_at"]
        constraints = [
            models.UniqueConstraint(fields=["student", "course"], name="unique_student_course_enrollment")
        ]

    def __str__(self) -> str:
        return f"{self.student.username} → {self.course.title}"


class LessonProgress(models.Model):
    """Tracks per-student lesson completion and last watched position."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_progress"
    )
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="progress_records")
    is_completed = models.BooleanField(default=False)
    watched_seconds = models.PositiveIntegerField(default=0)
    last_watched_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_watched_at"]
        constraints = [
            models.UniqueConstraint(fields=["student", "lesson"], name="unique_student_lesson_progress")
        ]

    def __str__(self) -> str:
        return f"{self.student.username} — {self.lesson.title} ({'Done' if self.is_completed else 'In Progress'})"


class CourseQuiz(models.Model):
    """Quiz attached to a Course (and optionally a specific Lesson)."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="quizzes")
    lesson = models.ForeignKey(
        Lesson, on_delete=models.SET_NULL, null=True, blank=True, related_name="quizzes"
    )
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    passing_percentage = models.PositiveSmallIntegerField(default=60)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["course", "id"]

    def __str__(self) -> str:
        return f"{self.course.title} — {self.title}"


class CourseQuizQuestion(models.Model):
    """Multiple-choice question for a CourseQuiz."""

    OPTION_CHOICES = [("A", "A"), ("B", "B"), ("C", "C"), ("D", "D")]

    quiz = models.ForeignKey(CourseQuiz, on_delete=models.CASCADE, related_name="questions")
    question_text = models.TextField()
    option_a = models.CharField(max_length=255)
    option_b = models.CharField(max_length=255)
    option_c = models.CharField(max_length=255)
    option_d = models.CharField(max_length=255)
    correct_option = models.CharField(max_length=1, choices=OPTION_CHOICES)
    explanation = models.TextField(blank=True)
    order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return f"[{self.quiz.title}] {self.question_text[:60]}"


class CourseQuizResult(models.Model):
    """Stores a student's quiz score and attempt history."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="course_quiz_results"
    )
    quiz = models.ForeignKey(CourseQuiz, on_delete=models.CASCADE, related_name="results")
    score = models.PositiveSmallIntegerField()
    total_questions = models.PositiveSmallIntegerField()
    percentage = models.DecimalField(max_digits=5, decimal_places=1)
    passed = models.BooleanField(default=False)
    answers_json = models.JSONField(default=dict)
    taken_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-taken_at"]

    def __str__(self) -> str:
        return f"{self.student.username} — {self.quiz.title}: {self.score}/{self.total_questions}"
