"""DRF REST API views for IntelliTalent AI Recruiter / Company Module.

Strictly enforces IsRecruiterUser permission and object-level ownership.
"""

from __future__ import annotations

from django.core.mail import send_mail
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accountapp.models import Application, Opportunity, UserProfile
from studentapp.models import Assessment, AssessmentQuestion, AssessmentResult
from studentapp.models import Notification as StudentNotification

from .ai_screening import screen_application
from .models import (
    CandidateScreeningScore,
    CommunicationLog,
    CompanyNotification,
    CompanyProfile,
    Interview,
    InterviewFeedback,
    RecruiterAptitudeAssignment,
    RecruiterNote,
)
from .serializers import (
    AssessmentQuestionAdminSerializer,
    CandidateScreeningSerializer,
    CommunicationLogSerializer,
    CompanyNotificationSerializer,
    CompanyProfileSerializer,
    InterviewFeedbackSerializer,
    RecruiterApplicationSerializer,
    RecruiterAptitudeSerializer,
    RecruiterInterviewSerializer,
    RecruiterNoteSerializer,
    RecruiterOpportunitySerializer,
)
from .views import _chart_data_for_company


class IsRecruiterUser(permissions.BasePermission):
    """Allow access strictly to authenticated Company / Recruiter accounts."""

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.is_superuser or request.user.is_staff:
            return False
        profile = UserProfile.objects.filter(user=request.user).first()
        return bool(profile and profile.role == UserProfile.ROLE_RECRUITER)


@api_view(["GET", "PATCH"])
@permission_classes([IsRecruiterUser])
def api_company_profile(request):
    cp, _ = CompanyProfile.objects.get_or_create(
        user=request.user,
        defaults={"company_name": request.user.username, "company_email": request.user.email},
    )
    if request.method == "PATCH":
        serializer = CompanyProfileSerializer(cp, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save(profile_completed=True)
            return Response(serializer.data)
        return Response(serializer.errors, status=400)
    return Response(CompanyProfileSerializer(cp).data)


class RecruiterJobViewSet(viewsets.ModelViewSet):
    permission_classes = [IsRecruiterUser]
    serializer_class = RecruiterOpportunitySerializer

    def get_queryset(self):
        return Opportunity.objects.filter(posted_by=self.request.user)

    def perform_create(self, serializer):
        cp = CompanyProfile.objects.filter(user=self.request.user).first()
        company_name = cp.company_name if cp else self.request.user.username
        listing_status = serializer.validated_data.get("listing_status", Opportunity.STATUS_ACTIVE)
        serializer.save(
            posted_by=self.request.user,
            company=company_name,
            is_sample=False,
            is_active=(listing_status == Opportunity.STATUS_ACTIVE),
        )


@api_view(["GET"])
@permission_classes([IsRecruiterUser])
def api_applications(request):
    qs = Application.objects.filter(opportunity__posted_by=request.user).select_related("opportunity")
    status_filter = request.GET.get("status", "").strip()
    if status_filter:
        qs = qs.filter(status__iexact=status_filter)
    return Response(RecruiterApplicationSerializer(qs, many=True).data)


@api_view(["POST"])
@permission_classes([IsRecruiterUser])
def api_screen_application(request, pk: int):
    app_obj = get_object_or_404(Application, pk=pk, opportunity__posted_by=request.user)
    result = screen_application(app_obj)
    obj, _ = CandidateScreeningScore.objects.update_or_create(
        application=app_obj,
        defaults={
            "company": request.user,
            "opportunity": app_obj.opportunity,
            **result,
        },
    )
    return Response(CandidateScreeningSerializer(obj).data)


@api_view(["GET"])
@permission_classes([IsRecruiterUser])
def api_rankings(request):
    qs = CandidateScreeningScore.objects.filter(company=request.user).select_related("application", "opportunity")
    job_slug = request.GET.get("job", "").strip()
    if job_slug:
        qs = qs.filter(opportunity__slug=job_slug)
    return Response(CandidateScreeningSerializer(qs, many=True).data)


class RecruiterNoteViewSet(viewsets.ModelViewSet):
    permission_classes = [IsRecruiterUser]
    serializer_class = RecruiterNoteSerializer

    def get_queryset(self):
        return RecruiterNote.objects.filter(company=self.request.user)

    def perform_create(self, serializer):
        serializer.save(company=self.request.user)


@api_view(["GET", "POST"])
@permission_classes([IsRecruiterUser])
def api_aptitude_tests(request):
    if request.method == "POST":
        title = request.data.get("title", "").strip()
        if not title:
            return Response({"detail": "title is required."}, status=400)
        base_slug = slugify(title)[:70] or "aptitude-test"
        slug = base_slug
        n = 1
        while Assessment.objects.filter(slug=slug).exists():
            slug = f"{base_slug[:60]}-{n}"
            n += 1
        ass = Assessment.objects.create(
            slug=slug,
            title=title,
            description=request.data.get("description", ""),
            difficulty=request.data.get("difficulty", "Intermediate"),
            duration_minutes=int(request.data.get("duration_minutes", 15) or 15),
        )
        opp_id = request.data.get("opportunity") or None
        opp = Opportunity.objects.filter(pk=opp_id, posted_by=request.user).first() if opp_id else None
        meta = RecruiterAptitudeAssignment.objects.create(
            company=request.user,
            assessment=ass,
            opportunity=opp,
            category=request.data.get("category", "Technical Knowledge"),
            passing_score_pct=int(request.data.get("passing_score_pct", 60) or 60),
        )
        return Response(RecruiterAptitudeSerializer(meta).data, status=status.HTTP_201_CREATED)

    tests = RecruiterAptitudeAssignment.objects.filter(company=request.user).select_related("assessment")
    return Response(RecruiterAptitudeSerializer(tests, many=True).data)


@api_view(["POST"])
@permission_classes([IsRecruiterUser])
def api_add_aptitude_question(request, assignment_id: int):
    meta = get_object_or_404(RecruiterAptitudeAssignment, pk=assignment_id, company=request.user)
    data = dict(request.data)
    data["assessment"] = meta.assessment.id
    serializer = AssessmentQuestionAdminSerializer(data=data)
    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=400)


