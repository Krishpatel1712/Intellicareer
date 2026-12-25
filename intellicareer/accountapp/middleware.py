"""Session security middleware enforcing remote revocation, idle expiry, and last-active updates.

Preserves IntelliCareer's multi-tab behavior: never redirects public pages for valid sessions.
"""

from __future__ import annotations

import time

from django.contrib import messages
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

from .models import UserSession
from .security import (
    REMEMBER_ME_SECONDS,
    SESSION_IDLE_TIMEOUT_SECONDS,
    SESSION_LAST_ACTIVITY_KEY,
    SESSION_REMEMBERED_KEY,
    SESSION_TOUCH_INTERVAL_SECONDS,
    hash_session_key,
)

# Skip session tracking writes for static/media or session polling endpoints
_SKIP_TOUCH_PREFIXES = ("/static/", "/media/", "/favicon.ico", "/account/session/status/")


class SessionSecurityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        path = request.path or "/"

        if user and user.is_authenticated and not path.startswith(("/static/", "/media/", "/favicon.ico")):
            sk = getattr(request.session, "session_key", None)
            now_ts = int(time.time())
            remembered = bool(request.session.get(SESSION_REMEMBERED_KEY, False))
            last_ts = request.session.get(SESSION_LAST_ACTIVITY_KEY)

            # 1. Check remote revocation / explicit deactivation in UserSession
            sess_obj = None
            if sk:
                sess_obj = UserSession.objects.filter(session_key_hash=hash_session_key(sk)).first()
                if sess_obj is not None and not sess_obj.is_active:
                    return self._expire_request(
                        request,
                        "Your session was signed out from another device or terminated. Please log in again.",
                    )

            # 2. Check idle / absolute expiry policy
            ttl = REMEMBER_ME_SECONDS if remembered else SESSION_IDLE_TIMEOUT_SECONDS
            if last_ts is not None and (now_ts - int(last_ts)) > ttl:
                if sess_obj is not None:
                    sess_obj.is_active = False
                    sess_obj.logged_out_at = timezone.now()
                    sess_obj.save(update_fields=["is_active", "logged_out_at"])
                return self._expire_request(
                    request,
                    "Your session has expired due to inactivity. Please log in again.",
                )

            # 3. Throttled touch (never spams DB on every request, never touches during status polling)
            if not path.startswith(_SKIP_TOUCH_PREFIXES):
                if last_ts is None or (now_ts - int(last_ts)) >= SESSION_TOUCH_INTERVAL_SECONDS:
                    request.session[SESSION_LAST_ACTIVITY_KEY] = now_ts
                    if sess_obj is not None:
                        sess_obj.last_active_at = timezone.now()
                        sess_obj.save(update_fields=["last_active_at"])

        return self.get_response(request)

    def _expire_request(self, request, msg: str):
        path = request.path or "/"
        logout(request)
        if path.startswith("/api/") or path.startswith("/account/session/"):
            return JsonResponse({"authenticated": False, "expired": True, "detail": msg}, status=401)
        messages.warning(request, msg)
        if path.startswith("/adminapp/"):
            return redirect("adminapp:login")
        return redirect(f"{reverse('accountapp:login')}?next={path}")
