"""Secure encrypted Gmail SMTP configuration management for IntelliCareer AdminApp.

- Encrypts the Gmail App Password using Fernet symmetric encryption derived from
  EMAIL_CONFIG_ENCRYPTION_KEY (or Django SECRET_KEY) via SHA-256.
- Never stores plaintext passwords in the database, logs, history, or HTML responses.
- Validates and tests SMTP connection + TLS + authentication BEFORE saving/activating.
- Dynamically applies active settings so all Django email features pick them up immediately.
"""

from __future__ import annotations

import base64
import hashlib
import os
import smtplib
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from .models import EmailConfiguration, EmailConfigurationHistory

_PLACEHOLDER_PW = "YOUR_NEW_GMAIL_APP_PASSWORD"


def _get_fernet() -> Fernet:
    raw_secret = (
        os.getenv("EMAIL_CONFIG_ENCRYPTION_KEY")
        or getattr(settings, "EMAIL_CONFIG_ENCRYPTION_KEY", "")
        or getattr(settings, "SECRET_KEY", "intellicareer")
    )
    key = base64.urlsafe_b64encode(hashlib.sha256(raw_secret.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return ""


def get_active_email_config_obj() -> EmailConfiguration | None:
    try:
        return EmailConfiguration.objects.filter(is_active=True).order_by("-updated_at").first()
    except Exception:
        return None


def get_effective_smtp_settings() -> dict[str, Any]:
    """Return active SMTP settings from encrypted DB override, falling back cleanly to .env/settings."""
    cfg = get_active_email_config_obj()
    if cfg:
        decrypted_pw = decrypt_secret(cfg.encrypted_app_password)
        return {
            "source": "database",
            "obj": cfg,
            "host": cfg.smtp_host,
            "port": cfg.smtp_port,
            "use_tls": bool(cfg.use_tls),
            "sender_email": cfg.sender_email,
            "password": decrypted_pw,
            "password_configured": bool(decrypted_pw),
            "backend": "django.core.mail.backends.smtp.EmailBackend" if decrypted_pw else getattr(settings, "EMAIL_BACKEND", ""),
            "last_test_at": cfg.last_test_at,
            "last_test_status": cfg.last_test_status,
            "last_test_message": cfg.last_test_message,
        }

    env_user = (getattr(settings, "EMAIL_HOST_USER", "") or "").strip()
    env_pw = getattr(settings, "EMAIL_HOST_PASSWORD", "") or ""
    pw_ok = bool(env_pw and env_pw != _PLACEHOLDER_PW)
    return {
        "source": "env",
        "obj": None,
        "host": getattr(settings, "EMAIL_HOST", "smtp.gmail.com"),
        "port": int(getattr(settings, "EMAIL_PORT", 587)),
        "use_tls": bool(getattr(settings, "EMAIL_USE_TLS", True)),
        "sender_email": env_user or getattr(settings, "DEFAULT_FROM_EMAIL", ""),
        "password": env_pw if pw_ok else "",
        "password_configured": bool(env_user and pw_ok),
        "backend": getattr(settings, "EMAIL_BACKEND", ""),
        "last_test_at": None,
        "last_test_status": "",
        "last_test_message": "",
    }


def apply_runtime_smtp_settings(cfg: EmailConfiguration) -> None:
    """Dynamically update in-process Django settings so PasswordResetView & all mailers pick up changes."""
    decrypted_pw = decrypt_secret(cfg.encrypted_app_password)
    if not decrypted_pw:
        return
    settings.EMAIL_HOST = cfg.smtp_host
    settings.EMAIL_PORT = cfg.smtp_port
    settings.EMAIL_USE_TLS = bool(cfg.use_tls)
    settings.EMAIL_HOST_USER = cfg.sender_email
    settings.EMAIL_HOST_PASSWORD = decrypted_pw
    settings.DEFAULT_FROM_EMAIL = cfg.sender_email
    if "locmem" not in str(getattr(settings, "EMAIL_BACKEND", "")).lower():
        settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"


def validate_smtp_fields(*, host: str, port_raw: str, sender_email: str, password: str, allow_existing_password: bool) -> tuple[bool, str, int]:
    """Validate SMTP form inputs strictly; return (ok, error_message, parsed_port)."""
    host_clean = (host or "").strip()
    email_clean = (sender_email or "").strip().lower()
    if not host_clean or " " in host_clean:
        return False, "Please enter a valid SMTP Host (e.g., smtp.gmail.com).", 0
    try:
        port = int(str(port_raw).strip())
        if port < 1 or port > 65535:
            raise ValueError
    except (TypeError, ValueError):
        return False, "SMTP Port must be a valid number between 1 and 65535.", 0
    try:
        validate_email(email_clean)
    except ValidationError:
        return False, "Please enter a valid Sender Gmail Address.", 0
    if not password and not allow_existing_password:
        return False, "Please enter the Gmail App Password for this sender address.", 0
    return True, "", port


def test_smtp_connection(*, host: str, port: int, use_tls: bool, sender_email: str, password: str, timeout: int = 15) -> tuple[bool, str]:
    """Verify SMTP connectivity, TLS negotiation, and authentication without ever exposing credentials."""
    if not password:
        return False, "No Gmail App Password is available to test authentication."
    server = None
    try:
        server = smtplib.SMTP(host, port, timeout=timeout)
        server.ehlo()
        if use_tls:
            server.starttls()
            server.ehlo()
        server.login(sender_email, password)
        return True, f"SMTP connection, TLS ({'enabled' if use_tls else 'disabled'}), and authentication succeeded for {sender_email}."
    except smtplib.SMTPAuthenticationError:
        return False, "SMTP authentication failed. Verify 2-Step Verification and your 16-character Gmail App Password."
    except (smtplib.SMTPException, OSError) as exc:
        return False, f"SMTP connection failed ({exc.__class__.__name__}). Check SMTP host, port, TLS setting, and network access."
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass


def save_verified_smtp_config(
    *,
    admin_user,
    host: str,
    port: int,
    use_tls: bool,
    sender_email: str,
    password: str,
    test_message: str,
) -> EmailConfiguration:
    """Persist verified SMTP configuration with encrypted App Password and log history atomically."""
    prev_effective = get_effective_smtp_settings()
    prev_sender = (prev_effective.get("sender_email") or "").strip()
    now = timezone.now()

    with transaction.atomic():
        EmailConfiguration.objects.filter(is_active=True).update(is_active=False)
        cfg = EmailConfiguration.objects.create(
            smtp_host=host.strip(),
            smtp_port=port,
            use_tls=bool(use_tls),
            sender_email=sender_email.strip().lower(),
            encrypted_app_password=encrypt_secret(password),
            is_active=True,
            last_test_at=now,
            last_test_status="Success",
            last_test_message=test_message[:255],
            updated_by=admin_user,
        )
        EmailConfigurationHistory.objects.create(
            admin_user=admin_user,
            previous_sender_email=prev_sender,
            new_sender_email=cfg.sender_email,
            smtp_host=cfg.smtp_host,
            smtp_port=cfg.smtp_port,
            use_tls=cfg.use_tls,
            test_status="Success",
            notes="Configuration verified, saved, and activated.",
        )

    apply_runtime_smtp_settings(cfg)
    return cfg
