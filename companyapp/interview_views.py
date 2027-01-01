"""Real-time WebRTC video interview room, HTTP-polling signaling, and student response views.

Uses database-backed signaling (`InterviewSignal`) so WebRTC audio/video negotiation
works natively on Render's WSGI Gunicorn server without requiring Redis or Channels.
"""

from __future__ import annotations

import json
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from accountapp.auth_tracking import record_activity
from accountapp.models import UserProfile
from adminapp.utils import is_admin_user

from .models import CompanyNotification, CompanyProfile, Interview, InterviewSignal

logger = logging.getLogger(__name__)

VALID_SIGNAL_TYPES = {"offer", "answer", "ice", "leave"}


def _get_authorized_interview(request, token: str):
    """Fetch interview by room_token and enforce strict participant/admin access."""
    iv = get_object_or_404(
        Interview.objects.select_related("company", "student", "opportunity"),
        room_token=token,
    )
    user = request.user
    is_participant = user.id in (iv.company_id, iv.student_id)
    if not (is_participant or is_admin_user(user)):
        return None, HttpResponseForbidden("You are not authorized to access this interview room.")
    return iv, None


def _dashboard_url_for(user) -> str:
    if is_admin_user(user):
        return reverse("adminapp:interviews")
    profile = UserProfile.objects.filter(user=user).first()
    if profile and profile.role == UserProfile.ROLE_RECRUITER:
        return reverse("companyapp:interviews")
    return reverse("studentapp:dashboard")


@never_cache
@login_required
def video_interview_room_view(request, token: str):
    """Render the WebRTC video interview room for authorized participants and admins."""
    iv, forbidden = _get_authorized_interview(request, token)
    if forbidden is not None:
        return forbidden

    is_company = request.user.id == iv.company_id
    is_student = request.user.id == iv.student_id
    is_admin = is_admin_user(request.user) and not (is_company or is_student)
    company_profile = CompanyProfile.objects.filter(user=iv.company).first()
    company_name = company_profile.company_name if company_profile else iv.opportunity.company

    # Company initiates the WebRTC offer to avoid glare.
    role_label = "Company" if is_company else ("Student" if is_student else "Admin Observer")
    other_name = (
        iv.student.get_full_name() or iv.student.username
        if is_company
        else company_name
    )
    last_signal_id = (
        InterviewSignal.objects.filter(interview=iv).order_by("-id").values_list("id", flat=True).first() or 0
    )

    return render(
        request,
        "companyapp/video_room.html",
        {
            "interview": iv,
            "company_name": company_name,
            "role_label": role_label,
            "is_caller": is_company,
            "is_observer": is_admin,
            "other_name": other_name,
            "last_signal_id": last_signal_id,
            "send_url": reverse("companyapp:video_signal_send", args=[iv.room_token]),
            "poll_url": reverse("companyapp:video_signal_poll", args=[iv.room_token]),
            "exit_url": _dashboard_url_for(request.user),
        },
    )


@never_cache
@login_required
@require_POST
def interview_signal_send_view(request, token: str):
    """Persist a WebRTC signaling message (SDP offer/answer, ICE candidate, or leave)."""
    iv, forbidden = _get_authorized_interview(request, token)
    if forbidden is not None:
        return JsonResponse({"ok": False, "error": "Forbidden"}, status=403)

    if iv.status == Interview.STATUS_CANCELLED:
        return JsonResponse({"ok": False, "error": "Interview has been cancelled."}, status=400)

    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"ok": False, "error": "Invalid JSON body."}, status=400)

    signal_type = str(data.get("signal_type", "")).strip().lower()
    if signal_type not in VALID_SIGNAL_TYPES:
        return JsonResponse({"ok": False, "error": "Unsupported signal_type."}, status=400)

    payload = data.get("payload")
    if not isinstance(payload, dict):
        payload = {}

    sig = InterviewSignal.objects.create(
        interview=iv,
        sender=request.user,
        signal_type=signal_type,
        payload=payload,
    )
    return JsonResponse({"ok": True, "id": sig.id})


@never_cache
@login_required
@require_GET
def interview_signal_poll_view(request, token: str):
    """Return new signaling messages sent by the other participant after `after` ID."""
    iv, forbidden = _get_authorized_interview(request, token)
    if forbidden is not None:
        return JsonResponse({"ok": False, "error": "Forbidden"}, status=403)

    after_raw = request.GET.get("after", "0").strip()
    try:
        after_id = max(0, int(after_raw))
    except ValueError:
        after_id = 0

    signals = (
        InterviewSignal.objects.filter(interview=iv, id__gt=after_id)
        .exclude(sender=request.user)
        .order_by("id")[:100]
    )
    items = [
        {
            "id": s.id,
            "signal_type": s.signal_type,
            "payload": s.payload,
            "sender_id": s.sender_id,
            "created_at": s.created_at.isoformat(),
        }
        for s in signals
    ]
    return JsonResponse({"ok": True, "signals": items, "status": iv.status})


@login_required
@require_POST
def student_interview_respond_view(request, pk: int):
    """Allow the invited student to Accept or Decline a scheduled interview."""
    iv = get_object_or_404(
        Interview.objects.select_related("opportunity", "company"),
        pk=pk,
        student=request.user,
    )
    choice = request.POST.get("response", "").strip().title()
    if choice not in {"Accepted", "Declined"}:
        messages.error(request, "Please select Accepted or Declined.")
    elif iv.status == Interview.STATUS_CANCELLED:
        messages.error(request, "This interview has already been cancelled.")
    else:
        iv.student_response = choice
        iv.save(update_fields=["student_response", "updated_at"])
        student_name = request.user.get_full_name() or request.user.username
        CompanyNotification.objects.create(
            company=iv.company,
            title=f"Interview {choice}: {student_name}",
            message=(
                f"{student_name} has {choice.lower()} the interview for {iv.opportunity.title} "
                f"scheduled on {iv.interview_date.strftime('%d %b %Y')} at {iv.interview_time.strftime('%H:%M')}."
            ),
            category=CompanyNotification.CATEGORY_INTERVIEW,
            link_url=reverse("companyapp:interviews"),
        )
        record_activity(
            request.user,
            f"Interview {choice}",
            f"{student_name} {choice.lower()} the interview for '{iv.opportunity.title}'.",
            role=UserProfile.ROLE_STUDENT,
            related_object_type="Interview",
            related_object_id=iv.id,
        )
        messages.success(request, f"Interview invitation marked as {choice}.")

    next_url = request.POST.get("next", "").strip()
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect("studentapp:dashboard")
