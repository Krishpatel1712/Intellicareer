"""Real two-way Company <-> Student messaging views (strictly company-isolated)."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.models import User
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accountapp.models import Application, UserProfile
from studentapp.models import Notification as StudentNotification

from .models import CompanyProfile, DirectMessage
from .views import _base_context, company_required


def _company_unread_messages_count(user: User) -> int:
    return DirectMessage.objects.filter(recipient=user, is_read=False).count()


@company_required
def company_messages_view(request):
    ctx = _base_context(request, "messages")
    company: CompanyProfile = ctx["company"]

    if request.method == "POST":
        recip_id = request.POST.get("recipient_id", "").strip()
        app_id = request.POST.get("application_id", "").strip()
        subject = request.POST.get("subject", "").strip()[:180]
        body = request.POST.get("body", "").strip()
        if not recip_id.isdigit() or not body:
            messages.error(request, "Please select a student and enter a message.")
            return redirect("companyapp:messages")
        student = get_object_or_404(User, pk=int(recip_id), profile__role=UserProfile.ROLE_STUDENT, is_active=True)
        app_obj = None
        if app_id.isdigit():
            app_obj = Application.objects.filter(
                pk=int(app_id),
                applicant=student,
            ).filter(Q(opportunity__company_profile=company) | Q(opportunity__posted_by=request.user)).first()
        DirectMessage.objects.create(
            sender=request.user,
            recipient=student,
            application=app_obj,
            opportunity=app_obj.opportunity if app_obj else None,
            subject=subject,
            body=body,
        )
        from accountapp.auth_tracking import record_activity
        record_activity(
            request.user,
            "Message Sent",
            f"Company '{company.company_name}' sent a message to {student.get_full_name() or student.username}.",
            role=UserProfile.ROLE_RECRUITER,
            related_object_type="DirectMessage",
            related_object_id=student.id,
        )
        StudentNotification.objects.create(
            user=student,
            title=f"New Message from {company.company_name}",
            message=(f"{subject}: " if subject else "") + body[:200],
            category=StudentNotification.CATEGORY_APPLICATION,
            link_url=f"{reverse('studentapp:messages')}?with={request.user.id}",
        )
        messages.success(request, f"Message sent to {student.get_full_name() or student.username}.")
        return redirect(f"{reverse('companyapp:messages')}?with={student.id}")

    # Collect conversation partners (existing threads + applicants to THIS company only)
    dm_qs = DirectMessage.objects.filter(
        Q(sender=request.user) | Q(recipient=request.user)
    ).order_by("-created_at")

    partner_ids: list[int] = []
    seen = set()
    for m in dm_qs:
        pid = m.sender_id if m.sender_id != request.user.id else m.recipient_id
        if pid not in seen:
            seen.add(pid)
            partner_ids.append(pid)

    applicant_ids = list(
        Application.objects.filter(
            Q(opportunity__company_profile=company) | Q(opportunity__posted_by=request.user),
            applicant__isnull=False,
        )
        .values_list("applicant_id", flat=True)
        .distinct()
    )
    for aid in applicant_ids:
        if aid not in seen and aid != request.user.id:
            seen.add(aid)
            partner_ids.append(aid)

    partners = list(
        User.objects.filter(id__in=partner_ids, profile__role=UserProfile.ROLE_STUDENT, is_active=True)
        .select_related("profile", "student_details")
    )
    partners_by_id = {u.id: u for u in partners}
    ordered_partners = []
    for pid in partner_ids:
        u = partners_by_id.get(pid)
        if not u:
            continue
        unread = DirectMessage.objects.filter(sender=u, recipient=request.user, is_read=False).count()
        last_msg = DirectMessage.objects.filter(
            Q(sender=u, recipient=request.user) | Q(sender=request.user, recipient=u)
        ).order_by("-created_at").first()
        ordered_partners.append({"user": u, "unread": unread, "last_msg": last_msg})

    active_partner = None
    active_partner_id = request.GET.get("with", "").strip()
    if active_partner_id.isdigit() and int(active_partner_id) in partners_by_id:
        active_partner = partners_by_id[int(active_partner_id)]
    elif ordered_partners:
        active_partner = ordered_partners[0]["user"]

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

    # All active students selectable when starting a new message to an applicant/candidate
    selectable_students = User.objects.filter(
        id__in=applicant_ids, profile__role=UserProfile.ROLE_STUDENT, is_active=True
    ).order_by("first_name", "username")

    ctx.update(
        {
            "threads": ordered_partners,
            "active_partner": active_partner,
            "messages_thread": thread,
            "selectable_students": selectable_students,
            "unread_messages_count": _company_unread_messages_count(request.user),
        }
    )
    return render(request, "companyapp/messages.html", ctx)


@company_required
@require_POST
def send_direct_message_view(request, user_id: int):
    company: CompanyProfile = _base_context(request, "messages")["company"]
    student = get_object_or_404(User, pk=user_id, profile__role=UserProfile.ROLE_STUDENT, is_active=True)
    subject = request.POST.get("subject", "").strip()[:180]
    body = request.POST.get("body", "").strip()
    app_id = request.POST.get("application_id", "").strip()
    if not body:
        messages.error(request, "Message cannot be empty.")
        return redirect(request.POST.get("next") or f"{reverse('companyapp:messages')}?with={student.id}")
    app_obj = None
    if app_id.isdigit():
        app_obj = Application.objects.filter(
            pk=int(app_id), applicant=student
        ).filter(Q(opportunity__company_profile=company) | Q(opportunity__posted_by=request.user)).first()
    DirectMessage.objects.create(
        sender=request.user,
        recipient=student,
        application=app_obj,
        opportunity=app_obj.opportunity if app_obj else None,
        subject=subject,
        body=body,
    )
    from accountapp.auth_tracking import record_activity
    record_activity(
        request.user,
        "Message Sent",
        f"Company '{company.company_name}' sent a message to {student.get_full_name() or student.username}.",
        role=UserProfile.ROLE_RECRUITER,
        related_object_type="DirectMessage",
        related_object_id=student.id,
    )
    StudentNotification.objects.create(
        user=student,
        title=f"New Message from {company.company_name}",
        message=(f"{subject}: " if subject else "") + body[:200],
        category=StudentNotification.CATEGORY_APPLICATION,
        link_url=f"{reverse('studentapp:messages')}?with={request.user.id}",
    )
    messages.success(request, f"Message sent to {student.get_full_name() or student.username}.")
    return redirect(request.POST.get("next") or f"{reverse('companyapp:messages')}?with={student.id}")
