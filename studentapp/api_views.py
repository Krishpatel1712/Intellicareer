"""Django REST Framework API Views for IntelliTalent AI Student Module.

Enforces IsStudent permission strictly across all student-owned endpoints.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from accountapp.models import Application, Opportunity, UserProfile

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
from .models import (
    Assessment,
    AssessmentResult,
    CareerRecommendation,
    Certificate,
    CertificateVerification,
    CourseRecommendation,
    Education,
    Experience,
    MockInterviewAnswer,
    MockInterviewQuestion,
    MockInterviewSession,
    Notification,
    Project,
    ResumeAnalysis,
    Skill,
    StudentDetails,
    UploadedResume,
)
from .serializers import (
    ApplicationSerializer,
    AssessmentQuestionPublicSerializer,
    AssessmentResultSerializer,
    AssessmentSerializer,
    CareerRecommendationSerializer,
    CertificateSerializer,
    CourseRecommendationSerializer,
    EducationSerializer,
    ExperienceSerializer,
    MockInterviewSessionSerializer,
    NotificationSerializer,
    OpportunitySerializer,
    ProjectSerializer,
    ResumeAnalysisSerializer,
    SkillSerializer,
    StudentProfileSerializer,
    UploadedResumeSerializer,
)


class IsStudentUser(permissions.BasePermission):
    """Allow access strictly to authenticated users with verified Student role."""

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.is_superuser or request.user.is_staff:
            return False
        profile = UserProfile.objects.filter(user=request.user).first()
        return bool(profile and profile.role == UserProfile.ROLE_STUDENT)


def _student_combined_skills(user) -> list[str]:
    skills: list[str] = []
    profile = UserProfile.objects.filter(user=user).first()
    if profile and profile.skills:
        skills.extend(profile.skill_list)
    skills.extend(Skill.objects.filter(user=user).values_list("name", flat=True))
    latest_resume = UploadedResume.objects.filter(user=user, is_current=True).first()
    if latest_resume and isinstance(latest_resume.parsed_data, dict):
        skills.extend(latest_resume.parsed_data.get("technical_skills", []))
    return list(dict.fromkeys(s.strip() for s in skills if s and s.strip()))


# ---------------------------------------------------------------------------
# Profile & Structured Portfolio CRUD ViewSets
# ---------------------------------------------------------------------------
@api_view(["GET", "PATCH"])
@permission_classes([IsStudentUser])
def api_student_profile(request):
    details, _ = StudentDetails.objects.get_or_create(user=request.user)
    if request.method == "PATCH":
        serializer = StudentProfileSerializer(details, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    return Response(StudentProfileSerializer(details).data)


class _OwnedStudentViewSet(viewsets.ModelViewSet):
    permission_classes = [IsStudentUser]

    def get_queryset(self):
        return self.model.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class SkillViewSet(_OwnedStudentViewSet):
    model = Skill
    serializer_class = SkillSerializer


class EducationViewSet(_OwnedStudentViewSet):
    model = Education
    serializer_class = EducationSerializer


class ExperienceViewSet(_OwnedStudentViewSet):
    model = Experience
    serializer_class = ExperienceSerializer


class ProjectViewSet(_OwnedStudentViewSet):
    model = Project
    serializer_class = ProjectSerializer


# ---------------------------------------------------------------------------
# Jobs & Applications
# ---------------------------------------------------------------------------
@api_view(["GET"])
@permission_classes([IsStudentUser])
def api_jobs_list(request):
    qs = Opportunity.objects.filter(is_active=True).select_related("category")
    q = request.GET.get("q", "").strip()
    location = request.GET.get("location", "").strip()
    opp_type = request.GET.get("type", "").strip()
    work_mode = request.GET.get("work_mode", "").strip()
    category = request.GET.get("category", "").strip()

    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(company__icontains=q) | Q(skills__icontains=q) | Q(description__icontains=q))
    if location:
        qs = qs.filter(Q(location__icontains=location) | Q(work_mode__icontains=location))
    if opp_type in ("job", "internship"):
        qs = qs.filter(opportunity_type=opp_type)
    if work_mode:
        qs = qs.filter(work_mode__iexact=work_mode)
    if category:
        qs = qs.filter(category__slug=category)

    return Response(OpportunitySerializer(qs[:50], many=True).data)


@api_view(["GET", "POST"])
@permission_classes([IsStudentUser])
def api_applications(request):
    if request.method == "POST":
        opp_id = request.data.get("opportunity")
        opp = get_object_or_404(Opportunity, pk=opp_id, is_active=True)
        if Application.objects.filter(opportunity=opp, applicant=request.user).exists():
            return Response({"detail": "Duplicate application prevented."}, status=status.HTTP_409_CONFLICT)
        app_obj = Application.objects.create(
            opportunity=opp,
            applicant=request.user,
            full_name=request.data.get("full_name") or request.user.get_full_name() or request.user.username,
            email=request.data.get("email") or request.user.email,
            note=request.data.get("note", ""),
            status="Applied",
        )
        Notification.objects.create(
            user=request.user,
            title=f"Application Submitted: {opp.title}",
            message=f"Your application to {opp.company} was recorded.",
            category=Notification.CATEGORY_APPLICATION,
        )
        return Response(ApplicationSerializer(app_obj).data, status=status.HTTP_201_CREATED)

    apps = Application.objects.filter(applicant=request.user).select_related("opportunity")
    return Response(ApplicationSerializer(apps, many=True).data)


# ---------------------------------------------------------------------------
# AI Resume Upload, Parsing & Explainable Scoring
# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
@permission_classes([IsStudentUser])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def api_resumes(request):
    if request.method == "POST":
        uploaded = request.FILES.get("file")
        if not uploaded:
            return Response({"detail": "Attach a PDF or DOCX resume file."}, status=status.HTTP_400_BAD_REQUEST)
        ext = Path(uploaded.name).suffix.lower()
        if ext not in {".pdf", ".docx", ".txt"}:
            return Response({"detail": "Only PDF, DOCX, and TXT resumes are allowed."}, status=status.HTTP_400_BAD_REQUEST)
        if uploaded.size > 5 * 1024 * 1024:
            return Response({"detail": "Resume file must be <= 5 MB."}, status=status.HTTP_400_BAD_REQUEST)

        raw_bytes = uploaded.read()
        uploaded.seek(0)
        text, method = extract_document_text(uploaded.name, raw_bytes)
        parsed = parse_resume_text(text, uploaded.name)

        UploadedResume.objects.filter(user=request.user, is_current=True).update(is_current=False)
        obj = UploadedResume.objects.create(
            user=request.user,
            file=uploaded,
            original_filename=uploaded.name,
            file_type=ext.lstrip("."),
            file_size_bytes=uploaded.size,
            extraction_method=method,
            extracted_text=text,
            parsed_data=parsed,
            is_current=True,
        )
        return Response(UploadedResumeSerializer(obj).data, status=status.HTTP_201_CREATED)

    resumes = UploadedResume.objects.filter(user=request.user)
    return Response(UploadedResumeSerializer(resumes, many=True).data)


@api_view(["POST", "GET"])
@permission_classes([IsStudentUser])
def api_resume_analyze(request):
    if request.method == "GET":
        analyses = ResumeAnalysis.objects.filter(user=request.user).select_related("target_opportunity")
        return Response(ResumeAnalysisSerializer(analyses, many=True).data)

    resume_id = request.data.get("uploaded_resume")
    if resume_id:
        res_obj = get_object_or_404(UploadedResume, pk=resume_id, user=request.user)
    else:
        res_obj = UploadedResume.objects.filter(user=request.user, is_current=True).first()
        if not res_obj:
            return Response({"detail": "Upload a resume first before running analysis."}, status=status.HTTP_400_BAD_REQUEST)

    target_job = None
    job_id = request.data.get("target_opportunity")
    if job_id:
        target_job = get_object_or_404(Opportunity, pk=job_id, is_active=True)

    result = evaluate_resume(res_obj.parsed_data, res_obj.extracted_text, target_job=target_job)
    analysis = ResumeAnalysis.objects.create(
        user=request.user,
        uploaded_resume=res_obj,
        target_opportunity=target_job,
        **result,
    )
    return Response(ResumeAnalysisSerializer(analysis).data, status=status.HTTP_201_CREATED)


# ---------------------------------------------------------------------------
# Aptitude Tests (Answer-key protected!)
# ---------------------------------------------------------------------------
@api_view(["GET"])
@permission_classes([IsStudentUser])
def api_assessments(request):
    return Response(AssessmentSerializer(Assessment.objects.all(), many=True).data)


@api_view(["GET", "POST"])
@permission_classes([IsStudentUser])
def api_assessment_detail(request, slug: str):
    ass = get_object_or_404(Assessment, slug=slug)
    questions = list(ass.questions.all())

    if request.method == "POST":
        answers = request.data.get("answers", {})
        if not isinstance(answers, dict):
            return Response({"detail": "answers must be an object mapping question id to A/B/C/D."}, status=400)
        score = 0
        for q in questions:
            if str(answers.get(str(q.id), "")).upper() == q.correct_option:
                score += 1
        total = len(questions)
        pct = round((score / total) * 100.0, 1) if total else 0.0
        res_obj = AssessmentResult.objects.create(
            user=request.user,
            assessment=ass,
            score=score,
            total_questions=total,
            percentage=pct,
            answers_json=answers,
        )
        return Response(AssessmentResultSerializer(res_obj).data, status=status.HTTP_201_CREATED)

    return Response({
        "assessment": AssessmentSerializer(ass).data,
        "questions": AssessmentQuestionPublicSerializer(questions, many=True).data,
    })


# ---------------------------------------------------------------------------
# AI Job, Career & Course Recommendations + Market Insights
# ---------------------------------------------------------------------------
@api_view(["GET"])
@permission_classes([IsStudentUser])
def api_job_recommendations(request):
    skills = _student_combined_skills(request.user)
    latest_resume = UploadedResume.objects.filter(user=request.user, is_current=True).first()
    text = latest_resume.extracted_text if latest_resume else ""
    opps = Opportunity.objects.filter(is_active=True)
    recs = recommend_jobs(text, skills, opps)
    return Response({"student_skills": skills, "recommendations": recs})


@api_view(["GET", "POST"])
@permission_classes([IsStudentUser])
def api_career_recommendations(request):
    if request.method == "GET":
        history = CareerRecommendation.objects.filter(user=request.user)[:10]
        return Response(CareerRecommendationSerializer(history, many=True).data)

    raw_skills = request.data.get("skills")
    skills = (
        [s.strip() for s in raw_skills.split(",") if s.strip()]
        if isinstance(raw_skills, str)
        else (raw_skills if isinstance(raw_skills, list) else _student_combined_skills(request.user))
    )
    recs = recommend_careers(skills)
    saved = CareerRecommendation.objects.create(
        user=request.user,
        input_skills=", ".join(skills),
        recommendations=recs,
    )
    return Response(CareerRecommendationSerializer(saved).data, status=status.HTTP_201_CREATED)


@api_view(["GET", "POST"])
@permission_classes([IsStudentUser])
def api_course_recommendations(request):
    if request.method == "GET":
        history = CourseRecommendation.objects.filter(user=request.user)[:10]
        return Response(CourseRecommendationSerializer(history, many=True).data)

    target_career = request.data.get("career_target", "")
    missing = request.data.get("missing_skills")
    if not isinstance(missing, list) or not missing:
        missing = _student_combined_skills(request.user) or ["Python", "Django", "SQL"]
    courses = recommend_courses(missing)
    saved = CourseRecommendation.objects.create(
        user=request.user,
        career_target=target_career,
        missing_skills=missing,
        courses=courses,
    )
    return Response(CourseRecommendationSerializer(saved).data, status=status.HTTP_201_CREATED)


@api_view(["GET"])
@permission_classes([IsStudentUser])
def api_job_insights(request):
    return Response(compute_job_market_insights())


# ---------------------------------------------------------------------------
# AI Mock Interviews
# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
@permission_classes([IsStudentUser])
def api_mock_interviews(request):
    if request.method == "POST":
        job_role = request.data.get("job_role", "").strip()
        job_desc = request.data.get("job_description", "").strip()
        count = max(3, min(8, int(request.data.get("question_count", 5) or 5)))
        if not job_role:
            return Response({"detail": "job_role is required."}, status=400)
        q_list, provider = generate_mock_questions(job_role, job_desc, count)
        session = MockInterviewSession.objects.create(
            user=request.user,
            job_role=job_role,
            job_description=job_desc,
            question_count=len(q_list),
            generation_provider=provider,
        )
        for idx, q in enumerate(q_list, start=1):
            MockInterviewQuestion.objects.create(
                session=session,
                order=idx,
                topic=q.get("topic", "Technical"),
                question_text=q["question_text"],
                expected_keywords=q.get("expected_keywords", []),
            )
        return Response(MockInterviewSessionSerializer(session).data, status=status.HTTP_201_CREATED)

    sessions = MockInterviewSession.objects.filter(user=request.user).prefetch_related("questions__answer")
    return Response(MockInterviewSessionSerializer(sessions, many=True).data)


@api_view(["POST"])
@permission_classes([IsStudentUser])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def api_mock_answer(request, question_id: int):
    question = get_object_or_404(MockInterviewQuestion, pk=question_id, session__user=request.user)
    if MockInterviewAnswer.objects.filter(question=question).exists():
        return Response({"detail": "Answer already submitted for this question."}, status=409)

    transcript = request.data.get("transcript", "").strip()
    transcription_provider = "Written Response"
    audio_file = request.FILES.get("audio_file")
    video_file = request.FILES.get("video_file")
    if audio_file and not transcript:
        audio_bytes = audio_file.read()
        audio_file.seek(0)
        transcript, transcription_provider = transcribe_audio_with_whisper(audio_bytes, audio_file.name)

    evaluation = evaluate_interview_answer(question.question_text, question.expected_keywords, transcript)
    ans = MockInterviewAnswer.objects.create(
        question=question,
        audio_file=audio_file,
        video_file=video_file,
        transcript=transcript,
        transcription_provider=transcription_provider,
        **evaluation,
    )

    session = question.session
    answered = MockInterviewAnswer.objects.filter(question__session=session)
    if answered.count() >= session.questions.count():
        avg_score = round(sum(float(a.overall_score or 0) for a in answered) / answered.count(), 1)
        session.status = MockInterviewSession.STATUS_COMPLETED
        session.overall_score = avg_score
        session.completed_at = timezone.now()
        session.summary_feedback = f"Completed {answered.count()} questions with average score {avg_score}/100."
        session.save()

    return Response(MockInterviewSessionSerializer(session).data, status=status.HTTP_201_CREATED)


# ---------------------------------------------------------------------------
# Certificate Verification & Notifications
# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
@permission_classes([IsStudentUser])
@parser_classes([MultiPartParser, FormParser])
def api_certificates(request):
    if request.method == "POST":
        f = request.FILES.get("file")
        if not f:
            return Response({"detail": "Attach a certificate file."}, status=400)
        raw_bytes = f.read()
        f.seek(0)
        text, method = extract_document_text(f.name, raw_bytes)
        cert = Certificate.objects.create(
            user=request.user,
            file=f,
            original_filename=f.name,
            certificate_id_input=request.data.get("certificate_id", "").strip(),
            issuer_input=request.data.get("issuer", "").strip(),
            course_name_input=request.data.get("course_name", "").strip(),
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
        return Response(CertificateSerializer(cert).data, status=status.HTTP_201_CREATED)

    certs = Certificate.objects.filter(user=request.user).select_related("verification")
    return Response(CertificateSerializer(certs, many=True).data)


@api_view(["GET"])
@permission_classes([IsStudentUser])
def api_notifications(request):
    notifs = Notification.objects.filter(user=request.user)
    return Response({
        "unread_count": notifs.filter(is_read=False).count(),
        "results": NotificationSerializer(notifs[:50], many=True).data,
    })
