"""Idempotent seed command for StudentApp MCQ Skill Assessments."""

from django.core.management.base import BaseCommand

from studentapp.models import Assessment, AssessmentQuestion

ASSESSMENTS_SEED = [
    {
        "slug": "python-fundamentals",
        "title": "Python Fundamentals",
        "description": "Core Python syntax, data structures, functions, and OOP concepts.",
        "difficulty": "Beginner",
        "duration_minutes": 10,
        "questions": [
            ("Which Python data type is immutable?", "list", "dict", "tuple", "set", "C", "Tuples cannot be modified after creation."),
            ("What does `len({'a': 1, 'b': 2})` return?", "1", "2", "4", "Error", "B", "len() returns the number of key-value pairs."),
            ("Which keyword creates a generator function in Python?", "return", "yield", "gen", "async", "B", "`yield` produces values lazily one at a time."),
            ("Which method adds a single element to the end of a list?", "append()", "extend()", "insert()", "push()", "A", "append(item) adds one element at the end of a list."),
            ("What is the output of `bool([])` in Python?", "True", "False", "None", "Error", "B", "Empty collections evaluate to False in Python."),
        ],
    },
    {
        "slug": "django-web-development",
        "title": "Django Web Development",
        "description": "Models, ORM queries, views, URLs, templates, and CSRF protection.",
        "difficulty": "Intermediate",
        "duration_minutes": 12,
        "questions": [
            ("Which template tag protects POST forms from cross-site request forgery?", "{% auth %}", "{% csrf_token %}", "{% safe %}", "{% token %}", "B", "{% csrf_token %} renders a hidden token verified by CsrfViewMiddleware."),
            ("Which ORM method returns a single object or raises HTTP 404?", "get_object()", "find_or_404()", "get_object_or_404()", "fetch_one()", "C", "django.shortcuts.get_object_or_404 handles missing records cleanly."),
            ("What command creates migration files after changing models.py?", "manage.py migrate", "manage.py makemigrations", "manage.py syncdb", "manage.py check", "B", "makemigrations detects model changes and writes migration files."),
            ("Which decorator restricts a view to authenticated users?", "@auth_only", "@login_required", "@require_user", "@private_view", "B", "@login_required redirects unauthenticated visitors to LOGIN_URL."),
            ("Which Django field links one User to exactly one Profile?", "ForeignKey", "ManyToManyField", "OneToOneField", "CharField", "C", "OneToOneField enforces a unique 1-to-1 relationship."),
        ],
    },
    {
        "slug": "sql-data-analytics",
        "title": "SQL & Data Analytics",
        "description": "Joins, filtering, aggregation, and spreadsheet/BI fundamentals.",
        "difficulty": "Beginner",
        "duration_minutes": 10,
        "questions": [
            ("Which SQL clause filters grouped aggregate results?", "WHERE", "HAVING", "ORDER BY", "GROUP BY", "B", "HAVING filters groups after GROUP BY aggregation."),
            ("Which JOIN returns all rows from the left table and matched rows from the right?", "INNER JOIN", "LEFT JOIN", "RIGHT JOIN", "CROSS JOIN", "B", "LEFT JOIN preserves every row from the left table."),
            ("Which aggregate function counts non-NULL values in a column?", "SUM()", "TOTAL()", "COUNT()", "LEN()", "C", "COUNT(column) counts non-NULL entries."),
            ("Which SQL keyword removes duplicate rows from a SELECT result?", "UNIQUE", "DISTINCT", "FILTER", "ONLY", "B", "SELECT DISTINCT eliminates duplicate rows."),
            ("In Power BI, which language is used for calculated measures?", "SQL", "DAX", "CSS", "VBA", "B", "Data Analysis Expressions (DAX) powers Power BI measures."),
        ],
    },
    {
        "slug": "frontend-web-basics",
        "title": "HTML, CSS & JavaScript",
        "description": "Responsive layout, semantic HTML, DOM manipulation, and modern JS.",
        "difficulty": "Beginner",
        "duration_minutes": 10,
        "questions": [
            ("Which CSS layout module excels at two-dimensional rows and columns?", "Flexbox", "CSS Grid", "float", "inline-block", "B", "CSS Grid handles 2D layouts natively."),
            ("Which JavaScript method selects the first element matching a CSS selector?", "getElements()", "querySelector()", "findCSS()", "selectOne()", "B", "document.querySelector() returns the first matching Element."),
            ("Which HTML attribute provides accessible text when an image fails to load?", "title", "alt", "label", "caption", "B", "The alt attribute improves accessibility and fallback display."),
            ("Which keyword declares a block-scoped variable that cannot be reassigned?", "var", "let", "const", "static", "C", "const prevents reassignment within its block scope."),
            ("Which CSS unit scales relative to the root html font size?", "em", "rem", "px", "vh", "B", "rem stands for root em."),
        ],
    },
]


class Command(BaseCommand):
    help = "Seed MCQ skill assessments and questions for StudentApp (safe to re-run)."

    def handle(self, *args, **options):
        for item in ASSESSMENTS_SEED:
            assessment, _ = Assessment.objects.update_or_create(
                slug=item["slug"],
                defaults={
                    "title": item["title"],
                    "description": item["description"],
                    "difficulty": item["difficulty"],
                    "duration_minutes": item["duration_minutes"],
                },
            )
            if assessment.questions.count() == 0:
                for order, q in enumerate(item["questions"], start=1):
                    AssessmentQuestion.objects.create(
                        assessment=assessment,
                        question_text=q[0],
                        option_a=q[1],
                        option_b=q[2],
                        option_c=q[3],
                        option_d=q[4],
                        correct_option=q[5],
                        explanation=q[6],
                        order=order,
                    )
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {Assessment.objects.count()} assessments and {AssessmentQuestion.objects.count()} questions."
            )
        )
