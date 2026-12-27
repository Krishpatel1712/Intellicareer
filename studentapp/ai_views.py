"""HTML Dashboard Views for IntelliTalent AI Student Modules."""

from __future__ import annotations

import json
from pathlib import Path

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accountapp.models import Opportunity

from .ai_services import (
    compute_job_market_insights,
    evaluate_interview_answer,
    evaluate_resume,
    extract_document_text,
    generate_mock_questions,
    parse_resume_text,
    recommend_careers,
    recommend_courses,
    recommend_jobs,
    transcribe_audio_with_whisper,
    verify_certificate_document,
)
from .api_views import _student_combined_skills
from .models import (
    CareerRecommendation,
    Certificate,
    CertificateVerification,
    CourseRecommendation,
    MockInterviewAnswer,
    MockInterviewQuestion,
    MockInterviewSession,
    ResumeAnalysis,
    UploadedResume,
)
from .views import _base_context, student_required


@student_required
def ai_resume_analyzer_view(request):
    ctx = _base_context(request, "ai_resume")
    if request.method == "POST":
        action = request.POST.get("action", "upload")
        if action == "upload":
            f = request.FILES.get("file")
            if not f:
                messages.error(request, "Please choose a PDF, DOCX, or TXT resume.")
            elif Path(f.name).suffix.lower() not in {".pdf", ".docx", ".txt"}:
                messages.error(request, "Only PDF, DOCX, and TXT files are supported.")
            elif f.size > 5 * 1024 * 1024:
                messages.error(request, "File size must be 5 MB or less.")
            else:
                raw = f.read()
                f.seek(0)
                text, method = extract_document_text(f.name, raw)
                parsed = parse_resume_text(text, f.name)
                UploadedResume.objects.filter(user=request.user, is_current=True).update(is_current=False)
                UploadedResume.objects.create(
                    user=request.user,
                    file=f,
                    original_filename=f.name,
                    file_type=Path(f.name).suffix.lstrip(".").lower(),
                    file_size_bytes=f.size,
                    extraction_method=method,
                    extracted_text=text,
                    parsed_data=parsed,
                    is_current=True,
                )
                messages.success(request, f"Resume uploaded and parsed using {method}.")
                return redirect("studentapp:ai_resume")

        elif action == "analyze":
            resume_obj = UploadedResume.objects.filter(user=request.user, is_current=True).first()
            if not resume_obj:
                messages.error(request, "Upload a resume first.")
            else:
                job_id = request.POST.get("target_opportunity") or None
                target_job = Opportunity.objects.filter(pk=job_id, is_active=True).first() if job_id else None
                eval_res = evaluate_resume(resume_obj.parsed_data, resume_obj.extracted_text, target_job=target_job)
                ResumeAnalysis.objects.create(
                    user=request.user,
                    uploaded_resume=resume_obj,
                    target_opportunity=target_job,
                    **eval_res,
                )
                messages.success(request, f"Resume scored {eval_res['overall_score']}/100!")
                return redirect("studentapp:ai_resume")

        elif action == "update_parsed":
            resume_obj = UploadedResume.objects.filter(user=request.user, is_current=True).first()
            if resume_obj:
                pd_copy = dict(resume_obj.parsed_data or {})
                pd_copy["name"] = request.POST.get("p_name", "").strip()
                pd_copy["email"] = request.POST.get("p_email", "").strip()
                pd_copy["phone"] = request.POST.get("p_phone", "").strip()
                pd_copy["technical_skills"] = [s.strip() for s in request.POST.get("p_skills", "").split(",") if s.strip()]
                pd_copy["soft_skills"] = [s.strip() for s in request.POST.get("p_soft", "").split(",") if s.strip()]
                resume_obj.parsed_data = pd_copy
                resume_obj.save(update_fields=["parsed_data", "updated_at"])
                messages.success(request, "Extracted resume fields updated.")
                return redirect("studentapp:ai_resume")

    ctx.update({
        "current_resume": UploadedResume.objects.filter(user=request.user, is_current=True).first(),
        "resume_history": UploadedResume.objects.filter(user=request.user)[:6],
        "analyses": ResumeAnalysis.objects.filter(user=request.user).select_related("target_opportunity")[:6],
        "jobs": Opportunity.objects.filter(is_active=True),
    })
    return render(request, "studentapp/ai_resume.html", ctx)


@student_required
def ai_recommendations_view(request):
    ctx = _base_context(request, "ai_recommendations")
    skills = _student_combined_skills(request.user)
    latest_resume = UploadedResume.objects.filter(user=request.user, is_current=True).first()
    text = latest_resume.extracted_text if latest_resume else ""

    if request.method == "POST":
        raw_skills = request.POST.get("skills", "").strip()
        picked_skills = [s.strip() for s in raw_skills.split(",") if s.strip()] if raw_skills else skills
        careers = recommend_careers(picked_skills, text)
        CareerRecommendation.objects.create(
            user=request.user,
            input_skills=", ".join(picked_skills),
            recommendations=careers,
        )
        top_gaps = careers[0]["skill_gaps"] if careers else picked_skills
        courses = recommend_courses(top_gaps or picked_skills)
        CourseRecommendation.objects.create(
            user=request.user,
            career_target=careers[0]["role"] if careers else "",
            missing_skills=top_gaps,
            courses=courses,
        )
        messages.success(request, "Generated fresh AI career path and course recommendations!")
        return redirect("studentapp:ai_recommendations")

    job_recs = recommend_jobs(text, skills, Opportunity.objects.filter(is_active=True))[:6]
    latest_career = CareerRecommendation.objects.filter(user=request.user).first()
    latest_courses = CourseRecommendation.objects.filter(user=request.user).first()
    ctx.update({
        "student_skills": skills,
        "job_recs": job_recs,
        "career_rec": latest_career,
        "course_rec": latest_courses,
    })
    return render(request, "studentapp/ai_recommendations.html", ctx)


