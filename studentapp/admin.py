from django.contrib import admin

from .models import (
    Assessment,
    AssessmentQuestion,
    AssessmentResult,
    Notification,
    StudentDetails,
    StudentResumeExtra,
    StudentSettings,
)


@admin.register(StudentDetails)
class StudentDetailsAdmin(admin.ModelAdmin):
    list_display = ("user", "city", "state", "branch", "passing_year", "cgpa", "updated_at")
    search_fields = ("user__username", "user__email", "city", "branch")


@admin.register(StudentResumeExtra)
class StudentResumeExtraAdmin(admin.ModelAdmin):
    list_display = ("resume", "updated_at")


class AssessmentQuestionInline(admin.TabularInline):
    model = AssessmentQuestion
    extra = 1


@admin.register(Assessment)
class AssessmentAdmin(admin.ModelAdmin):
    list_display = ("title", "difficulty", "duration_minutes", "created_at")
    prepopulated_fields = {"slug": ("title",)}
    inlines = [AssessmentQuestionInline]


@admin.register(AssessmentQuestion)
class AssessmentQuestionAdmin(admin.ModelAdmin):
    list_display = ("assessment", "question_text", "correct_option", "order")
    list_filter = ("assessment",)


@admin.register(AssessmentResult)
class AssessmentResultAdmin(admin.ModelAdmin):
    list_display = ("user", "assessment", "score", "total_questions", "percentage", "taken_at")
    list_filter = ("assessment",)
    search_fields = ("user__username", "user__email")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("user", "title", "category", "is_read", "created_at")
    list_filter = ("category", "is_read")
    search_fields = ("user__username", "title", "message")


@admin.register(StudentSettings)
class StudentSettingsAdmin(admin.ModelAdmin):
    list_display = ("user", "email_notifications", "job_alerts", "interview_reminders", "profile_visible_to_recruiters")

from .models import (
    CareerRecommendation,
    Certificate,
    CertificateVerification,
    Course,
    CourseEnrollment,
    CourseNote,
    CourseQuiz,
    CourseQuizQuestion,
    CourseQuizResult,
    CourseRecommendation,
    CourseVideo,
    Education,
    Experience,
    LearningResource,
    LearningSkill,
    Lesson,
    LessonProgress,
    MockInterviewAnswer,
    MockInterviewQuestion,
    MockInterviewSession,
    Project,
    ResumeAnalysis,
    Skill,
    UploadedResume,
)

for _model in (
    Skill, Education, Experience, Project,
    UploadedResume, ResumeAnalysis,
    CareerRecommendation, CourseRecommendation,
    MockInterviewSession, MockInterviewQuestion, MockInterviewAnswer,
    Certificate, CertificateVerification,
    Course, Lesson, CourseVideo, CourseNote, CourseEnrollment,
    LessonProgress, CourseQuiz, CourseQuizQuestion, CourseQuizResult,
    LearningSkill, LearningResource,
):
    if not admin.site.is_registered(_model):
        admin.site.register(_model)
