"""AdminApp management views for Courses, Lessons, Videos, PDF Notes, Quizzes, Messages, and Categories."""

from __future__ import annotations

from django.contrib import messages
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from accountapp.models import JobCategory
from companyapp.models import DirectMessage
from studentapp.models import (
    Course,
    CourseNote,
    CourseQuiz,
    CourseQuizQuestion,
    CourseVideo,
    LearningResource,
    LearningSkill,
    Lesson,
)

from .views import _base_ctx as _base_context, admin_required


@admin_required
def admin_messages_view(request):
    ctx = _base_context(request, "messages")
    msgs = DirectMessage.objects.select_related("sender", "recipient", "opportunity").order_by("-created_at")[:200]
    ctx.update({"messages_list": msgs})
    return render(request, "adminapp/messages.html", ctx)


@admin_required
def admin_courses_view(request):
    ctx = _base_context(request, "courses")
    if request.method == "POST":
        action = request.POST.get("action", "create")
        if action == "toggle":
            cid = request.POST.get("course_id", "")
            course = get_object_or_404(Course, pk=cid)
            course.is_published = not course.is_published
            course.save(update_fields=["is_published", "updated_at"])
            messages.success(request, f"'{course.title}' is now {'Published' if course.is_published else 'Hidden'}.")
            return redirect("adminapp:courses")
        if action == "delete":
            cid = request.POST.get("course_id", "")
            course = get_object_or_404(Course, pk=cid)
            title = course.title
            course.delete()
            messages.success(request, f"Deleted course '{title}'.")
            return redirect("adminapp:courses")

        title = request.POST.get("title", "").strip()
        description = request.POST.get("description", "").strip()
        instructor = request.POST.get("instructor", "IntelliCareer Faculty").strip()
        level = request.POST.get("level", Course.LEVEL_BEGINNER).strip()
        duration = request.POST.get("duration", "4 Weeks").strip()
        cat_id = request.POST.get("category_id", "").strip()
        if not title or not description:
            messages.error(request, "Course title and description are required.")
        else:
            base = slugify(title)[:100] or "course"
            slug = base
            n = 1
            while Course.objects.filter(slug=slug).exists():
                slug = f"{base[:90]}-{n}"
                n += 1
            cat = JobCategory.objects.filter(pk=cat_id).first() if cat_id.isdigit() else None
            course = Course.objects.create(
                title=title,
                slug=slug,
                category=cat,
                description=description,
                instructor=instructor,
                level=level,
                duration=duration,
                is_published=True,
                display_order=Course.objects.count() + 1,
            )
            messages.success(request, f"Created course '{course.title}'. Now add lessons, videos, and PDF notes!")
            return redirect("adminapp:course_manage", course_id=course.id)

    courses = Course.objects.annotate(
        lessons_count=Count("lessons", distinct=True),
        videos_count=Count("videos", distinct=True),
        notes_count=Count("notes", distinct=True),
        enrollments_count=Count("enrollments", distinct=True),
    ).order_by("display_order", "title")
    ctx.update(
        {
            "courses": courses,
            "categories": JobCategory.objects.all(),
            "levels": [c[0] for c in Course.LEVEL_CHOICES],
        }
    )
    return render(request, "adminapp/courses.html", ctx)


@admin_required
def admin_course_manage_view(request, course_id: int):
    ctx = _base_context(request, "courses")
    course = get_object_or_404(Course, pk=course_id)

    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "add_lesson":
            title = request.POST.get("title", "").strip()
            topics = request.POST.get("topics", "").strip()
            exercise = request.POST.get("practice_exercise", "").strip()
            order = int(request.POST.get("order", course.lessons.count() + 1) or 1)
            duration_m = int(request.POST.get("duration_minutes", 20) or 20)
            if not title:
                messages.error(request, "Lesson title is required.")
            else:
                Lesson.objects.update_or_create(
                    course=course,
                    title=title,
                    defaults={
                        "description": request.POST.get("description", "").strip(),
                        "topics": topics,
                        "practice_exercise": exercise,
                        "order": order,
                        "duration_minutes": duration_m,
                    },
                )
                messages.success(request, f"Saved lesson '{title}'.")
        elif action == "add_video":
            lesson_id = request.POST.get("lesson_id", "").strip()
            lesson = get_object_or_404(Lesson, pk=lesson_id, course=course)
            title = request.POST.get("title", "").strip()
            yt_url = request.POST.get("youtube_url", "").strip()
            vfile = request.FILES.get("video_file")
            if not title or (not yt_url and not vfile):
                messages.error(request, "Video title and either a YouTube URL or uploaded video file are required.")
            elif vfile and not vfile.name.lower().endswith((".mp4", ".webm", ".ogg")):
                messages.error(request, "Uploaded video must be .mp4, .webm, or .ogg.")
            else:
                CourseVideo.objects.create(
                    course=course,
                    lesson=lesson,
                    title=title,
                    description=request.POST.get("description", "").strip(),
                    youtube_url=yt_url,
                    video_file=vfile,
                    order=int(request.POST.get("order", lesson.videos.count() + 1) or 1),
                    duration_minutes=int(request.POST.get("duration_minutes", 15) or 15),
                    uploaded_by=request.user,
                )
                messages.success(request, f"Added video '{title}'.")
        elif action == "add_note":
            lesson_id = request.POST.get("lesson_id", "").strip()
            lesson = get_object_or_404(Lesson, pk=lesson_id, course=course)
            title = request.POST.get("title", "").strip()
            pdf = request.FILES.get("pdf_file")
            if not title or not pdf:
                messages.error(request, "Note title and PDF file are required.")
            elif not pdf.name.lower().endswith(".pdf"):
                messages.error(request, "Only PDF files (.pdf) are allowed for course notes.")
            else:
                CourseNote.objects.create(
                    course=course,
                    lesson=lesson,
                    title=title,
                    description=request.POST.get("description", "").strip(),
                    pdf_file=pdf,
                    order=int(request.POST.get("order", lesson.notes.count() + 1) or 1),
                    uploaded_by=request.user,
                )
                messages.success(request, f"Uploaded PDF notes '{title}'.")
        elif action == "add_quiz_question":
            quiz_id = request.POST.get("quiz_id", "").strip()
            if quiz_id.isdigit():
                quiz = get_object_or_404(CourseQuiz, pk=int(quiz_id), course=course)
            else:
                quiz, _ = CourseQuiz.objects.get_or_create(
                    course=course,
                    title=f"{course.title} — Mastery Quiz",
                    defaults={"passing_percentage": 60},
                )
            qt = request.POST.get("question_text", "").strip()
            if qt:
                CourseQuizQuestion.objects.create(
                    quiz=quiz,
                    question_text=qt,
                    option_a=request.POST.get("option_a", "").strip(),
                    option_b=request.POST.get("option_b", "").strip(),
                    option_c=request.POST.get("option_c", "").strip(),
                    option_d=request.POST.get("option_d", "").strip(),
                    correct_option=request.POST.get("correct_option", "A").strip().upper(),
                    explanation=request.POST.get("explanation", "").strip(),
                    order=quiz.questions.count() + 1,
                )
                messages.success(request, "Added quiz question.")
        elif action == "delete_video":
            CourseVideo.objects.filter(pk=request.POST.get("video_id"), course=course).delete()
            messages.success(request, "Removed video.")
        elif action == "delete_note":
            CourseNote.objects.filter(pk=request.POST.get("note_id"), course=course).delete()
            messages.success(request, "Removed PDF note.")
        elif action == "delete_lesson":
            Lesson.objects.filter(pk=request.POST.get("lesson_id"), course=course).delete()
            messages.success(request, "Removed lesson.")
        return redirect("adminapp:course_manage", course_id=course.id)

    ctx.update(
        {
            "course": course,
            "lessons": course.lessons.prefetch_related("videos", "notes").all(),
            "quizzes": course.quizzes.prefetch_related("questions").all(),
        }
    )
    return render(request, "adminapp/course_manage.html", ctx)