@student_required
def job_insights_view(request):
    ctx = _base_context(request, "job_insights")
    insights = compute_job_market_insights()
    ctx["insights_json"] = json.dumps(insights)
    ctx["insights"] = insights
    return render(request, "studentapp/job_insights.html", ctx)


@student_required
def mock_interview_view(request):
    ctx = _base_context(request, "mock_interview")
    if request.method == "POST":
        role = request.POST.get("job_role", "").strip()
        desc = request.POST.get("job_description", "").strip()
        count = max(3, min(5, int(request.POST.get("question_count", 5) or 5)))
        if not role:
            messages.error(request, "Please enter a target job role.")
        else:
            qs, provider = generate_mock_questions(role, desc, count)
            sess = MockInterviewSession.objects.create(
                user=request.user,
                job_role=role,
                job_description=desc,
                question_count=len(qs),
                generation_provider=provider,
            )
            for idx, q in enumerate(qs, start=1):
                MockInterviewQuestion.objects.create(
                    session=sess,
                    order=idx,
                    topic=q.get("topic", "Technical"),
                    question_text=q["question_text"],
                    expected_keywords=q.get("expected_keywords", []),
                )
            return redirect("studentapp:mock_interview_session", session_id=sess.id)

    ctx["sessions"] = MockInterviewSession.objects.filter(user=request.user)
    return render(request, "studentapp/mock_interview.html", ctx)


@student_required
def mock_interview_session_view(request, session_id: int):
    ctx = _base_context(request, "mock_interview")
    session = get_object_or_404(MockInterviewSession, pk=session_id, user=request.user)
    questions = list(session.questions.select_related("answer"))
    next_q = next((q for q in questions if not hasattr(q, "answer")), None)

    if request.method == "POST" and next_q:
        transcript = request.POST.get("transcript", "").strip()
        audio_file = request.FILES.get("audio_file")
        video_file = request.FILES.get("video_file")
        provider = "Written Response"
        if audio_file and not transcript:
            raw = audio_file.read()
            audio_file.seek(0)
            transcript, provider = transcribe_audio_with_whisper(raw, audio_file.name)
            if not transcript:
                messages.warning(request, provider)
        eval_res = evaluate_interview_answer(next_q.question_text, next_q.expected_keywords, transcript)
        MockInterviewAnswer.objects.create(
            question=next_q,
            audio_file=audio_file,
            video_file=video_file,
            transcript=transcript,
            transcription_provider=provider,
            **eval_res,
        )
        answered = MockInterviewAnswer.objects.filter(question__session=session)
        if answered.count() >= len(questions):
            avg = round(sum(float(a.overall_score or 0) for a in answered) / answered.count(), 1)
            session.status = MockInterviewSession.STATUS_COMPLETED
            session.overall_score = avg
            session.completed_at = timezone.now()
            session.summary_feedback = f"Completed {answered.count()} questions with an average transparent rubric score of {avg}/100."
            session.save()
        messages.success(request, f"Answer scored {eval_res['overall_score']}/100!")
        return redirect("studentapp:mock_interview_session", session_id=session.id)

    ctx.update({"session": session, "questions": questions, "next_question": next_q})
    return render(request, "studentapp/mock_interview_session.html", ctx)


@student_required
def certificate_verification_view(request):
    ctx = _base_context(request, "certificates")
    allowed_exts = {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp"}
    if request.method == "POST":
        f = request.FILES.get("file")
        if not f:
            messages.error(request, "Please upload a certificate document (PDF, DOCX, or image).")
        elif Path(f.name).suffix.lower() not in allowed_exts:
            messages.error(request, "Only PDF, DOCX, PNG, JPG, JPEG, and WEBP certificate files are allowed.")
        elif f.size > 5 * 1024 * 1024:
            messages.error(request, "Certificate file size must be 5 MB or less.")
        else:
            raw = f.read()
            f.seek(0)
            text, method = extract_document_text(f.name, raw)
            cert = Certificate.objects.create(
                user=request.user,
                file=f,
                original_filename=f.name,
                certificate_id_input=request.POST.get("certificate_id", "").strip(),
                issuer_input=request.POST.get("issuer", "").strip(),
                course_name_input=request.POST.get("course_name", "").strip(),
                extracted_text=text,
                extraction_method=method,
            )
            verdict = verify_certificate_document(
                request.user.get_full_name() or request.user.username,
                text,
                cert.issuer_input,
                cert.course_name_input,
                cert.certificate_id_input,
            )
            CertificateVerification.objects.create(certificate=cert, **verdict)
            messages.success(request, f"Certificate uploaded and scanned ({verdict['status'].replace('_', ' ').title()}). Pending manual admin review.")
            return redirect("studentapp:certificates")

    ctx["certificates"] = Certificate.objects.filter(user=request.user).select_related("verification", "admin_review")
    return render(request, "studentapp/certificates.html", ctx)
