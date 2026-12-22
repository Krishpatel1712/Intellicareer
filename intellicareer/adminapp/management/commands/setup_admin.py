"""Idempotent management command to create/configure the authorized AdminApp user.

Reads ADMIN_EMAIL and ADMIN_PASSWORD strictly from environment variables / local .env.
Never hardcodes credentials in source code.
"""

import os

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction

from accountapp.models import UserProfile


class Command(BaseCommand):
    help = "Create or configure the authorized IntelliCareer Admin account from environment variables."

    def handle(self, *args, **options):
        email = (os.getenv("ADMIN_EMAIL") or "").strip().lower()
        password = os.getenv("ADMIN_PASSWORD") or ""

        if not email or not password:
            raise CommandError(
                "ADMIN_EMAIL and ADMIN_PASSWORD must be set in your environment or local .env file."
            )

        try:
            validate_email(email)
        except ValidationError as exc:
            raise CommandError(f"Invalid ADMIN_EMAIL: {email}") from exc

        with transaction.atomic():
            existing = User.objects.filter(email__iexact=email).order_by("id").first()
            if existing:
                user = existing
                action = "updated"
            else:
                base_username = email.split("@", 1)[0][:24] or "admin"
                username = base_username
                idx = 1
                while User.objects.filter(username__iexact=username).exists():
                    username = f"{base_username[:18]}_{idx}"
                    idx += 1
                user = User(username=username, email=email)
                action = "created"

            user.email = email
            user.is_active = True
            user.is_staff = True
            user.is_superuser = True
            user.set_password(password)
            user.save()

            profile, _ = UserProfile.objects.get_or_create(
                user=user,
                defaults={"role": UserProfile.ROLE_ADMIN, "profile_completed": True},
            )
            profile.role = UserProfile.ROLE_ADMIN
            profile.profile_completed = True
            profile.save(update_fields=["role", "profile_completed", "updated_at"])

        self.stdout.write(
            self.style.SUCCESS(
                f"Admin account {action} successfully for {user.email} (username: {user.username}, "
                f"is_staff={user.is_staff}, is_superuser={user.is_superuser}, role={profile.role})."
            )
        )