@admin_required
def admin_categories_view(request):
    ctx = _base_context(request, "categories")
    if request.method == "POST":
        action = request.POST.get("action", "create")
        if action == "delete":
            cat = get_object_or_404(JobCategory, pk=request.POST.get("category_id"))
            title = cat.title
            cat.delete()
            messages.success(request, f"Deleted category '{title}'.")
            return redirect("adminapp:categories")
        title = request.POST.get("title", "").strip()
        desc = request.POST.get("description", "").strip()
        skills = request.POST.get("skills", "").strip()
        if not title or not desc:
            messages.error(request, "Category title and description are required.")
        else:
            slug = slugify(title)[:80]
            JobCategory.objects.update_or_create(
                slug=slug,
                defaults={"title": title, "description": desc, "skills": skills},
            )
            messages.success(request, f"Saved category '{title}'.")
            return redirect("adminapp:categories")
    ctx["categories"] = JobCategory.objects.annotate(opp_count=Count("opportunities")).order_by("display_order", "title")
    return render(request, "adminapp/categories.html", ctx)


@admin_required
def admin_skills_view(request):
    ctx = _base_context(request, "skills")
    if request.method == "POST":
        action = request.POST.get("action", "create_skill")
        if action == "delete_skill":
            sk = get_object_or_404(LearningSkill, pk=request.POST.get("skill_id"))
            name = sk.name
            sk.delete()
            messages.success(request, f"Deleted skill '{name}'.")
            return redirect("adminapp:skills")
        if action == "add_resource":
            sk = get_object_or_404(LearningSkill, pk=request.POST.get("skill_id"))
            title = request.POST.get("title", "").strip()
            url = request.POST.get("url", "").strip()
            if title and url:
                LearningResource.objects.update_or_create(
                    skill=sk,
                    url=url,
                    defaults={
                        "title": title,
                        "description": request.POST.get("description", "").strip(),
                        "resource_type": request.POST.get("resource_type", "Official Documentation").strip(),
                    },
                )
                messages.success(request, f"Added learning link '{title}' to {sk.name}.")
            else:
                messages.error(request, "Link title and URL are required.")
            return redirect("adminapp:skills")
        if action == "delete_resource":
            LearningResource.objects.filter(pk=request.POST.get("resource_id")).delete()
            messages.success(request, "Removed learning resource.")
            return redirect("adminapp:skills")

        name = request.POST.get("name", "").strip()
        desc = request.POST.get("description", "").strip()
        if not name or not desc:
            messages.error(request, "Skill name and description are required.")
        else:
            slug = slugify(name)[:80] or "skill"
            LearningSkill.objects.update_or_create(
                slug=slug,
                defaults={
                    "name": name,
                    "short_label": name[:40],
                    "icon_label": request.POST.get("icon_label", name[:2]).strip()[:8],
                    "description": desc,
                    "level": request.POST.get("level", "Beginner").strip(),
                    "duration": request.POST.get("duration", "4 Weeks").strip(),
                    "prerequisites": request.POST.get("prerequisites", "").strip(),
                    "what_you_learn": request.POST.get("what_you_learn", "").strip(),
                    "is_published": True,
                },
            )
            messages.success(request, f"Saved skill '{name}'.")
        return redirect("adminapp:skills")

    ctx["skills"] = LearningSkill.objects.prefetch_related("resources", "courses").order_by("display_order", "name")
    ctx["levels"] = ["Beginner", "Intermediate", "Advanced"]
    return render(request, "adminapp/skills.html", ctx)
