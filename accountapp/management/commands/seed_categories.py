"""Idempotent management command to seed the 8 core IntelliCareer career categories.

Never inserts fake Job or Internship records.
"""

from django.core.management.base import BaseCommand

from accountapp.models import JobCategory

CORE_CATEGORIES = [
    {
        "slug": "python",
        "title": "Python Development",
        "description": "Build your career in Python programming, Django development and backend technologies.",
        "skills": "Python, Django, Flask, REST API, SQL",
        "icon": "python",
        "accent": "blue",
        "display_order": 1,
    },
    {
        "slug": "web-development",
        "title": "Web Development",
        "description": "Create modern, responsive and dynamic websites using frontend and backend technologies.",
        "skills": "HTML, CSS, JavaScript, Bootstrap, PHP",
        "icon": "code",
        "accent": "indigo",
        "display_order": 2,
    },
    {
        "slug": "react",
        "title": "React Development",
        "description": "Develop interactive and modern user interfaces using React and JavaScript.",
        "skills": "React.js, JavaScript, JSX, Redux, API Integration",
        "icon": "react",
        "accent": "sky",
        "display_order": 3,
    },
    {
        "slug": "java",
        "title": "Java Development",
        "description": "Build enterprise applications and backend systems using Java technologies.",
        "skills": "Java, Spring Boot, Hibernate, MySQL, OOP",
        "icon": "java",
        "accent": "amber",
        "display_order": 4,
    },
    {
        "slug": "data-analytics",
        "title": "Data Analytics",
        "description": "Analyze data, create reports and discover useful business insights.",
        "skills": "Python, SQL, Excel, Power BI, Statistics",
        "icon": "chart",
        "accent": "emerald",
        "display_order": 5,
    },
    {
        "slug": "ui-ux-design",
        "title": "UI/UX Design",
        "description": "Design attractive, user-friendly interfaces and improve digital experiences.",
        "skills": "Figma, Wireframing, Prototyping, UI Design, UX Research",
        "icon": "palette",
        "accent": "purple",
        "display_order": 6,
    },
    {
        "slug": "digital-marketing",
        "title": "Digital Marketing",
        "description": "Grow brands through digital campaigns, social media and online marketing strategies.",
        "skills": "SEO, Social Media Marketing, Google Ads, Content Marketing, Analytics",
        "icon": "megaphone",
        "accent": "rose",
        "display_order": 7,
    },
    {
        "slug": "mobile-development",
        "title": "Mobile App Development",
        "description": "Create mobile applications for Android and iOS platforms.",
        "skills": "Flutter, Dart, Kotlin, Android, Firebase",
        "icon": "smartphone",
        "accent": "teal",
        "display_order": 8,
    },
]


class Command(BaseCommand):
    help = "Create or update the 8 core IntelliCareer JobCategory records (idempotent, no fake listings)."

    def handle(self, *args, **options):
        created = 0
        updated = 0
        for item in CORE_CATEGORIES:
            _, was_created = JobCategory.objects.update_or_create(
                slug=item["slug"],
                defaults={
                    "title": item["title"],
                    "description": item["description"],
                    "skills": item["skills"],
                    "icon": item["icon"],
                    "accent": item["accent"],
                    "display_order": item["display_order"],
                },
            )
            if was_created:
                created += 1
            else:
                updated += 1
        self.stdout.write(
            self.style.SUCCESS(f"Core categories synced: {created} created, {updated} updated (total {len(CORE_CATEGORIES)}).")
        )
