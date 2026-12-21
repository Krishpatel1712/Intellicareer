"""Centralized DRF API views for IntelliTalent AI Engine (/ai/api/).

Enforces strict role-based permissions, ownership scoping, file validation,
and per-user throttling across all AI services.
"""

from __future__ import annotations

from pathlib import Path

from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.decorators import api_view, parser_classes, permission_classes, throttle_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from accountapp.models import Application, Opportunity, UserProfile
from companyapp.models import CandidateScreeningScore
from studentapp.models import (
    CareerRecommendation,
    CourseRecommendation,
    MockInterviewQuestion,
    MockInterviewSession,
    ResumeAnalysis,
    Skill,
    StudentSettings,
    UploadedResume,
)

from .models import InterviewPerformanceReport, JobDescriptionAnalysis, SkillGapAnalysis
from .serializers import (
    InterviewPerformanceReportSerializer,
    JobDescriptionAnalysisSerializer,
    SkillGapAnalysisSerializer,
)
from .services import (
    analyze_job_description,
    analyze_skill_gap,
    compute_job_market_insights,
    evaluate_interview_answer,
    evaluate_resume,
    extract_document_text,
    generate_interview_report,
    generate_mock_questions,
    get_ai_capabilities,
    match_candidate_to_job,
    normalize_skill_list,
    parse_resume_text,
    rank_applications,
    recommend_careers,
    recommend_courses,
    recommend_jobs,
    transcribe_audio_with_whisper,
    validate_audio_upload,
)


class AIBurstThrottle(UserRateThrottle):
    scope = "ai_burst"


class AIHeavyThrottle(UserRateThrottle):
    scope = "ai_heavy"


