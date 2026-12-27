"""Safe authentication, registration, and Google identity tracking helpers.

Never logs or stores plaintext passwords, OAuth client secrets, or access tokens.
"""

from __future__ import annotations

from django.utils import timezone

from .models import LoginHistory, RegistrationHistory, SocialAccount, UserProfile


def parse_user_agent(ua: str) -> tuple[str, str]:
    """Return concise (browser_info, device_info) without persisting raw UA bloat."""
    s = (ua or "").lower()
    if "edg/" in s or "edge/" in s:
        browser = "Microsoft Edge"
    elif "opr/" in s or "opera" in s:
        browser = "Opera"
    elif "chrome/" in s and "safari/" in s:
        browser = "Google Chrome"
    elif "firefox/" in s:
        browser = "Mozilla Firefox"
    elif "safari/" in s:
        browser = "Safari"
    else:
        browser = "Other / Unknown" if s else "Unknown"

    if "android" in s:
        device = "Android"
    elif "iphone" in s or "ipad" in s:
        device = "iOS"
    elif "windows" in s:
        device = "Windows PC"
    elif "macintosh" in s or "mac os" in s:
        device = "macOS"
    elif "linux" in s:
        device = "Linux"
    else:
        device = "Other / Unknown" if s else "Unknown"
    return browser, device


def record_login_event(
    request,
    user=None,
    *,
    attempted_email: str = "",
    method: str = LoginHistory.METHOD_EMAIL,
    status: str = LoginHistory.STATUS_SUCCESS,
) -> LoginHistory | None:
    """Persist a LoginHistory entry safely (never raises, never stores passwords/tokens)."""
    try:
        ua = request.META.get("HTTP_USER_AGENT", "") if request else ""
        browser, device = parse_user_agent(ua)
        ip = (request.META.get("REMOTE_ADDR") or "").strip() if request else None
        email = (attempted_email or (user.email if user else "") or "").strip().lower()[:254]
        return LoginHistory.objects.create(
            user=user,
            attempted_email=email,
            login_method=method,
            status=status,
            browser_info=browser,
            device_info=device,
            ip_address=ip or None,
        )
    except Exception:
        return None


def record_registration_event(user, method: str = UserProfile.METHOD_EMAIL, verified: bool = False) -> RegistrationHistory:
    """Create or fetch the single RegistrationHistory record for a user (idempotent)."""
    status = RegistrationHistory.STATUS_VERIFIED if verified else RegistrationHistory.STATUS_PENDING
    obj, created = RegistrationHistory.objects.get_or_create(
        user=user,
        defaults={"registration_method": method, "verification_status": status},
    )
    if not created and verified and obj.verification_status != RegistrationHistory.STATUS_VERIFIED:
        obj.verification_status = RegistrationHistory.STATUS_VERIFIED
        obj.save(update_fields=["verification_status", "updated_at"])
    return obj


def upsert_google_social_account(user, info: dict) -> SocialAccount | None:
    """Link or update a user's Google SocialAccount using Google's unique `sub` identifier."""
    google_sub = (info.get("sub") or "").strip()
    if not google_sub:
        return None
    email = (info.get("email") or user.email or "").strip().lower()
    verified = bool(info.get("email_verified"))
    first_name = (info.get("given_name") or user.first_name or "").strip()[:150]
    last_name = (info.get("family_name") or user.last_name or "").strip()[:150]
    full_name = (info.get("name") or f"{first_name} {last_name}".strip() or user.username)[:180]
    picture_url = (info.get("picture") or "").strip()
    if picture_url and not picture_url.startswith("https://"):
        picture_url = ""

    now = timezone.now()
    social, _ = SocialAccount.objects.update_or_create(
        google_sub=google_sub,
        defaults={
            "user": user,
            "provider": SocialAccount.PROVIDER_GOOGLE,
            "email": email,
            "email_verified": verified,
            "first_name": first_name,
            "last_name": last_name,
            "full_name": full_name,
            "picture_url": picture_url[:500],
            "last_login_at": now,
        },
    )
    # Sync UserProfile non-destructively (never overwrites existing role!)
    profile, _ = UserProfile.objects.get_or_create(user=user)
    profile.is_google_account = True
    if not profile.full_name:
        profile.full_name = full_name
    if picture_url:
        profile.profile_picture_url = picture_url[:500]
    if verified:
        profile.email_verified = True
    profile.save(update_fields=["is_google_account", "full_name", "profile_picture_url", "email_verified", "updated_at"])
    return social
