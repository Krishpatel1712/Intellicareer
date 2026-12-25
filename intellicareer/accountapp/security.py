"""Security, lockout, CAPTCHA, and active session helpers for IntelliCareer.

- Tracks failed login attempts in Django cache (escalates to Math CAPTCHA, then temporary lockout).
- Stores only SHA-256 hashes of Django session keys and CAPTCHA answers (never plaintext secrets).
- Never fakes external geolocation: derives safe approximate labels for local/private IPs.
"""

from __future__ import annotations

from datetime import timedelta
import hashlib
import hmac
import ipaddress
import secrets
import time

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.utils import timezone

from .auth_tracking import parse_user_agent
from .models import LoginHistory, UserSession

# Policy constants (configurable via settings / env)
REMEMBER_ME_SECONDS = 30 * 24 * 60 * 60       # 30 days
CAPTCHA_AFTER_FAILURES = 3                    # Show CAPTCHA after 3 failed attempts
LOCKOUT_AFTER_FAILURES = 5                    # Lock temporarily after 5 failed attempts
LOCKOUT_DURATION_SECONDS = 15 * 60            # 15 minutes
SESSION_IDLE_TIMEOUT_SECONDS = int(getattr(settings, "SESSION_IDLE_TIMEOUT_SECONDS", 60 * 60))  # 1 hour default
SESSION_WARNING_WINDOW_SECONDS = 120          # Warn 2 minutes before expiry
SESSION_TOUCH_INTERVAL_SECONDS = 60           # Throttle last_active_at DB writes

SESSION_LAST_ACTIVITY_KEY = "ic_last_activity_ts"
SESSION_REMEMBERED_KEY = "ic_remembered"
CAPTCHA_SESSION_KEY = "ic_login_captcha_hash"
PENDING_LOGIN_OTP_KEY = "ic_pending_login_otp"
PENDING_LOGIN_OTP_TTL = 300  # 5 minutes


def hash_session_key(session_key: str) -> str:
    return hashlib.sha256((session_key or "").encode("utf-8")).hexdigest()


def get_client_ip(request) -> str | None:
    if not request:
        return None
    xff = (request.META.get("HTTP_X_FORWARDED_FOR") or "").strip()
    if xff:
        return xff.split(",")[0].strip()[:45] or None
    return (request.META.get("REMOTE_ADDR") or "").strip()[:45] or None


def approximate_location(ip_str: str | None) -> str:
    """Return safe, truthful approximate location label without fabricating cities."""
    if not ip_str:
        return "Unknown"
    try:
        ip_obj = ipaddress.ip_address(ip_str)
        if ip_obj.is_loopback:
            return "Local Device (Loopback)"
        if ip_obj.is_private:
            return "Private / Local Network"
        return f"IP {ip_str}"
    except ValueError:
        return "Unknown"


# ---------------------------------------------------------------------------
# Failed Login Tracking, CAPTCHA & Temporary Lockout
# ---------------------------------------------------------------------------
def _attempt_keys(identifier: str, ip_str: str | None) -> tuple[str, str]:
    norm = (identifier or "").strip().lower()
    raw = f"{norm}|{ip_str or 'noip'}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"ic_login_fails_{digest}", f"ic_login_lock_{digest}"


def is_login_locked(identifier: str, ip_str: str | None) -> tuple[bool, int]:
    """Return (is_locked, remaining_seconds)."""
    _, lock_key = _attempt_keys(identifier, ip_str)
    lock_until = cache.get(lock_key)
    if not lock_until:
        return False, 0
    remaining = int(lock_until - time.time())
    if remaining <= 0:
        cache.delete(lock_key)
        return False, 0
    return True, remaining


def get_failed_attempts(identifier: str, ip_str: str | None) -> int:
    fails_key, _ = _attempt_keys(identifier, ip_str)
    return int(cache.get(fails_key) or 0)


def record_failed_login(identifier: str, ip_str: str | None) -> tuple[int, bool]:
    """Increment failed login counter; return (count, locked_now)."""
    fails_key, lock_key = _attempt_keys(identifier, ip_str)
    count = int(cache.get(fails_key) or 0) + 1
    cache.set(fails_key, count, timeout=LOCKOUT_DURATION_SECONDS)
    locked_now = False
    if count >= LOCKOUT_AFTER_FAILURES:
        cache.set(lock_key, time.time() + LOCKOUT_DURATION_SECONDS, timeout=LOCKOUT_DURATION_SECONDS)
        locked_now = True
    return count, locked_now


def clear_failed_logins(identifier: str, ip_str: str | None) -> None:
    fails_key, lock_key = _attempt_keys(identifier, ip_str)
    cache.delete(fails_key)
    cache.delete(lock_key)


def needs_captcha(identifier: str, ip_str: str | None) -> bool:
    return get_failed_attempts(identifier, ip_str) >= CAPTCHA_AFTER_FAILURES


def _captcha_digest(answer: str) -> str:
    secret = getattr(settings, "SECRET_KEY", "intellicareer").encode("utf-8")
    return hmac.new(secret, answer.strip().encode("utf-8"), hashlib.sha256).hexdigest()


def generate_math_captcha(request) -> str:
    """Create a simple server-verified addition challenge storing only the HMAC hash in session."""
    a = secrets.randbelow(8) + 2   # 2..9
    b = secrets.randbelow(8) + 1   # 1..8
    request.session[CAPTCHA_SESSION_KEY] = _captcha_digest(str(a + b))
    request.session.modified = True
    return f"What is {a} + {b}?"