class IsStudentRole(permissions.BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated or request.user.is_staff or request.user.is_superuser:
            return False
        p = UserProfile.objects.filter(user=request.user).first()
        return bool(p and p.role == UserProfile.ROLE_STUDENT)


class IsRecruiterRole(permissions.BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated or request.user.is_staff or request.user.is_superuser:
            return False
        p = UserProfile.objects.filter(user=request.user).first()
        return bool(p and p.role == UserProfile.ROLE_RECRUITER)


def _combined_student_skills(user) -> list[str]:
    skills: list[str] = []
    profile = UserProfile.objects.filter(user=user).first()
    if profile and profile.skills:
        skills.extend(profile.skill_list)
    skills.extend(Skill.objects.filter(user=user).values_list("name", flat=True))
    res = UploadedResume.objects.filter(user=user, is_current=True).first()
    if res and isinstance(res.parsed_data, dict):
        skills.extend(res.parsed_data.get("technical_skills", []))
    return normalize_skill_list(skills)


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_capabilities(request):
    return Response(get_ai_capabilities())


# 1. Resume Parsing & Scoring (Student)
@api_view(["POST"])
@permission_classes([IsStudentRole])
@parser_classes([MultiPartParser, FormParser])
@throttle_classes([AIHeavyThrottle])
def api_parse_resume(request):
    f = request.FILES.get("file")
    if not f:
        return Response({"error": "Upload a PDF, DOCX, TXT, or image resume under key 'file'."}, status=400)
    ext = Path(f.name).suffix.lower()
    if ext not in {".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg", ".webp"}:
        return Response({"error": f"Unsupported file extension '{ext}'."}, status=400)
    if f.size > 5 * 1024 * 1024:
        return Response({"error": "Resume file must be 5 MB or less."}, status=400)

    raw = f.read()
    f.seek(0)
    text, method = extract_document_text(f.name, raw)
    parsed = parse_resume_text(text, f.name)
    UploadedResume.objects.filter(user=request.user, is_current=True).update(is_current=False)
    obj = UploadedResume.objects.create(
        user=request.user,
        file=f,
        original_filename=f.name,
        file_type=ext.lstrip("."),
        file_size_bytes=f.size,
        extraction_method=method,
        extracted_text=text,
        parsed_data=parsed,
        is_current=True,
    )
    return Response(
        {"id": obj.id, "filename": obj.original_filename, "extraction_method": method, "parsed_data": parsed},
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([IsStudentRole])
@throttle_classes([AIBurstThrottle])
def api_score_resume(request):
    resume_id = request.data.get("resume_id")
    if resume_id:
        resume_obj = get_object_or_404(UploadedResume, pk=resume_id, user=request.user)
    else:
        resume_obj = UploadedResume.objects.filter(user=request.user, is_current=True).first()
    if not resume_obj:
        return Response({"error": "Upload a resume first."}, status=400)
    job_id = request.data.get("opportunity_id")
    target_job = Opportunity.objects.filter(pk=job_id, is_active=True).first() if job_id else None
    result = evaluate_resume(resume_obj.parsed_data, resume_obj.extracted_text, target_job=target_job)
    analysis = ResumeAnalysis.objects.create(
        user=request.user,
        uploaded_resume=resume_obj,
        target_opportunity=target_job,
        **result,
    )
    return Response({"analysis_id": analysis.id, **result})


# 2. Job Description Analysis (Recruiter)
@api_view(["GET", "POST", "PATCH"])
@permission_classes([IsRecruiterRole])
@throttle_classes([AIBurstThrottle])
def api_jd_analysis(request, opportunity_id: int):
    opp = get_object_or_404(Opportunity, pk=opportunity_id, posted_by=request.user)
    if request.method == "GET":
        obj = JobDescriptionAnalysis.objects.filter(opportunity=opp).first()
        if not obj:
            return Response({"error": "No JD analysis yet. POST to generate one."}, status=404)
        return Response(JobDescriptionAnalysisSerializer(obj).data)

    if request.method == "PATCH":
        obj = get_object_or_404(JobDescriptionAnalysis, opportunity=opp)
        serializer = JobDescriptionAnalysisSerializer(obj, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save(reviewed_by_recruiter=True)
            return Response(serializer.data)
        return Response(serializer.errors, status=400)

    extracted = analyze_job_description(
        title=opp.title,
        description=opp.description,
        responsibilities=opp.responsibilities,
        required_skills=opp.skills,
        qualification=opp.qualification,
        experience=opp.experience,
    )
    obj, _ = JobDescriptionAnalysis.objects.update_or_create(
        opportunity=opp,
        defaults={"analyzed_by": request.user, **extracted},
    )
    return Response(JobDescriptionAnalysisSerializer(obj).data)


# 3. Resume-to-Job Matching (Student)
@api_view(["POST"])
@permission_classes([IsStudentRole])
@throttle_classes([AIBurstThrottle])
def api_match_job(request):
    opp = get_object_or_404(Opportunity, pk=request.data.get("opportunity_id"), is_active=True)
    skills = _combined_student_skills(request.user)
    res = UploadedResume.objects.filter(user=request.user, is_current=True).first()
    profile = UserProfile.objects.filter(user=request.user).first()
    cand_text = res.extracted_text if res else ""
    edu_text = profile.degree if profile else ""
    result = match_candidate_to_job(
        candidate_text=cand_text,
        candidate_skills=skills,
        job_title=opp.title,
        job_skills=opp.skill_list,
        job_description=f"{opp.description} {opp.requirements}",
        job_qualification=opp.qualification,
        candidate_education=edu_text,
        candidate_experience_text=cand_text,
    )
    return Response({"opportunity_id": opp.id, "job_title": opp.title, **result})


# 4. Skill Gap Analysis (Student)
@api_view(["GET", "POST"])
@permission_classes([IsStudentRole])
@throttle_classes([AIBurstThrottle])
def api_skill_gap(request):
    if request.method == "GET":
        rows = SkillGapAnalysis.objects.filter(user=request.user)[:12]
        return Response(SkillGapAnalysisSerializer(rows, many=True).data)

    opp_id = request.data.get("opportunity_id")
    opp = Opportunity.objects.filter(pk=opp_id, is_active=True).first() if opp_id else None
    target_role = (request.data.get("target_role") or (opp.title if opp else "")).strip()
    req_skills = request.data.get("required_skills") or (opp.skill_list if opp else [])
    if not req_skills:
        return Response({"error": "Provide opportunity_id or required_skills."}, status=400)
    cand_skills = _combined_student_skills(request.user)
    result = analyze_skill_gap(cand_skills, req_skills, target_role=target_role)
    obj = SkillGapAnalysis.objects.create(
        user=request.user,
        opportunity=opp,
        **result,
    )
    return Response(SkillGapAnalysisSerializer(obj).data, status=status.HTTP_201_CREATED)


# 5. Candidate Ranking (Recruiter)
@api_view(["POST"])
@permission_classes([IsRecruiterRole])
@throttle_classes([AIBurstThrottle])
def api_rank_candidates(request, opportunity_id: int):
    opp = get_object_or_404(Opportunity, pk=opportunity_id, posted_by=request.user)
    apps = Application.objects.filter(opportunity=opp).select_related("opportunity", "applicant")
    ranked = rank_applications(apps)
    for row in ranked:
        app_obj = apps.get(pk=row["application_id"])
        fields = {k: v for k, v in row.items() if k not in {"application_id", "candidate_name"}}
        CandidateScreeningScore.objects.update_or_create(
            application=app_obj,
            defaults={"company": request.user, "opportunity": opp, **fields},
        )
    return Response({"opportunity_id": opp.id, "job_title": opp.title, "ranked_candidates": ranked})


# 6. Job, Career & Course Recommendations (Student)
@api_view(["GET"])
@permission_classes([IsStudentRole])
@throttle_classes([AIBurstThrottle])
def api_recommend_jobs(request):
    skills = _combined_student_skills(request.user)
    res = UploadedResume.objects.filter(user=request.user, is_current=True).first()
    text = res.extracted_text if res else ""
    recs = recommend_jobs(text, skills, Opportunity.objects.filter(is_active=True))
    return Response({"count": len(recs), "recommendations": recs})


@api_view(["POST"])
@permission_classes([IsStudentRole])
@throttle_classes([AIBurstThrottle])
def api_recommend_careers(request):
    raw_skills = request.data.get("skills")
    skills = normalize_skill_list(raw_skills) if raw_skills else _combined_student_skills(request.user)
    res = UploadedResume.objects.filter(user=request.user, is_current=True).first()
    recs = recommend_careers(skills, res.extracted_text if res else "")
    CareerRecommendation.objects.create(user=request.user, input_skills=", ".join(skills), recommendations=recs)
    return Response({"recommendations": recs})


@api_view(["POST"])
@permission_classes([IsStudentRole])
@throttle_classes([AIBurstThrottle])
def api_recommend_courses(request):
    target_role = str(request.data.get("target_role", "")).strip()
    skills = request.data.get("skills") or _combined_student_skills(request.user)
    courses = recommend_courses(skills, target_role=target_role)
    CourseRecommendation.objects.create(
        user=request.user,
        career_target=target_role,
        missing_skills=normalize_skill_list(skills),
        courses=courses,
    )
    return Response({"courses": courses})


# 7. Mock Interview Generation, Answer Evaluation, Audio Transcription & Report
@api_view(["POST"])
@permission_classes([IsStudentRole])
@throttle_classes([AIHeavyThrottle])
def api_generate_questions(request):
    role = str(request.data.get("job_role", "")).strip()
    if not role:
        return Response({"error": "job_role is required."}, status=400)
    desc = str(request.data.get("job_description", "")).strip()
    difficulty = str(request.data.get("difficulty", "Intermediate")).strip()
    category = str(request.data.get("category", "Mixed")).strip()
    count = int(request.data.get("count", 5) or 5)
    prev = list(MockInterviewQuestion.objects.filter(session__user=request.user).values_list("question_text", flat=True))
    qs, provider = generate_mock_questions(
        role, desc, count=count, difficulty=difficulty, category=category,
        skills=_combined_student_skills(request.user), exclude_questions=prev,
    )
    return Response({"provider": provider, "questions": qs})


@api_view(["POST"])
@permission_classes([IsStudentRole])
@throttle_classes([AIBurstThrottle])
def api_evaluate_answer(request):
    q_text = str(request.data.get("question_text", "")).strip()
    transcript = str(request.data.get("transcript", "")).strip()
    expected = request.data.get("expected_keywords", [])
    if not q_text:
        return Response({"error": "question_text is required."}, status=400)
    return Response(evaluate_interview_answer(q_text, expected, transcript, job_role=str(request.data.get("job_role", ""))))


@api_view(["POST"])
@permission_classes([IsStudentRole])
@parser_classes([MultiPartParser, FormParser])
@throttle_classes([AIHeavyThrottle])
def api_transcribe_audio(request):
    f = request.FILES.get("audio")
    if not f:
        return Response({"error": "Upload audio file under key 'audio'."}, status=400)
    ok, err = validate_audio_upload(f.name, f.size)
    if not ok:
        return Response({"error": err}, status=400)
    raw = f.read()
    text, provider = transcribe_audio_with_whisper(raw, f.name)
    if not text:
        return Response({"transcript": "", "provider": provider, "status": "unavailable_or_failed"}, status=200)
    return Response({"transcript": text, "provider": provider, "status": "ok"})


@api_view(["GET", "POST"])
@permission_classes([permissions.IsAuthenticated])
@throttle_classes([AIBurstThrottle])
def api_interview_report(request, session_id: int):
    session = get_object_or_404(MockInterviewSession, pk=session_id)
    profile = UserProfile.objects.filter(user=request.user).first()
    is_owner = session.user_id == request.user.id
    is_authorized_recruiter = bool(
        profile
        and profile.role == UserProfile.ROLE_RECRUITER
        and Application.objects.filter(applicant=session.user, opportunity__posted_by=request.user).exists()
        and not StudentSettings.objects.filter(user=session.user, profile_visible_to_recruiters=False).exists()
    )
    if not (is_owner or is_authorized_recruiter):
        return Response({"error": "Forbidden."}, status=403)

    if request.method == "POST" or not hasattr(session, "performance_report"):
        report_data = generate_interview_report(session)
        obj, _ = InterviewPerformanceReport.objects.update_or_create(
            session=session,
            defaults={k: v for k, v in report_data.items() if k not in {"session_id", "job_role"}},
        )
        return Response(InterviewPerformanceReportSerializer(obj).data)

    return Response(InterviewPerformanceReportSerializer(session.performance_report).data)


# 8. Job Market Insights (Student & Recruiter)
@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
@throttle_classes([AIBurstThrottle])
def api_market_insights(request):
    return Response(compute_job_market_insights(Opportunity.objects.filter(is_active=True)))
