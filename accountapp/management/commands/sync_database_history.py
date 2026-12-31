"""Idempotently backfill CompanyJoinHistory, RegistrationHistory, and LoginHistory.user_role.

Preserves all existing database records and IDs with zero duplicates.
Usage:
    python manage.py sync_database_history
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from accountapp.auth_tracking import _resolve_user_role, record_company_join, record_registration_event
from accountapp.models import LoginHistory, UserProfile
from companyapp.models import CompanyJoinHistory, CompanyProfile


class Command(BaseCommand):
    help = "Backfill CompanyJoinHistory, RegistrationHistory, and LoginHistory.user_role without duplicates."

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        reg_count = 0
        for u in User.objects.all().select_related("profile"):
            prof = getattr(u, "profile", None)
            method = prof.registration_method if prof else UserProfile.METHOD_EMAIL
            verified = bool(prof and prof.email_verified)
            record_registration_event(u, method=method, verified=verified)
            reg_count += 1

        join_count = 0
        for cp in CompanyProfile.objects.all().select_related("user"):
            if record_company_join(cp):
                join_count += 1

        role_updated = 0
        for lh in LoginHistory.objects.filter(user_role="", user__isnull=False).select_related("user"):
            lh.user_role = _resolve_user_role(lh.user)
            lh.save(update_fields=["user_role"])
            role_updated += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"History synced: {reg_count} user registration records, "
                f"{join_count} company join records (total {CompanyJoinHistory.objects.count()}), "
                f"{role_updated} login history roles updated."
            )
        )
