"""Idempotent command to seed IntelliCareer sample categories and opportunities into the database."""

from django.core.management.base import BaseCommand

from accountapp.data import CATEGORIES, DEMO_INTERNSHIPS, DEMO_JOBS
from accountapp.models import JobCategory, Opportunity


class Command(BaseCommand):
    help = "Seed sample JobCategory and Opportunity records (safe to re-run)."

    def handle(self, *args, **options):
        cat_map = {}
        for idx, cat in enumerate(CATEGORIES):
            obj, _ = JobCategory.objects.update_or_create(
                slug=cat["slug"],
                defaults={
                    "title": cat["title"],
                    "description": cat["description"],
                    "skills": ", ".join(cat.get("skills", [])),
                    "icon": cat.get("icon", "briefcase"),
                    "accent": cat.get("accent", "blue"),
                    "display_order": idx,
                },
            )
            cat_map[cat["slug"]] = obj

        for job in DEMO_JOBS:
            Opportunity.objects.update_or_create(
                slug=job["slug"],
                defaults={
                    "opportunity_type": Opportunity.TYPE_JOB,
                    "title": job["title"],
                    "company": job["company"],
                    "company_initials": job.get("company_initials", ""),
                    "logo_bg": job.get("logo_bg", "#2563EB"),
                    "category": cat_map.get(job.get("category")),
                    "location": job["location"],
                    "work_mode": job["work_mode"],
                    "job_type": job.get("job_type", "Full-Time"),
                    "experience": job.get("experience", "0–2 Years"),
                    "salary": job.get("salary", ""),
                    "skills": ", ".join(job.get("skills", [])),
                    "description": job["description"],
                    "responsibilities": "\n".join(job.get("responsibilities", [])),
                    "requirements": "\n".join(job.get("requirements", [])),
                    "is_featured": bool(job.get("featured", False)),
                    "is_sample": True,
                    "is_active": True,
                },
            )

        for intern in DEMO_INTERNSHIPS:
            Opportunity.objects.update_or_create(
                slug=intern["slug"],
                defaults={
                    "opportunity_type": Opportunity.TYPE_INTERNSHIP,
                    "title": intern["title"],
                    "company": intern["company"],
                    "company_initials": intern.get("company_initials", ""),
                    "logo_bg": intern.get("logo_bg", "#7C3AED"),
                    "category": cat_map.get(intern.get("category")),
                    "location": intern["location"],
                    "work_mode": intern["work_mode"],
                    "duration": intern.get("duration", ""),
                    "stipend": intern.get("stipend", ""),
                    "skills": ", ".join(intern.get("skills", [])),
                    "description": intern["description"],
                    "responsibilities": "\n".join(intern.get("responsibilities", [])),
                    "requirements": "\n".join(intern.get("requirements", [])),
                    "is_featured": False,
                    "is_sample": True,
                    "is_active": True,
                },
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {JobCategory.objects.count()} categories and {Opportunity.objects.count()} opportunities."
            )
        )
