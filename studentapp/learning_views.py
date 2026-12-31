"""E-Learning (Courses, Videos, PDF Notes, Progress, Quizzes) & Messaging views for studentapp."""

from __future__ import annotations

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.models import User
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accountapp.models import Application, UserProfile
from companyapp.models import CompanyNotification, DirectMessage

from .models import (
    Course,
    CourseEnrollment,
    CourseNote,
    CourseQuiz,
    CourseQuizResult,
    CourseVideo,
    Lesson,
    LessonProgress,
    Notification,
)
from .views import _base_context, student_required


def _student_unread_messages_count(user: User) -> int:
    return DirectMessage.objects.filter(recipient=user, is_read=False).count()


@student_required
def courses_list_view(request):
    ctx = _base_context(request, "courses")
    q = request.GET.get("q", "").strip()
    level = request.GET.get("level", "").strip()
    enrolled_only = request.GET.get("enrolled", "").strip() == "1"

    qs = Course.objects.filter(is_published=True).prefetch_related("lessons", "videos", "notes", "quizzes")
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q) | Q(instructor__icontains=q))
    if level:
        qs = qs.filter(level__iexact=level)

    enrollments = {
        e.course_id: e for e in CourseEnrollment.objects.filter(student=request.user)
    }
    if enrolled_only:
        qs = qs.filter(id__in=enrollments.keys())

    course_cards = []
    completed_courses_count = 0
    for c in qs:
        prog = c.completion_for_user(request.user)
        enr = enrollments.get(c.id)
        if enr and prog["total"] > 0 and prog["pct"] == 100:
            completed_courses_count += 1
        last_prog = (
            LessonProgress.objects.filter(student=request.user, lesson__course=c)
            .select_related("lesson")
            .order_by("-last_watched_at")
            .first()
        )
        course_cards.append(
            {
                "course": c,
                "enrolled": bool(enr),
                "progress": prog,
                "last_lesson": last_prog.lesson if last_prog else c.lessons.first(),
                "videos_count": c.videos.count(),
                "notes_count": c.notes.count(),
                "quizzes_count": c.quizzes.count(),
            }
        )

    quiz_history = (
        CourseQuizResult.objects.filter(student=request.user)
        .select_related("quiz", "quiz__course")
        .order_by("-taken_at")[:6]
    )
    ctx.update(
        {
            "course_cards": course_cards,
            "q": q,
            "level": level,
            "enrolled_only": enrolled_only,
            "enrolled_count": len(enrollments),
            "completed_courses_count": completed_courses_count,
            "quiz_history": quiz_history,
            "levels": [c[0] for c in Course.LEVEL_CHOICES],
            "unread_messages_count": _student_unread_messages_count(request.user),
        }
    )
    return render(request, "studentapp/courses.html", ctx)


@student_required
def course_detail_view(request, slug: str):
    ctx = _base_context(request, "courses")
    course = get_object_or_404(
        Course.objects.prefetch_related("lessons__videos", "lessons__notes", "quizzes__questions"),
        slug=slug,
        is_published=True,
    )
    enrollment = CourseEnrollment.objects.filter(student=request.user, course=course).first()
    prog = course.completion_for_user(request.user)
    progress_map = {
        lp.lesson_id: lp
        for lp in LessonProgress.objects.filter(student=request.user, lesson__course=course)
    }
    lessons = list(course.lessons.all())
    lesson_rows = []
    resume_lesson = None
    for lesson in lessons:
        lp = progress_map.get(lesson.id)
        done = bool(lp and lp.is_completed)
        if not done and resume_lesson is None:
            resume_lesson = lesson
        lesson_rows.append(
            {
                "lesson": lesson,
                "completed": done,
                "videos": list(lesson.videos.all()),
                "notes": list(lesson.notes.all()),
            }
        )
    if resume_lesson is None and lessons:
        resume_lesson = lessons[0]

    quiz_rows = []
    for quiz in course.quizzes.all():
        best = (
            CourseQuizResult.objects.filter(student=request.user, quiz=quiz)
            .order_by("-percentage", "-taken_at")
            .first()
        )
        quiz_rows.append({"quiz": quiz, "best": best, "question_count": quiz.questions.count()})

    ctx.update(
        {
            "course": course,
            "enrollment": enrollment,
            "progress": prog,
            "lesson_rows": lesson_rows,
            "resume_lesson": resume_lesson,
            "quiz_rows": quiz_rows,
        }
    )
    return render(request, "studentapp/course_detail.html", ctx)


