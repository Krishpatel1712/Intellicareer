"""Send reminder emails for scheduled interviews occurring today or tomorrow.

Usage (manual or scheduled via cron / Windows Task Scheduler):
    python manage.py send_interview_reminders
"""

from datetime import date, timedelta

from django.core.management.base import BaseCommand

from accountapp.email_service import send_interview_reminder_email
from companyapp.models import Interview


class Command(BaseCommand):
    help = "Send HTML reminder emails for upcoming scheduled interviews (today and tomorrow)."

    def handle(self, *args, **options):
        today = date.today()
        tomorrow = today + timedelta(days=1)
        qs = Interview.objects.filter(
            status__in=[Interview.STATUS_SCHEDULED, Interview.STATUS_RESCHEDULED],
            interview_date__in=[today, tomorrow],
        ).select_related("student", "company", "opportunity")

        sent_cnt = 0
        for iv in qs:
            if send_interview_reminder_email(iv):
                sent_cnt += 1

        self.stdout.write(self.style.SUCCESS(f"Interview reminders processed: {sent_cnt} email(s) sent."))
