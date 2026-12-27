"""HTML Dashboard Views for the centralized AI Engine pages (reusing existing themes)."""

from __future__ import annotations

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from accountapp.models import Application, Opportunity, UserProfile
from companyapp.views import _base_context as _company_ctx
from companyapp.views import company_required
from studentapp.models import MockInterviewSession, Skill, StudentSettings, UploadedResume
from studentapp.views import _base_context as _student_ctx
from studentapp.views import student_required

from .models import InterviewPerformanceReport, JobDescriptionAnalysis, SkillGapAnalysis
from .services import (
    CAREER_ROLE_PROFILES,
    analyze_job_description,
    analyze_skill_gap,
    generate_interview_report,
    normalize_skill_list,
)


def _student_skills(user) -> list[str]:
    skills: list[str] = []
    profile = UserProfile.objects.filter(user=user).first()
    if profile and profile.skills:
        skills.extend(profile.skill_list)
    skills.extend(Skill.objects.filter(user=user).values_list("name", flat=True))
    res = UploadedResume.objects.filter(user=user, is_current=True).first()
    if res and isinstance(res.parsed_data, dict):
        skills.extend(res.parsed_data.get("technical_skills", []))
    return normalize_skill_list(skills)


@student_required
def student_skill_gap_view(request):
    ctx = _student_ctx(request, "skill_gap")
    cand_skills = _student_skills(request.user)
    jobs = Opportunity.objects.filter(is_active=True)

    if request.method == "POST":
        opp_id = request.POST.get("opportunity_id") or None
        career_role = request.POST.get("career_role", "").strip()
        opp = Opportunity.objects.filter(pk=opp_id, is_active=True).first() if opp_id else None

        if opp:
            target_role = opp.title
            req_skills = opp.skill_list
        elif career_role:
            prof = next((p for p in CAREER_ROLE_PROFILES if p["role"] == career_role), None)
            target_role = career_role
            req_skills = prof["required_skills"] if prof else []
        else:
            target_role = ""
            req_skills = []

        if not req_skills:
            messages.error(request, "Please select a job listing or career path to analyze.")
        else:
            result = analyze_skill_gap(cand_skills, req_skills, target_role=target_role)
            SkillGapAnalysis.objects.create(user=request.user, opportunity=opp, **result)
            messages.success(request, f"Skill gap analysis complete: {result['coverage_pct']}% skill coverage.")
            return redirect("ai_engine:student_skill_gap")

    latest = SkillGapAnalysis.objects.filter(user=request.user).select_related("opportunity").first()
    history = SkillGapAnalysis.objects.filter(user=request.user)[:6]
    ctx.update({
        "student_skills": cand_skills,
        "jobs": jobs,
        "career_roles": [p["role"] for p in CAREER_ROLE_PROFILES],
        "latest": latest,
        "history": history,
    })
    return render(request, "ai_engine/skill_gap.html", ctx)


@company_required
def company_jd_analyzer_view(request):
    ctx = _company_ctx(request, "jd_analyzer")
    my_jobs = Opportunity.objects.filter(posted_by=request.user)

    if request.method == "POST":
        action = request.POST.get("action", "analyze")
        opp_id = request.POST.get("opportunity_id")
        opp = get_object_or_404(Opportunity, pk=opp_id, posted_by=request.user)

        if action == "mark_reviewed":
            obj = get_object_or_404(JobDescriptionAnalysis, opportunity=opp)
            obj.technical_skills = normalize_skill_list(request.POST.get("technical_skills", ""))
            obj.soft_skills = normalize_skill_list(request.POST.get("soft_skills", ""))
            obj.experience_requirements = request.POST.get("experience_requirements", "").strip()
            obj.reviewed_by_recruiter = True
            obj.save()
            messages.success(request, f"Saved reviewed requirements for '{opp.title}'.")
        else:
            extracted = analyze_job_description(
                title=opp.title,
                description=opp.description,
                responsibilities=opp.responsibilities,
                required_skills=opp.skills,
                qualification=opp.qualification,
                experience=opp.experience,
            )
            JobDescriptionAnalysis.objects.update_or_create(
                opportunity=opp,
                defaults={"analyzed_by": request.user, **extracted},
            )
            messages.success(request, f"Analyzed job description for '{opp.title}'.")
        return redirect("ai_engine:company_jd_analyzer")

    analyses = JobDescriptionAnalysis.objects.filter(
        opportunity__posted_by=request.user
    ).select_related("opportunity")
    ctx.update({"my_jobs": my_jobs, "analyses": analyses})
    return render(request, "ai_engine/jd_analyzer.html", ctx)


def interview_report_view(request, session_id: int):
    if not request.user.is_authenticated:
        return redirect("accountapp:login")
    session = get_object_or_404(MockInterviewSession, pk=session_id)
    profile = UserProfile.objects.filter(user=request.user).first()
    is_student_owner = session.user_id == request.user.id
    is_recruiter_allowed = bool(
        profile
        and profile.role == UserProfile.ROLE_RECRUITER
        and Application.objects.filter(applicant=session.user, opportunity__posted_by=request.user).exists()
        and not StudentSettings.objects.filter(user=session.user, profile_visible_to_recruiters=False).exists()
    )
    if not (is_student_owner or is_recruiter_allowed):
        messages.error(request, "You do not have permission to view that interview report.")
        return redirect("accountapp:dashboard_redirect")

    report_data = generate_interview_report(session)
    report, _ = InterviewPerformanceReport.objects.update_or_create(
        session=session,
        defaults={k: v for k, v in report_data.items() if k not in {"session_id", "job_role"}},
    )
    if is_student_owner:
        ctx = _student_ctx(request, "mock_interview")
        base_tpl = "studentapp/student_base.html"
    else:
        ctx = _company_ctx(request, "interviews")
        base_tpl = "companyapp/base.html"
    ctx.update({"session": session, "report": report, "base_tpl": base_tpl})
    return render(request, "ai_engine/interview_report.html", ctx)


def market_intelligence_view(request):
    """Interactive Job Market Intelligence & Analytics dashboard for Students, Recruiters & Admins."""
    if not request.user.is_authenticated:
        return redirect("accountapp:login")
    profile = UserProfile.objects.filter(user=request.user).first()
    if request.user.is_superuser or request.user.is_staff or (profile and profile.role == UserProfile.ROLE_ADMIN):
        ctx = {
            "active_menu": "dashboard",
            "admin_display_name": request.user.get_full_name() or request.user.username,
        }
        base_tpl = "adminapp/base.html"
    elif profile and profile.role == UserProfile.ROLE_RECRUITER:
        ctx = _company_ctx(request, "market_intel")
        base_tpl = "companyapp/base.html"
    else:
        ctx = _student_ctx(request, "market_intel")
        base_tpl = "studentapp/student_base.html"
    ctx["base_tpl"] = base_tpl
    return render(request, "ai_engine/market_intelligence.html", ctx)