@student_required
@require_POST
def enroll_course_view(request, slug: str):
    course = get_object_or_404(Course, slug=slug, is_published=True)
    _, created = CourseEnrollment.objects.get_or_create(student=request.user, course=course)
    if created:
        from accountapp.auth_tracking import record_activity
        record_activity(
            request.user,
            "Course Enrolled",
            f"Enrolled in course '{course.title}'.",
            role=UserProfile.ROLE_STUDENT,
            related_object_type="Course",
            related_object_id=course.id,
        )
        Notification.objects.create(
            user=request.user,
            title=f"Enrolled in {course.title}",
            message=f"You are now enrolled in {course.title}. Start learning with lesson videos and PDF notes!",
            category=Notification.CATEGORY_SYSTEM,
            link_url=reverse("studentapp:course_detail", args=[course.slug]),
        )
        messages.success(request, f"Successfully enrolled in {course.title}!")
    else:
        messages.info(request, f"You are already enrolled in {course.title}.")
    return redirect("studentapp:course_detail", slug=course.slug)


@student_required
def lesson_watch_view(request, slug: str, lesson_id: int):
    ctx = _base_context(request, "courses")
    course = get_object_or_404(Course, slug=slug, is_published=True)
    lesson = get_object_or_404(Lesson, pk=lesson_id, course=course)
    enrollment, _ = CourseEnrollment.objects.get_or_create(student=request.user, course=course)

    lp, _ = LessonProgress.objects.get_or_create(student=request.user, lesson=lesson)
    lp.save(update_fields=["last_watched_at"])

    all_lessons = list(course.lessons.order_by("order", "id"))
    idx = next((i for i, l in enumerate(all_lessons) if l.id == lesson.id), 0)
    prev_lesson = all_lessons[idx - 1] if idx > 0 else None
    next_lesson = all_lessons[idx + 1] if idx + 1 < len(all_lessons) else None

    completed_ids = set(
        LessonProgress.objects.filter(
            student=request.user, lesson__course=course, is_completed=True
        ).values_list("lesson_id", flat=True)
    )
    videos = list(lesson.videos.all())
    active_video = videos[0] if videos else None
    vid_id = request.GET.get("video", "").strip()
    if vid_id.isdigit():
        found = next((v for v in videos if v.id == int(vid_id)), None)
        if found:
            active_video = found

    ctx.update(
        {
            "course": course,
            "lesson": lesson,
            "enrollment": enrollment,
            "lesson_progress": lp,
            "videos": videos,
            "active_video": active_video,
            "notes": list(lesson.notes.all()),
            "all_lessons": all_lessons,
            "completed_ids": completed_ids,
            "prev_lesson": prev_lesson,
            "next_lesson": next_lesson,
            "progress": course.completion_for_user(request.user),
        }
    )
    return render(request, "studentapp/lesson_watch.html", ctx)


