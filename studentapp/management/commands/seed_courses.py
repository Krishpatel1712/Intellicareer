"""Seed all 8 core IntelliCareer E-Learning courses with lessons, videos, PDF notes, and quizzes.

Usage:
    python manage.py seed_courses

Idempotent: safe to run repeatedly without creating duplicates.
"""

from __future__ import annotations

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction

from accountapp.models import JobCategory
from studentapp.models import (
    Course,
    CourseNote,
    CourseQuiz,
    CourseQuizQuestion,
    CourseVideo,
    Lesson,
)
from studentapp.pdf_utils import build_resume_pdf_bytes

COURSES_DATA = [
    {
        "slug": "python-programming",
        "title": "Python Programming",
        "category_slug": "python",
        "accent_color": "#2563EB",
        "instructor": "IntelliCareer Faculty",
        "level": "Beginner",
        "duration": "6 Weeks",
        "description": "Master Python syntax, data structures, functions, OOP, file handling, and real problem solving from scratch.",
        "lessons": [
            ("Python Basics & Variables", "Variables, Data Types, Input/Output, Operators", "Write a CLI calculator supporting +, -, *, /.", "https://www.youtube.com/watch?v=_uQrJ0TkZlc", 20),
            ("Control Flow & Functions", "if/else, loops, functions, lambda, comprehensions", "Build a student grade analyzer using functions.", "https://www.youtube.com/watch?v=kqtD5dpn9C8", 25),
            ("Object-Oriented Python", "Classes, Objects, Inheritance, Encapsulation, Modules", "Model a BankAccount class with deposit and withdraw.", "https://www.youtube.com/watch?v=ZDa-Z5JzLYM", 30),
        ],
        "quiz": [
            ("Which keyword defines a function in Python?", "func", "def", "function", "define", "B", "Python uses the 'def' keyword."),
            ("Which data type is immutable?", "list", "dict", "tuple", "set", "C", "Tuples cannot be modified after creation."),
            ("What does len([10, 20, 30]) return?", "2", "3", "30", "Error", "B", "The list contains 3 elements."),
        ],
    },
    {
        "slug": "python-django",
        "title": "Python Django",
        "category_slug": "python",
        "accent_color": "#059669",
        "instructor": "IntelliCareer Backend Team",
        "level": "Intermediate",
        "duration": "6 Weeks",
        "description": "Build secure, database-backed web applications with Django models, views, templates, forms, auth, and ORM.",
        "lessons": [
            ("Django Project & MVT Architecture", "Projects vs Apps, URLs, Views, Templates", "Create a hello-world Django app with URL routing.", "https://www.youtube.com/watch?v=F5mRW0jo-U4", 25),
            ("Models, Migrations & ORM", "Model fields, ForeignKey, makemigrations, migrate, QuerySets", "Design a Blog Post & Comment model pair.", "https://www.youtube.com/watch?v=rHux0gMZ3Eg", 30),
            ("Forms, Auth & Deployment", "CSRF, Login/Logout, Decorators, WhiteNoise", "Protect a dashboard view with @login_required.", "https://www.youtube.com/watch?v=UmljXZIypDc", 25),
        ],
        "quiz": [
            ("Which file maps URL paths to views in a Django app?", "models.py", "urls.py", "admin.py", "apps.py", "B", "urls.py stores urlpatterns."),
            ("Which command generates migration files?", "migrate", "runserver", "makemigrations", "collectstatic", "C", "makemigrations detects model changes."),
            ("Which tag protects POST forms from CSRF attacks?", "{% safe %}", "{% csrf_token %}", "{% auth %}", "{% token %}", "B", "{% csrf_token %} embeds the anti-CSRF token."),
        ],
    },
    {
        "slug": "html-css-javascript",
        "title": "HTML, CSS and JavaScript",
        "category_slug": "web-development",
        "accent_color": "#EA580C",
        "instructor": "IntelliCareer Frontend Team",
        "level": "Beginner",
        "duration": "5 Weeks",
        "description": "Learn semantic HTML5, modern responsive CSS3 (Flexbox & Grid), and interactive ES6+ JavaScript DOM programming.",
        "lessons": [
            ("Semantic HTML5 Fundamentals", "Headings, Forms, Accessibility, Semantic tags", "Build a semantic portfolio landing page.", "https://www.youtube.com/watch?v=pQN-pnXPaVg", 20),
            ("CSS3 Flexbox, Grid & Responsive Design", "Box model, Flexbox, CSS Grid, Media queries", "Create a 3-column responsive card grid.", "https://www.youtube.com/watch?v=1Rs2ND1ryYc", 25),
            ("JavaScript DOM & Events", "let/const, DOM selectors, event listeners, fetch API", "Implement a live search filter on a list.", "https://www.youtube.com/watch?v=W6NZfCO5SIk", 30),
        ],
        "quiz": [
            ("Which CSS layout module excels at 2D rows & columns?", "Flexbox", "Grid", "Float", "Inline", "B", "CSS Grid handles 2D layouts natively."),
            ("Which keyword declares a block-scoped constant in JS?", "var", "let", "const", "static", "C", "'const' creates a read-only binding."),
            ("Which HTML element defines the main page navigation?", "<section>", "<aside>", "<nav>", "<header>", "C", "<nav> semantically marks navigation links."),
        ],
    },
    {
        "slug": "bootstrap",
        "title": "Bootstrap",
        "category_slug": "web-development",
        "accent_color": "#7C3AED",
        "instructor": "IntelliCareer Frontend Team",
        "level": "Beginner",
        "duration": "3 Weeks",
        "description": "Design mobile-first dashboards, forms, navbars, modals, and responsive grids rapidly using Bootstrap 5.",
        "lessons": [
            ("Bootstrap 5 Grid System", "Containers, Rows, Cols, Breakpoints, Gutters", "Build a 4-card KPI row that stacks on mobile.", "https://www.youtube.com/watch?v=-qfEOE4vtxE", 20),
            ("Components: Navbar, Cards & Forms", "Navbar, Alerts, Cards, Badges, Input Groups", "Build a responsive job filter card.", "https://www.youtube.com/watch?v=4sosXZsdy-s", 20),
            ("Modals, Dropdowns & Utilities", "Modals, Tooltips, Spacing, Flex utilities", "Add a confirmation modal for delete actions.", "https://www.youtube.com/watch?v=O_9u1P5YjVc", 15),
        ],
        "quiz": [
            ("How many columns does Bootstrap's grid system have?", "8", "10", "12", "16", "C", "Bootstrap uses a 12-column responsive grid."),
            ("Which class creates a primary button in Bootstrap 5?", "button-blue", "btn btn-primary", "bt-main", "primary-btn", "B", "'btn btn-primary' styles primary buttons."),
            ("Which breakpoint targets tablets (>=768px)?", "sm", "md", "lg", "xl", "B", "md applies at >=768px viewport width."),
        ],
    },
    {
        "slug": "mysql-database-management",
        "title": "MySQL and Database Management",
        "category_slug": "data-analytics",
        "accent_color": "#0284C7",
        "instructor": "IntelliCareer Data Team",
        "level": "Intermediate",
        "duration": "5 Weeks",
        "description": "Master relational database design, normalization, SQL joins, indexing, constraints, and MySQL administration.",
        "lessons": [
            ("Relational Modeling & Keys", "Tables, Primary/Foreign keys, 1NF-3NF Normalization", "Design normalized tables for Students & Courses.", "https://www.youtube.com/watch?v=7S_tz1z_5bA", 25),
            ("SQL Queries, Joins & Aggregations", "SELECT, WHERE, INNER/LEFT JOIN, GROUP BY, HAVING", "Write a query counting applications per company.", "https://www.youtube.com/watch?v=HXV3zeQKqGY", 30),
            ("Indexes, Transactions & Backups", "B-Tree Indexes, ACID, mysqldump, Security", "Practice exporting a database using mysqldump.", "https://www.youtube.com/watch?v=5OdVJbNCSso", 25),
        ],
        "quiz": [
            ("Which SQL clause filters grouped aggregate rows?", "WHERE", "ORDER BY", "HAVING", "LIMIT", "C", "HAVING filters results after GROUP BY."),
            ("Which key enforces uniqueness and links tables?", "Check Key", "Foreign Key", "Index Key", "View Key", "B", "Foreign keys enforce referential integrity."),
            ("Which command exports a MySQL database backup?", "mysqlimport", "mysqldump", "mysqlshow", "mysqladmin", "B", "mysqldump generates SQL backup dumps."),
        ],
    },
    {
        "slug": "git-and-github",
        "title": "Git and GitHub",
        "category_slug": "web-development",
        "accent_color": "#0F172A",
        "instructor": "IntelliCareer DevOps Team",
        "level": "Beginner",
        "duration": "2 Weeks",
        "description": "Collaborate like a pro with Git commits, branches, pull requests, merge conflict resolution, and .gitignore hygiene.",
        "lessons": [
            ("Git Essentials & Workflow", "init, status, add, commit, log, .gitignore", "Initialize a repo and ignore .env and __pycache__.", "https://www.youtube.com/watch?v=RGOj5yH7evk", 20),
            ("Branching, Merging & Conflicts", "branch, checkout/switch, merge, stash, diff", "Create a feature branch and merge cleanly.", "https://www.youtube.com/watch?v=8JJ101D3knE", 20),
            ("GitHub Collaboration & PRs", "remote, push, pull, Pull Requests, Issues", "Open a PR with clear description and checklist.", "https://www.youtube.com/watch?v=SWYqp7iY_Tc", 15),
        ],
        "quiz": [
            ("Which file prevents secrets like .env from being committed?", ".gitkeep", ".gitignore", ".env.lock", "README.md", "B", ".gitignore lists untracked ignored patterns."),
            ("Which command downloads remote commits and merges them?", "git push", "git pull", "git init", "git clone", "B", "git pull fetches and merges remote changes."),
            ("Which command shows modified and staged files?", "git list", "git info", "git status", "git check", "C", "git status summarizes working tree state."),
        ],
    },
    {
        "slug": "rest-api-development",
        "title": "REST API Development",
        "category_slug": "python",
        "accent_color": "#4F46E5",
        "instructor": "IntelliCareer Backend Team",
        "level": "Intermediate",
        "duration": "4 Weeks",
        "description": "Build production RESTful APIs with Django REST Framework, serializers, JWT authentication, pagination, and testing.",
        "lessons": [
            ("HTTP Methods, Status Codes & JSON", "GET/POST/PUT/PATCH/DELETE, 200/201/400/401/404", "Design REST routes for a Jobs API.", "https://www.youtube.com/watch?v=-MTSQjw5DrM", 20),
            ("DRF Serializers & ViewSets", "ModelSerializer, Validation, APIView, Routers", "Build a validated JobSerializer endpoint.", "https://www.youtube.com/watch?v=c708Nf0cHrs", 25),
            ("Authentication, Permissions & Pagination", "JWT, Session Auth, Throttling, PageNumberPagination", "Secure write endpoints with IsAuthenticated.", "https://www.youtube.com/watch?v=0sMtoedWAF0", 25),
        ],
        "quiz": [
            ("Which HTTP status code indicates a resource was created?", "200", "201", "204", "301", "B", "201 Created signals a newly created resource."),
            ("Which DRF component converts models to JSON?", "Middleware", "Serializer", "Template", "Migration", "B", "Serializers handle serialization and validation."),
            ("Which HTTP method updates part of a resource?", "GET", "POST", "PATCH", "DELETE", "C", "PATCH performs partial updates."),
        ],
    },
    {
        "slug": "web-development-projects",
        "title": "Web Development Projects",
        "category_slug": "react",
        "accent_color": "#DB2777",
        "instructor": "IntelliCareer Mentors",
        "level": "Advanced",
        "duration": "6 Weeks",
        "description": "Apply full-stack skills by building portfolio-ready job portal, e-learning, and analytics capstone projects.",
        "lessons": [
            ("Project Planning & Wireframing", "Requirements, ER diagrams, UI flows, milestones", "Draft a clean schema for a portfolio project.", "https://www.youtube.com/watch?v=3JluqTojuME", 25),
            ("Full-Stack Feature Implementation", "CRUD, Search, Auth, File Uploads, Notifications", "Implement search + pagination for a directory.", "https://www.youtube.com/watch?v=PkZNo7MFNFg", 35),
            ("Testing, Security & Deployment", "Unit tests, DEBUG=False, Env vars, WhiteNoise", "Write tests covering auth and form validation.", "https://www.youtube.com/watch?v=6vK4s9hY9z4", 30),
        ],
        "quiz": [
            ("What should DEBUG be set to in production?", "True", "False", "1", "Auto", "B", "DEBUG=False prevents leaking technical tracebacks."),
            ("Where should API secrets and passwords be stored?", "HTML templates", "Public JS", "Environment variables", "README.md", "C", "Use environment variables excluded from Git."),
            ("Why write automated Django tests before deploying?", "Slower builds", "Catch regressions early", "Hide bugs", "Skip migrations", "B", "Automated tests verify critical flows safely."),
        ],
    },
]