class RecruiterInterviewViewSet(viewsets.ModelViewSet):
    permission_classes = [IsRecruiterUser]
    serializer_class = RecruiterInterviewSerializer

    def get_queryset(self):
        return Interview.objects.filter(company=self.request.user).select_related("student", "opportunity")

    def perform_create(self, serializer):
        iv = serializer.save(company=self.request.user)
        StudentNotification.objects.create(
            user=iv.student,
            title=f"Interview Scheduled: {iv.opportunity.title}",
            message=f"Interview on {iv.interview_date} at {iv.interview_time} ({iv.mode}).",
            category=StudentNotification.CATEGORY_INTERVIEW,
        )


@api_view(["POST"])
@permission_classes([IsRecruiterUser])
def api_interview_feedback(request, interview_id: int):
    iv = get_object_or_404(Interview, pk=interview_id, company=request.user)
    existing = InterviewFeedback.objects.filter(interview=iv).first()
    serializer = InterviewFeedbackSerializer(existing, data=request.data, partial=bool(existing))
    if serializer.is_valid():
        fb = serializer.save(interview=iv)
        return Response(InterviewFeedbackSerializer(fb).data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=400)


@api_view(["GET", "POST"])
@permission_classes([IsRecruiterUser])
def api_communications(request):
    if request.method == "POST":
        serializer = CommunicationLogSerializer(data=request.data)
        if serializer.is_valid():
            log = serializer.save(company=request.user)
            sent_ok = False
            try:
                send_mail(log.subject, log.message, None, [log.candidate.email], fail_silently=True)
                sent_ok = True
            except Exception:
                sent_ok = False
            log.email_sent = sent_ok
            log.save(update_fields=["email_sent"])
            StudentNotification.objects.create(
                user=log.candidate,
                title=f"{log.comm_type}: {log.subject}",
                message=log.message[:240],
                category=StudentNotification.CATEGORY_APPLICATION,
            )
            return Response(CommunicationLogSerializer(log).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=400)

    logs = CommunicationLog.objects.filter(company=request.user).select_related("candidate")
    return Response(CommunicationLogSerializer(logs, many=True).data)


@api_view(["GET"])
@permission_classes([IsRecruiterUser])
def api_analytics(request):
    apps = Application.objects.filter(opportunity__posted_by=request.user)
    total = apps.count()
    interviewed = Interview.objects.filter(company=request.user).count()
    return Response({
        "total_jobs": Opportunity.objects.filter(posted_by=request.user, opportunity_type="job").count(),
        "total_internships": Opportunity.objects.filter(posted_by=request.user, opportunity_type="internship").count(),
        "total_applications": total,
        "shortlisted": apps.filter(status__in=["Shortlisted", "Interview Scheduled"]).count(),
        "selected": apps.filter(status="Selected").count(),
        "rejected": apps.filter(status="Rejected").count(),
        "interview_conversion_rate": round((interviewed / total) * 100.0, 1) if total else 0.0,
        "charts": _chart_data_for_company(request.user),
    })


@api_view(["GET"])
@permission_classes([IsRecruiterUser])
def api_notifications(request):
    qs = CompanyNotification.objects.filter(company=request.user)
    return Response({
        "unread_count": qs.filter(is_read=False).count(),
        "results": CompanyNotificationSerializer(qs[:50], many=True).data,
    })