@student_required
@require_POST
def mark_lesson_complete_view(request, slug: str, lesson_id: int):
    course = get_object_or_404(Course, slug=slug, is_published=True)
    lesson = get_object_or_404(Lesson, pk=lesson_id, course=course)
    enrollment, _ = CourseEnrollment.objects.get_or_create(student=request.user, course=course)
    lp, _ = LessonProgress.objects.get_or_create(student=request.user, lesson=lesson)

    watched_raw = request.POST.get("watched_seconds", "").strip()
    if watched_raw.isdigit():
        lp.watched_seconds = max(lp.watched_seconds, int(watched_raw))

    if request.POST.get("action") == "incomplete":
        lp.is_completed = False
        lp.completed_at = None
        messages.info(request, f"Marked '{lesson.title}' as pending.")
    else:
        lp.is_completed = True
        lp.completed_at = timezone.now()
        from accountapp.auth_tracking import record_activity
        record_activity(
            request.user,
            "Lesson Completed",
            f"Completed lesson '{lesson.title}' in '{course.title}'.",
            role=UserProfile.ROLE_STUDENT,
            related_object_type="Lesson",
            related_object_id=lesson.id,
        )
        messages.success(request, f"Lesson '{lesson.title}' marked as completed!")
    lp.save()

    prog = course.completion_for_user(request.user)
    if prog["total"] > 0 and prog["pct"] == 100 and not enrollment.completed_at:
        enrollment.completed_at = timezone.now()
        enrollment.save(update_fields=["completed_at"])
        Notification.objects.create(
            user=request.user,
            title=f"Course Completed: {course.title}",
            message=f"Congratulations! You completed 100% of {course.title}.",
            category=Notification.CATEGORY_SYSTEM,
            link_url=reverse("studentapp:course_detail", args=[course.slug]),
        )
    elif prog["pct"] < 100 and enrollment.completed_at:
        enrollment.completed_at = None
        enrollment.save(update_fields=["completed_at"])

    next_url = request.POST.get("next")
    return redirect(next_url or reverse("studentapp:lesson_watch", args=[course.slug, lesson.id]))


@student_required
def course_quiz_view(request, slug: str, quiz_id: int):
    ctx = _base_context(request, "courses")
    course = get_object_or_404(Course, slug=slug, is_published=True)
    quiz = get_object_or_404(CourseQuiz.objects.prefetch_related("questions"), pk=quiz_id, course=course)
    CourseEnrollment.objects.get_or_create(student=request.user, course=course)
    questions = list(quiz.questions.all())
    result_obj = None
    review_rows = []

    if request.method == "POST":
        if not questions:
            messages.error(request, "This quiz has no questions yet.")
            return redirect("studentapp:course_detail", slug=course.slug)
        correct = 0
        answers = {}
        for q in questions:
            chosen = request.POST.get(f"q_{q.id}", "").strip().upper()
            answers[str(q.id)] = chosen
            is_right = chosen == q.correct_option
            if is_right:
                correct += 1
            review_rows.append({"question": q, "chosen": chosen, "is_right": is_right})
        total = len(questions)
        pct = Decimal(round((correct / total) * 100, 1))
        passed = pct >= Decimal(quiz.passing_percentage)
        result_obj = CourseQuizResult.objects.create(
            student=request.user,
            quiz=quiz,
            score=correct,
            total_questions=total,
            percentage=pct,
            passed=passed,
            answers_json=answers,
        )
        if passed:
            messages.success(request, f"Quiz passed! You scored {correct}/{total} ({pct}%).")
        else:
            messages.info(request, f"You scored {correct}/{total} ({pct}%). Keep practicing to reach {quiz.passing_percentage}%.")

    history = CourseQuizResult.objects.filter(student=request.user, quiz=quiz).order_by("-taken_at")[:5]
    ctx.update(
        {
            "course": course,
            "quiz": quiz,
            "questions": questions,
            "result": result_obj,
            "review_rows": review_rows,
            "history": history,
        }
    )
    return render(request, "studentapp/course_quiz.html", ctx)