def _make_lesson_pdf_bytes(course_title: str, lesson_title: str, topics: str, exercise: str) -> bytes:
    return build_resume_pdf_bytes(
        {
            "full_name": f"{course_title}",
            "headline": f"IntelliCareer Course Notes — {lesson_title}",
            "contact_info": "IntelliCareer E-Learning Platform",
            "summary": f"Lesson Overview:\n{lesson_title}\n\nThis downloadable study sheet summarizes the key topics and hands-on practice task for this lesson.",
            "skills": topics,
            "experience": f"Practice Exercise:\n{exercise}",
            "education": "Keep practicing consistently and complete the lesson quiz to track your progress.",
            "projects": "",
            "certifications": "",
            "achievements": "",
        }
    )


class Command(BaseCommand):
    help = "Seed the 8 IntelliCareer E-Learning courses with lessons, videos, PDF notes, and quizzes."

    @transaction.atomic
    def handle(self, *args, **options):
        created_courses = 0
        created_lessons = 0
        created_notes = 0
        created_quizzes = 0

        for idx, data in enumerate(COURSES_DATA, start=1):
            cat = JobCategory.objects.filter(slug=data["category_slug"]).first()
            course, c_created = Course.objects.update_or_create(
                slug=data["slug"],
                defaults={
                    "title": data["title"],
                    "category": cat,
                    "description": data["description"],
                    "accent_color": data["accent_color"],
                    "instructor": data["instructor"],
                    "level": data["level"],
                    "duration": data["duration"],
                    "is_published": True,
                    "display_order": idx,
                },
            )
            if c_created:
                created_courses += 1

            for l_order, (l_title, l_topics, l_exercise, l_yt, l_mins) in enumerate(data["lessons"], start=1):
                lesson, l_created = Lesson.objects.update_or_create(
                    course=course,
                    title=l_title,
                    defaults={
                        "description": f"Learn {l_topics.lower()} with practical IntelliCareer examples.",
                        "topics": l_topics,
                        "practice_exercise": l_exercise,
                        "order": l_order,
                        "duration_minutes": l_mins,
                    },
                )
                if l_created:
                    created_lessons += 1

                CourseVideo.objects.update_or_create(
                    course=course,
                    lesson=lesson,
                    title=f"{l_title} — Video Lecture",
                    defaults={
                        "description": f"Guided walkthrough covering {l_topics}.",
                        "youtube_url": l_yt,
                        "order": 1,
                        "duration_minutes": l_mins,
                    },
                )

                note, n_created = CourseNote.objects.get_or_create(
                    course=course,
                    lesson=lesson,
                    title=f"{l_title} — Study Notes (PDF)",
                    defaults={
                        "description": f"Quick reference PDF covering {l_topics}.",
                        "order": 1,
                    },
                )
                if n_created or not note.pdf_file:
                    pdf_bytes = _make_lesson_pdf_bytes(course.title, l_title, l_topics, l_exercise)
                    fname = f"{course.slug}-lesson-{l_order}.pdf"
                    note.pdf_file.save(fname, ContentFile(pdf_bytes), save=True)
                    created_notes += 1

            quiz, q_created = CourseQuiz.objects.get_or_create(
                course=course,
                title=f"{course.title} — Mastery Quiz",
                defaults={
                    "description": f"Test your understanding of {course.title} key concepts.",
                    "passing_percentage": 60,
                },
            )
            if q_created:
                created_quizzes += 1
            for q_order, (qt, oa, ob, oc, od, correct, expl) in enumerate(data["quiz"], start=1):
                CourseQuizQuestion.objects.update_or_create(
                    quiz=quiz,
                    question_text=qt,
                    defaults={
                        "option_a": oa,
                        "option_b": ob,
                        "option_c": oc,
                        "option_d": od,
                        "correct_option": correct,
                        "explanation": expl,
                        "order": q_order,
                    },
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Courses seeded: {created_courses} new courses (total 8), "
                f"{created_lessons} new lessons, {created_notes} PDF notes generated, {created_quizzes} quizzes."
            )
        )
