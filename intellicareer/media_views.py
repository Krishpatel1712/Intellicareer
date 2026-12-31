"""Authenticated, RBAC-protected serving for private user media files.

Prevents unauthenticated or unauthorized access to uploaded resumes,
certificates, and mock interview recordings while leaving public assets
(company logos, student avatars) accessible.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponseForbidden

from accountapp.models import Application, UserProfile
from adminapp.utils import is_admin_user
from studentapp.models import (
    Certificate,
    CourseEnrollment,
    CourseNote,
    CourseVideo,
    MockInterviewAnswer,
    StudentSettings,
    UploadedResume,
)


def _safe_media_path(subdir: str, filename: str) -> Path:
    media_root = Path(settings.MEDIA_ROOT).resolve()
    target = (media_root / subdir / filename).resolve()
    if not str(target).startswith(str(media_root / subdir)):
        raise Http404("Invalid media path.")
    if not target.is_file():
        raise Http404("File not found.")
    return target


def _can_recruiter_access_student(recruiter, student_user) -> bool:
    applied = Application.objects.filter(
        opportunity__posted_by=recruiter, applicant=student_user
    ).exists()
    if applied:
        return True
    hidden = StudentSettings.objects.filter(
        user=student_user, profile_visible_to_recruiters=False
    ).exists()
    return not hidden


def protected_media_view(request, category: str, rel_path: str):
    """Gate downloads under /media/resumes/, /media/certificates/, /media/mock_interviews/."""
    if not request.user.is_authenticated:
        return HttpResponseForbidden("Authentication required to access private documents.")

    full_rel = f"{category}/{rel_path}".replace("\\", "/")
    owner = None
    app_recruiter_id = None
    if category == "resumes":
        rec = UploadedResume.objects.filter(file=full_rel).select_related("user").first()
        owner = rec.user if rec else None
    elif category == "application_resumes":
        rec = (
            Application.objects.filter(resume_file=full_rel)
            .select_related("applicant", "opportunity")
            .first()
        )
        owner = rec.applicant if rec else None
        app_recruiter_id = rec.opportunity.posted_by_id if (rec and rec.opportunity) else None
    elif category == "certificates":
        rec = Certificate.objects.filter(file=full_rel).select_related("user").first()
        owner = rec.user if rec else None
    elif category == "mock_interviews":
        ans = (
            MockInterviewAnswer.objects.filter(audio_file=full_rel)
            .select_related("question__session__user")
            .first()
            or MockInterviewAnswer.objects.filter(video_file=full_rel)
            .select_related("question__session__user")
            .first()
        )
        owner = ans.question.session.user if ans else None
    elif category == "course_notes":
        note = CourseNote.objects.filter(pdf_file=full_rel).select_related("course").first()
        if not note and not is_admin_user(request.user):
            raise Http404("Course note not found.")
        if is_admin_user(request.user) or (note and CourseEnrollment.objects.filter(student=request.user, course=note.course).exists()):
            file_path = _safe_media_path(category, rel_path)
            resp = FileResponse(open(file_path, "rb"), content_type="application/pdf")
            resp["X-Content-Type-Options"] = "nosniff"
            resp["Content-Disposition"] = f'inline; filename="{file_path.name}"'
            return resp
        return HttpResponseForbidden("Please enroll in this course to access PDF notes.")
    elif category == "course_videos":
        vid = CourseVideo.objects.filter(video_file=full_rel).select_related("course").first()
        if not vid and not is_admin_user(request.user):
            raise Http404("Course video not found.")
        if is_admin_user(request.user) or (vid and CourseEnrollment.objects.filter(student=request.user, course=vid.course).exists()):
            file_path = _safe_media_path(category, rel_path)
            ctype, _ = mimetypes.guess_type(str(file_path))
            resp = FileResponse(open(file_path, "rb"), content_type=ctype or "video/mp4")
            resp["X-Content-Type-Options"] = "nosniff"
            resp["Content-Disposition"] = f'inline; filename="{file_path.name}"'
            return resp
        return HttpResponseForbidden("Please enroll in this course to watch uploaded videos.")

    if owner is None and app_recruiter_id is None and not is_admin_user(request.user):
        raise Http404("Document not found.")

    allowed = False
    if is_admin_user(request.user) or (owner and owner.id == request.user.id):
        allowed = True
    elif category == "application_resumes" and app_recruiter_id and app_recruiter_id == request.user.id:
        allowed = True
    else:
        profile = UserProfile.objects.filter(user=request.user).first()
        if profile and profile.role == UserProfile.ROLE_RECRUITER and owner:
            allowed = _can_recruiter_access_student(request.user, owner)

    if not allowed:
        return HttpResponseForbidden("You do not have permission to access this private document.")

    file_path = _safe_media_path(category, rel_path)
    ctype, _ = mimetypes.guess_type(str(file_path))
    resp = FileResponse(open(file_path, "rb"), content_type=ctype or "application/octet-stream")
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Disposition"] = f'inline; filename="{file_path.name}"'
    return resp