# ---------------------------------------------------------------------------
# Real Two-Way Messaging (Student Inbox & Replies to Companies)
# ---------------------------------------------------------------------------
@student_required
def student_messages_view(request):
    ctx = _base_context(request, "messages")

    # Collect conversation partners (companies that messaged this student or own jobs the student applied to)
    dm_qs = DirectMessage.objects.filter(
        Q(sender=request.user) | Q(recipient=request.user)
    ).select_related("sender", "recipient", "sender__company_profile", "recipient__company_profile", "opportunity")

    partner_ids: list[int] = []
    seen = set()
    for m in dm_qs.order_by("-created_at"):
        pid = m.sender_id if m.sender_id != request.user.id else m.recipient_id
        if pid not in seen:
            seen.add(pid)
            partner_ids.append(pid)

    # Also allow messaging companies the student has applied to
    applied_company_ids = list(
        Application.objects.filter(applicant=request.user, opportunity__posted_by__isnull=False)
        .values_list("opportunity__posted_by_id", flat=True)
        .distinct()
    )
    for cid in applied_company_ids:
        if cid not in seen and cid != request.user.id:
            seen.add(cid)
            partner_ids.append(cid)

    partners = list(
        User.objects.filter(id__in=partner_ids, is_active=True).select_related("company_profile", "profile")
    )
    partners_by_id = {u.id: u for u in partners}
    ordered_partners = []
    for pid in partner_ids:
        u = partners_by_id.get(pid)
        if not u:
            continue
        unread = DirectMessage.objects.filter(sender=u, recipient=request.user, is_read=False).count()
        last_msg = DirectMessage.objects.filter(
            (Q(sender=u, recipient=request.user) | Q(sender=request.user, recipient=u))
        ).order_by("-created_at").first()
        ordered_partners.append({"user": u, "unread": unread, "last_msg": last_msg})

    active_partner = None
    active_partner_id = request.GET.get("with", "").strip()
    if active_partner_id.isdigit() and int(active_partner_id) in partners_by_id:
        active_partner = partners_by_id[int(active_partner_id)]
    elif ordered_partners:
        active_partner = ordered_partners[0]["user"]

    if request.method == "POST":
        recip_id = request.POST.get("recipient_id", "").strip()
        body = request.POST.get("body", "").strip()
        subject = request.POST.get("subject", "").strip()[:180]
        if not recip_id.isdigit() or not body:
            messages.error(request, "Please select a company and enter your message.")
            return redirect("studentapp:messages")
        recip = get_object_or_404(User, pk=int(recip_id), profile__role=UserProfile.ROLE_RECRUITER)
        # Ensure student only messages a company they've interacted with or applied to
        if recip.id not in seen:
            messages.error(request, "You can only message companies you have applied to or received messages from.")
            return redirect("studentapp:messages")
        DirectMessage.objects.create(
            sender=request.user,
            recipient=recip,
            subject=subject,
            body=body,
        )
        from accountapp.auth_tracking import record_activity
        record_activity(
            request.user,
            "Message Sent",
            f"Student replied to company user '{recip.username}'.",
            role=UserProfile.ROLE_STUDENT,
            related_object_type="DirectMessage",
            related_object_id=recip.id,
        )
        CompanyNotification.objects.create(
            company=recip,
            title=f"New Message from {request.user.get_full_name() or request.user.username}",
            message=body[:220],
            category=CompanyNotification.CATEGORY_STATUS,
            link_url=f"{reverse('companyapp:messages')}?with={request.user.id}",
        )
        messages.success(request, "Reply sent!")
        return redirect(f"{reverse('studentapp:messages')}?with={recip.id}")

    thread = []
    if active_partner:
        DirectMessage.objects.filter(
            sender=active_partner, recipient=request.user, is_read=False
        ).update(is_read=True, read_at=timezone.now())
        thread = list(
            DirectMessage.objects.filter(
                Q(sender=request.user, recipient=active_partner)
                | Q(sender=active_partner, recipient=request.user)
            ).select_related("sender", "recipient", "opportunity").order_by("created_at", "id")
        )

    ctx.update(
        {
            "threads": ordered_partners,
            "active_partner": active_partner,
            "messages_thread": thread,
            "unread_messages_count": _student_unread_messages_count(request.user),
        }
    )
    return render(request, "studentapp/messages.html", ctx)
