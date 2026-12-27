"""Advanced HTML views for IntelliTalent AI Recruiter modules inside companyapp."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from accountapp.models import Application, Opportunity, UserProfile
from studentapp.models import Assessment, AssessmentQuestion, AssessmentResult
from studentapp.models import MockInterviewSession, StudentSettings
from studentapp.models import Notification as StudentNotification

from .ai_screening import screen_application
from .models import (
    CandidateScreeningScore,
    CommunicationLog,
    Interview,
    InterviewFeedback,
    RecruiterAptitudeAssignment,
    RecruiterNote,
)
from .views import _base_context, company_required


@company_required
def ai_screening_view(request):
    ctx = _base_context(request, "ai_screening")
    if request.method == "POST":
        action = request.POST.get("action", "screen_all")
        if action == "screen_one":
            app_id = request.POST.get("application_id")
            app_obj = get_object_or_404(Application, pk=app_id, opportunity__posted_by=request.user)
            res = screen_application(app_obj)
            CandidateScreeningScore.objects.update_or_create(
                application=app_obj,
                defaults={"company": request.user, "opportunity": app_obj.opportunity, **res},
            )
            messages.success(request, f"Screened {app_obj.full_name}: {res['overall_score']}/100.")
        else:
            apps = Application.objects.filter(opportunity__posted_by=request.user).select_related("opportunity", "applicant")
            count = 0
            for app_obj in apps:
                res = screen_application(app_obj)
                CandidateScreeningScore.objects.update_or_create(
                    application=app_obj,
                    defaults={"company": request.user, "opportunity": app_obj.opportunity, **res},
                )
                count += 1
            messages.success(request, f"Ranked {count} application(s) using explainable TF-IDF & skill scoring.")
        return redirect("companyapp:ai_screening")

    job_slug = request.GET.get("job", "").strip()
    scores = CandidateScreeningScore.objects.filter(company=request.user).select_related("application", "opportunity")
    if job_slug:
        scores = scores.filter(opportunity__slug=job_slug)

    ctx.update({
        "scores": scores,
        "my_jobs": Opportunity.objects.filter(posted_by=request.user),
        "selected_job": job_slug,
    })
    return render(request, "companyapp/ai_screening.html", ctx)


@company_required
def aptitude_tests_view(request):
    ctx = _base_context(request, "aptitude_tests")
    if request.method == "POST":
        action = request.POST.get("action", "create_test")
        if action == "create_test":
            title = request.POST.get("title", "").strip()
            if not title:
                messages.error(request, "Test title is required.")
            else:
                base_slug = slugify(title)[:70] or "aptitude-test"
                slug = base_slug
                n = 1
                while Assessment.objects.filter(slug=slug).exists():
                    slug = f"{base_slug[:60]}-{n}"
                    n += 1
                ass = Assessment.objects.create(
                    slug=slug,
                    title=title,
                    description=request.POST.get("description", "").strip(),
                    difficulty=request.POST.get("difficulty", "Intermediate"),
                    duration_minutes=int(request.POST.get("duration_minutes", 15) or 15),
                )
                opp_id = request.POST.get("opportunity") or None
                opp = Opportunity.objects.filter(pk=opp_id, posted_by=request.user).first() if opp_id else None
                RecruiterAptitudeAssignment.objects.create(
                    company=request.user,
                    assessment=ass,
                    opportunity=opp,
                    category=request.POST.get("category", "Technical Knowledge"),
                    passing_score_pct=int(request.POST.get("passing_score_pct", 60) or 60),
                    is_published=True,
                )
                messages.success(request, f"Created aptitude test '{title}'! Add MCQ questions below.")
                return redirect("companyapp:aptitude_tests")

        elif action == "add_question":
            meta_id = request.POST.get("assignment_id")
            meta = get_object_or_404(RecruiterAptitudeAssignment, pk=meta_id, company=request.user)
            q_text = request.POST.get("question_text", "").strip()
            if q_text:
                AssessmentQuestion.objects.create(
                    assessment=meta.assessment,
                    question_text=q_text,
                    option_a=request.POST.get("option_a", "").strip(),
                    option_b=request.POST.get("option_b", "").strip(),
                    option_c=request.POST.get("option_c", "").strip(),
                    option_d=request.POST.get("option_d", "").strip(),
                    correct_option=request.POST.get("correct_option", "A").upper(),
                    explanation=request.POST.get("explanation", "").strip(),
                    order=meta.assessment.questions.count() + 1,
                )
                messages.success(request, f"Added question to '{meta.assessment.title}'.")
                return redirect("companyapp:aptitude_tests")

        elif action == "toggle_close":
            meta = get_object_or_404(RecruiterAptitudeAssignment, pk=request.POST.get("assignment_id"), company=request.user)
            meta.is_closed = not meta.is_closed
            meta.save(update_fields=["is_closed"])
            messages.success(request, f"Test '{meta.assessment.title}' updated.")
            return redirect("companyapp:aptitude_tests")

    assignments = RecruiterAptitudeAssignment.objects.filter(company=request.user).select_related("assessment", "opportunity")
    ass_ids = [a.assessment_id for a in assignments]
    results = AssessmentResult.objects.filter(assessment_id__in=ass_ids).select_related("user", "assessment")[:20]

    ctx.update({
        "assignments": assignments,
        "results": results,
        "my_jobs": Opportunity.objects.filter(posted_by=request.user),
        "categories": [c[0] for c in RecruiterAptitudeAssignment.CATEGORY_CHOICES],
    })
    return render(request, "companyapp/aptitude_tests.html", ctx)


@company_required
def interview_feedback_view(request, pk: int):
    iv = get_object_or_404(Interview.objects.select_related("student", "opportunity"), pk=pk, company=request.user)
    ctx = _base_context(request, "interviews")
    fb = InterviewFeedback.objects.filter(interview=iv).first()

    if request.method == "POST":
        tech = max(0, min(10, int(request.POST.get("technical_score", 0) or 0)))
        comm = max(0, min(10, int(request.POST.get("communication_score", 0) or 0)))
        prob = max(0, min(10, int(request.POST.get("problem_solving_score", 0) or 0)))
        outcome = request.POST.get("outcome", "Pending")
        comments = request.POST.get("comments", "").strip()
        round_num = max(1, int(request.POST.get("round_number", 1) or 1))
        iv_type = request.POST.get("interview_type", "Technical Interview")

        InterviewFeedback.objects.update_or_create(
            interview=iv,
            defaults={
                "round_number": round_num,
                "interview_type": iv_type,
                "technical_score": tech,
                "communication_score": comm,
                "problem_solving_score": prob,
                "outcome": outcome,
                "comments": comments,
            },
        )
        if iv.application and outcome in ("Selected", "Rejected"):
            iv.application.status = outcome
            iv.application.save(update_fields=["status", "updated_at"])
        iv.status = Interview.STATUS_COMPLETED
        iv.save(update_fields=["status", "updated_at"])
        messages.success(request, f"Saved recruiter feedback for {iv.student.get_full_name() or iv.student.username}.")
        return redirect("companyapp:interviews")

    # Show shared AI Mock Interview results (only if candidate allows recruiter visibility)
    can_view_mock = not StudentSettings.objects.filter(user=iv.student, profile_visible_to_recruiters=False).exists()
    mock_sessions = MockInterviewSession.objects.filter(user=iv.student, status="completed")[:3] if can_view_mock else []

    ctx.update({
        "interview": iv,
        "feedback": fb,
        "outcomes": [o[0] for o in InterviewFeedback.OUTCOME_CHOICES],
        "mock_sessions": mock_sessions,
    })
    return render(request, "companyapp/interview_feedback.html", ctx)


@company_required
def communications_view(request):
    ctx = _base_context(request, "communications")
    if request.method == "POST":
        cand_id = request.POST.get("candidate_id")
        cand = get_object_or_404(User, pk=cand_id, profile__role=UserProfile.ROLE_STUDENT)
        comm_type = request.POST.get("comm_type", "Application Update")
        subject = request.POST.get("subject", "").strip()
        message = request.POST.get("message", "").strip()
        if not subject or not message:
            messages.error(request, "Subject and message are required.")
        else:
            email_ok = False
            try:
                send_mail(subject, message, None, [cand.email], fail_silently=True)
                email_ok = True
            except Exception:
                email_ok = False
            CommunicationLog.objects.create(
                company=request.user,
                candidate=cand,
                comm_type=comm_type,
                subject=subject,
                message=message,
                email_sent=email_ok,
            )
            StudentNotification.objects.create(
                user=cand,
                title=f"{comm_type}: {subject}",
                message=message[:240],
                category=StudentNotification.CATEGORY_APPLICATION,
                link_url=reverse("studentapp:notifications"),
            )
            messages.success(request, f"Sent message to {cand.get_full_name() or cand.username}.")
            return redirect("companyapp:communications")

    ctx.update({
        "logs": CommunicationLog.objects.filter(company=request.user).select_related("candidate"),
        "candidates": User.objects.filter(profile__role=UserProfile.ROLE_STUDENT, is_active=True),
        "comm_types": [c[0] for c in CommunicationLog.COMM_CHOICES],
    })
    return render(request, "companyapp/communications.html", ctx)


@company_required
@require_POST
def add_recruiter_note_view(request, user_id: int):
    cand = get_object_or_404(User, pk=user_id, profile__role=UserProfile.ROLE_STUDENT)
    text = request.POST.get("note", "").strip()
    if text:
        RecruiterNote.objects.create(company=request.user, candidate=cand, note=text)
        messages.success(request, "Private recruiter note saved.")
    return redirect("companyapp:candidate_detail", user_id=user_id)