def verify_math_captcha(request, submitted: str) -> bool:
    expected = request.session.pop(CAPTCHA_SESSION_KEY, "")
    if not expected:
        return False
    return hmac.compare_digest(expected, _captcha_digest(str(submitted or "")))


# ---------------------------------------------------------------------------
# New Device Detection
# ---------------------------------------------------------------------------
def is_new_device_for_user(user, request) -> bool:
    """Return True if this user already logged in previously, but never from this browser+device."""
    if not user:
        return False
    ua = request.META.get("HTTP_USER_AGENT", "") if request else ""
    browser, device = parse_user_agent(ua)
    qs = LoginHistory.objects.filter(user=user, status=LoginHistory.STATUS_SUCCESS)
    if not qs.exists():
        return False  # Very first login ever is not flagged as a "new device alert"
    return not qs.filter(browser_info=browser, device_info=device).exists()


# ---------------------------------------------------------------------------
# Active UserSession Management (Persistent, Multi-Device, Remote Revoke)
# ---------------------------------------------------------------------------
def register_user_session(
    request,
    user,
    *,
    login_method: str = LoginHistory.METHOD_EMAIL,
    remember_me: bool = False,
) -> UserSession | None:
    """Ensure session key exists, set expiry policy (30d or browser-session), and record UserSession."""
    if not request or not user:
        return None

    expiry_seconds = REMEMBER_ME_SECONDS if remember_me else 0
    request.session.set_expiry(expiry_seconds)
    request.session[SESSION_REMEMBERED_KEY] = bool(remember_me)
    request.session[SESSION_LAST_ACTIVITY_KEY] = int(time.time())
    if not request.session.session_key:
        request.session.save()

    sk = request.session.session_key
    if not sk:
        return None

    ua = request.META.get("HTTP_USER_AGENT", "")
    browser, device = parse_user_agent(ua)
    ip = get_client_ip(request)
    now = timezone.now()
    expires_at = (
        now + timedelta(seconds=REMEMBER_ME_SECONDS)
        if remember_me
        else now + timedelta(seconds=SESSION_IDLE_TIMEOUT_SECONDS)
    )

    session_obj, _ = UserSession.objects.update_or_create(
        session_key_hash=hash_session_key(sk),
        defaults={
            "user": user,
            "session_key_prefix": sk[:6],
            "login_method": login_method,
            "browser_info": browser,
            "device_info": device,
            "ip_address": ip,
            "location": approximate_location(ip),
            "is_remembered": bool(remember_me),
            "is_active": True,
            "last_active_at": now,
            "expires_at": expires_at,
            "logged_out_at": None,
        },
    )
    return session_obj


def deactivate_current_session(request, user=None) -> None:
    """Mark the current Django session inactive in UserSession and record Logout history."""
    sk = getattr(getattr(request, "session", None), "session_key", None)
    now = timezone.now()
    if sk:
        UserSession.objects.filter(session_key_hash=hash_session_key(sk), is_active=True).update(
            is_active=False,
            logged_out_at=now,
        )
    if user and getattr(user, "is_authenticated", False):
        ua = request.META.get("HTTP_USER_AGENT", "") if request else ""
        browser, device = parse_user_agent(ua)
        LoginHistory.objects.create(
            user=user,
            attempted_email=(user.email or "").lower()[:254],
            login_method=LoginHistory.METHOD_EMAIL,
            status=LoginHistory.STATUS_LOGOUT,
            browser_info=browser,
            device_info=device,
            ip_address=get_client_ip(request),
        )


def terminate_user_session(user, session_record_id: int) -> bool:
    """Terminate a single UserSession belonging strictly to `user`, deleting its Django DB Session."""
    record = UserSession.objects.filter(pk=session_record_id, user=user).first()
    if not record:
        return False

    # Delete matching Django Session row(s) without ever storing raw keys in UserSession
    prefix = record.session_key_prefix
    target_hash = record.session_key_hash
    candidates = Session.objects.filter(session_key__startswith=prefix) if prefix else Session.objects.all()
    for sess in candidates.only("session_key"):
        if hmac.compare_digest(hash_session_key(sess.session_key), target_hash):
            sess.delete()
            break

    record.is_active = False
    record.logged_out_at = timezone.now()
    record.save(update_fields=["is_active", "logged_out_at"])
    return True


def logout_all_user_sessions(user) -> int:
    """Invalidate EVERY active Django DB session belonging to `user` across all devices/browsers."""
    now = timezone.now()
    uid_str = str(user.pk)
    removed = 0
    for sess in Session.objects.filter(expire_date__gte=now).only("session_key", "session_data"):
        try:
            data = sess.get_decoded()
        except Exception:
            continue
        if str(data.get("_auth_user_id") or "") == uid_str:
            sess.delete()
            removed += 1

    updated = UserSession.objects.filter(user=user, is_active=True).update(
        is_active=False,
        logged_out_at=now,
    )
    return max(removed, updated)


def get_session_remaining_seconds(request) -> tuple[int, bool]:
    """Return (remaining_seconds, is_remembered) for the authenticated request."""
    remembered = bool(request.session.get(SESSION_REMEMBERED_KEY, False))
    now_ts = int(time.time())
    last_ts = int(request.session.get(SESSION_LAST_ACTIVITY_KEY) or now_ts)
    if remembered:
        ttl = REMEMBER_ME_SECONDS
    else:
        ttl = SESSION_IDLE_TIMEOUT_SECONDS
    remaining = max(0, ttl - (now_ts - last_ts))
    return remaining, remembered
