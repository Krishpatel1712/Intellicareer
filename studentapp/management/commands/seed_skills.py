"""Seed all 11 dedicated Skill Learning Pages with verified videos, rich PDF notes, links, and quizzes.

Usage:
    python manage.py seed_skills

Idempotent: safe to run repeatedly without creating duplicates.
"""

from __future__ import annotations

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction

from studentapp.models import (
    Course,
    CourseNote,
    CourseQuiz,
    CourseQuizQuestion,
    CourseVideo,
    LearningResource,
    LearningSkill,
    Lesson,
)
from studentapp.pdf_utils import build_resume_pdf_bytes

SKILLS_DATA = [
    {
        "slug": "python",
        "name": "Python",
        "icon_label": "Py",
        "accent_color": "#2563EB",
        "course_slug": "python-programming",
        "level": "Beginner",
        "duration": "6 Weeks",
        "prerequisites": "No prior programming experience required; basic computer literacy.",
        "description": "Learn Python from scratch — variables, control flow, functions, data structures, OOP, file handling, exceptions, and real mini projects.",
        "what_you_learn": "Write clean Python syntax and use core data types\nControl program flow with conditions, loops, and functions\nWork with lists, tuples, sets, and dictionaries\nApply Object-Oriented Programming (OOP) principles\nRead/write files safely and handle runtime exceptions",
        "career_opportunities": "Backend Web Development with Django/Flask\nData Analytics and Automation Engineering\nSoftware QA & Scripting Roles\nEntry-level AI / Machine Learning Engineering",
        "related_roles": "Python Developer, Junior Backend Developer, Automation Engineer, Data Analyst",
        "coding_questions": "Write a function to check whether a string is a palindrome.\nCount word frequencies in a sentence using a Python dictionary.\nFind the second largest unique number in a list without sorting.\nReverse a list using a loop instead of slicing.",
        "practical_assignments": "Build a CLI To-Do List Manager storing tasks in a JSON/text file.\nCreate a Student Grade Calculator with exception handling for invalid marks.\nDesign a BankAccount class supporting deposit, withdraw, and transaction history.",
        "mini_projects": "Expense Tracker CLI App\nQuiz Game Using Dictionaries & File I/O\nContact Book with Search & Update Features",
        "resources": [
            ("Python Official Documentation", "https://docs.python.org/3/", "Authoritative Python 3 language reference and standard library docs.", "Official Documentation"),
            ("W3Schools Python Tutorial", "https://www.w3schools.com/python/", "Beginner-friendly interactive examples covering core Python topics.", "Interactive Tutorial"),
            ("Programiz Python Programming", "https://www.programiz.com/python-programming", "Clear step-by-step Python guides with code examples.", "Guide"),
            ("GeeksforGeeks Python", "https://www.geeksforgeeks.org/python/python-programming-language-tutorial/", "In-depth articles, practice problems, and interview questions.", "Practice & Reference"),
        ],
        "extra_videos": [
            ("Python Basics & Variables", "Python Full Course for Beginners", "Programming with Mosh", "https://www.youtube.com/watch?v=_uQrJ0TkZlc", "Beginner", 60),
            ("Control Flow & Functions", "Python for Beginners — Learn Python in 1 Hour", "Programming with Mosh", "https://www.youtube.com/watch?v=kqtD5dpn9C8", "Beginner", 60),
            ("Object-Oriented Python", "Python OOP Tutorial — Classes and Instances", "Corey Schafer", "https://www.youtube.com/watch?v=ZDa-Z5JzLYM", "Intermediate", 16),
        ],
        "note_syntax": "def greet(name: str) -> str:\n    return f'Hello, {name}!'\n\nnums = [1, 2, 3]\nsquares = [n * n for n in nums]\nprint(greet('Learner'), squares)",
        "note_interview_qs": "1. What is the difference between a list and a tuple?\n2. Explain Python decorators and generators.\n3. What is the difference between == and is?\n4. How does Python handle exceptions with try/except/finally?",
    },
    {
        "slug": "django",
        "name": "Django",
        "icon_label": "Dj",
        "accent_color": "#059669",
        "course_slug": "python-django",
        "level": "Intermediate",
        "duration": "6 Weeks",
        "prerequisites": "Solid Python basics (functions, OOP, dictionaries) and basic HTML.",
        "description": "Build secure, database-driven web applications using Django's MVT architecture, ORM, templates, authentication, CSRF protection, and deployment.",
        "what_you_learn": "Structure scalable Django projects and apps using MVT\nModel relational databases with ORM, ForeignKey, and migrations\nHandle forms, file uploads, and Django messages safely\nImplement role-based authentication and CSRF security\nDeploy production Django apps with WhiteNoise and MySQL",
        "career_opportunities": "Full-Stack Python / Django Web Development\nSaaS Backend Engineering\nREST API Development with DRF\nEnterprise Portal Development",
        "related_roles": "Django Developer, Python Web Developer, Full-Stack Developer, Backend Engineer",
        "coding_questions": "Create a Django model for Book with ForeignKey to Author.\nWrite a QuerySet to filter active records ordered by newest first.\nProtect a dashboard view so only authenticated users can access it.\nExplain the request-response lifecycle in Django.",
        "practical_assignments": "Build a Notes CRUD app with login_required and CSRF-protected forms.\nAdd search and pagination to a list view using Django Paginator.\nCreate a custom management command to seed initial categories.",
        "mini_projects": "Job & Internship Portal Module\nPersonal Blog with Categories & Comments\nStudent Attendance Tracker",
        "resources": [
            ("Django Official Documentation", "https://docs.djangoproject.com/en/5.2/", "Complete official guides, tutorials, and API reference for Django 5.2.", "Official Documentation"),
            ("MDN Django Web Framework", "https://developer.mozilla.org/en-US/docs/Learn_web_development/Extensions/Server-side/Django", "Structured beginner-to-intermediate Django learning path.", "Tutorial Series"),
            ("W3Schools Django Tutorial", "https://www.w3schools.com/django/", "Quick hands-on examples for views, templates, and models.", "Interactive Tutorial"),
        ],
        "extra_videos": [
            ("Django Project & MVT Architecture", "Python Django Web Framework — Full Course", "freeCodeCamp.org", "https://www.youtube.com/watch?v=F5mRW0jo-U4", "Beginner", 230),
            ("Models, Migrations & ORM", "Python Django Tutorial for Beginners", "Programming with Mosh", "https://www.youtube.com/watch?v=rHux0gMZ3Eg", "Beginner", 62),
            ("Forms, Auth & Deployment", "Django Tutorials — User Auth & Templates", "Corey Schafer", "https://www.youtube.com/watch?v=UmljXZIypDc", "Intermediate", 18),
        ],
        "note_syntax": "from django.shortcuts import render\nfrom .models import Course\n\ndef course_list(request):\n    courses = Course.objects.filter(is_published=True)\n    return render(request, 'courses.html', {'courses': courses})",
        "note_interview_qs": "1. Explain Django's MVT architecture vs MVC.\n2. What is the difference between makemigrations and migrate?\n3. What does select_related() optimize?\n4. How does Django prevent CSRF and SQL Injection attacks?",
    },
    {
        "slug": "html",
        "name": "HTML",
        "icon_label": "H5",
        "accent_color": "#EA580C",
        "course_slug": "html-fundamentals",
        "level": "Beginner",
        "duration": "2 Weeks",
        "prerequisites": "None — ideal first web development skill.",
        "description": "Structure modern, accessible, SEO-friendly web pages using semantic HTML5 elements, forms, tables, media tags, and best practices.",
        "what_you_learn": "Build valid HTML5 document structures\nUse semantic tags (header, nav, main, section, article, footer)\nCreate accessible forms with proper input types and labels\nEmbed images, audio, video, links, and structured tables",
        "career_opportunities": "Frontend Web Development\nEmail Template Development\nUI Engineering & Accessibility",
        "related_roles": "Frontend Developer, Web Designer, Junior Web Developer",
        "coding_questions": "Create a semantic blog article layout using HTML5 elements.\nBuild a registration form with required email, password, and phone fields.\nAdd proper alt attributes and accessible label-for pairings.",
        "practical_assignments": "Build a personal resume web page using only semantic HTML5.\nDesign a multi-section course landing page with a table of topics.",
        "mini_projects": "Portfolio Skeleton Page\nRestaurant Menu & Booking Form",
        "resources": [
            ("MDN HTML Guide", "https://developer.mozilla.org/en-US/docs/Web/HTML", "The definitive web standards reference for HTML elements and attributes.", "Official Reference"),
            ("W3Schools HTML Tutorial", "https://www.w3schools.com/html/", "Hands-on HTML5 examples with Try-It editor.", "Interactive Tutorial"),
        ],
        "extra_videos": [
            ("Semantic HTML5 Fundamentals", "HTML Full Course — Build a Website Tutorial", "freeCodeCamp.org", "https://www.youtube.com/watch?v=pQN-pnXPaVg", "Beginner", 120),
        ],
        "note_syntax": "<main>\n  <article>\n    <h1>Welcome to IntelliCareer</h1>\n    <p>Learn semantic HTML5 cleanly.</p>\n  </article>\n</main>",
        "note_interview_qs": "1. What are semantic HTML tags and why do they matter?\n2. Difference between <div> and <section>?\n3. What is the purpose of the alt attribute on <img>?",
    },
    {
        "slug": "css",
        "name": "CSS",
        "icon_label": "C3",
        "accent_color": "#0284C7",
        "course_slug": "css-fundamentals",
        "level": "Beginner",
        "duration": "3 Weeks",
        "prerequisites": "Basic HTML5 knowledge.",
        "description": "Style responsive, polished web interfaces using CSS3 selectors, box model, Flexbox, CSS Grid, variables, transitions, and media queries.",
        "what_you_learn": "Master the CSS Box Model, specificity, and cascade\nBuild flexible layouts using Flexbox and CSS Grid\nCreate mobile-first responsive designs with media queries\nUse CSS custom properties (variables) for consistent themes",
        "career_opportunities": "Frontend Development\nUI Design Implementation\nDesign System Engineering",
        "related_roles": "Frontend Developer, UI Developer, Web Designer",
        "coding_questions": "Center a card horizontally and vertically using Flexbox.\nCreate a 3-column grid that collapses to 1 column on mobile.\nExplain margin vs padding vs border in the box model.",
        "practical_assignments": "Style a responsive pricing card section with hover transitions.\nBuild a sticky navigation bar with CSS variables.",
        "mini_projects": "Responsive Dashboard Layout\nDark/Light Theme Toggle Card Page",
        "resources": [
            ("MDN CSS Documentation", "https://developer.mozilla.org/en-US/docs/Web/CSS", "Complete CSS3 guide, layout cookbooks, and property reference.", "Official Reference"),
            ("W3Schools CSS Tutorial", "https://www.w3schools.com/css/", "Clear interactive lessons on Flexbox, Grid, and responsive CSS.", "Interactive Tutorial"),
            ("CSS-Tricks Flexbox Guide", "https://css-tricks.com/snippets/css/a-guide-to-flexbox/", "Visual quick-reference for every Flexbox property.", "Visual Guide"),
        ],
        "extra_videos": [
            ("CSS3 Flexbox, Grid & Responsive Design", "CSS Tutorial — Zero to Hero", "freeCodeCamp.org", "https://www.youtube.com/watch?v=1Rs2ND1ryYc", "Beginner", 180),
        ],
        "note_syntax": ".card-grid {\n  display: grid;\n  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));\n  gap: 1.25rem;\n}",
        "note_interview_qs": "1. Explain the difference between Flexbox and CSS Grid.\n2. How is CSS selector specificity calculated?\n3. What does box-sizing: border-box do?",
    },
    {
        "slug": "javascript",
        "name": "JavaScript",
        "icon_label": "JS",
        "accent_color": "#D97706",
        "course_slug": "javascript-essentials",
        "level": "Beginner",
        "duration": "5 Weeks",
        "prerequisites": "Basic HTML and CSS.",
        "description": "Add real interactivity to web apps with ES6+ JavaScript — variables, functions, arrays, DOM manipulation, events, promises, and Fetch API.",
        "what_you_learn": "Use let/const, arrow functions, destructuring, and array methods\nManipulate DOM elements and handle user events cleanly\nFetch live JSON data with async/await and Fetch API\nValidate forms dynamically on the client side",
        "career_opportunities": "Frontend & Full-Stack Development\nReact / Node.js Engineering\nInteractive Web UI Engineering",
        "related_roles": "JavaScript Developer, Frontend Developer, Full-Stack Developer",
        "coding_questions": "Filter an array of objects to keep only active items.\nUse async/await to fetch JSON from an API with error handling.\nExplain the difference between var, let, and const.",
        "practical_assignments": "Build a live search filter for a list of job cards.\nCreate a Pomodoro timer using setInterval and DOM updates.",
        "mini_projects": "Interactive Quiz App\nWeather Dashboard using Fetch API",
        "resources": [
            ("MDN JavaScript Guide", "https://developer.mozilla.org/en-US/docs/Web/JavaScript", "Authoritative guide to modern ES6+ JavaScript.", "Official Reference"),
            ("JavaScript.info", "https://javascript.info/", "Structured modern JavaScript tutorial from basics to async.", "Tutorial Series"),
            ("W3Schools JavaScript", "https://www.w3schools.com/js/", "Interactive beginner examples and references.", "Interactive Tutorial"),
        ],
        "extra_videos": [
            ("JavaScript DOM & Events", "JavaScript Tutorial for Beginners", "Programming with Mosh", "https://www.youtube.com/watch?v=W6NZfCO5SIk", "Beginner", 48),
        ],
        "note_syntax": "async function loadJobs(url) {\n  const res = await fetch(url);\n  if (!res.ok) throw new Error('Request failed');\n  return await res.json();\n}",
        "note_interview_qs": "1. What is a closure in JavaScript?\n2. Difference between == and ===?\n3. Explain event bubbling and preventDefault().",
    },
    {
        "slug": "react",
        "name": "React.js",
        "icon_label": "Re",
        "accent_color": "#0EA5E9",
        "course_slug": "react-js-essentials",
        "level": "Intermediate",
        "duration": "5 Weeks",
        "prerequisites": "Solid HTML, CSS, and ES6+ JavaScript fundamentals.",
        "description": "Build fast, component-based user interfaces using React.js, JSX, props, state, hooks (useState, useEffect), routing, and REST API integration.",
        "what_you_learn": "Think in reusable React components and JSX\nManage local state with useState and side effects with useEffect\nHandle controlled forms, lists, keys, and conditional rendering\nConnect React frontends to Django REST Framework APIs",
        "career_opportunities": "React Frontend Engineering\nFull-Stack Django + React Apps\nSingle-Page Application (SPA) Development",
        "related_roles": "React Developer, Frontend Engineer, Full-Stack Developer",
        "coding_questions": "Build a Counter component using useState.\nFetch and display a list of jobs inside useEffect.\nExplain why React list items require a unique key prop.",
        "practical_assignments": "Create a searchable Job Board UI consuming JSON data.\nBuild a multi-step registration form with validation.",
        "mini_projects": "Expense Dashboard SPA\nMovie / Course Search App",
        "resources": [
            ("React Official Documentation", "https://react.dev/learn", "Modern official React documentation with interactive sandboxes.", "Official Documentation"),
            ("MDN React Tutorial", "https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/Frameworks_libraries/React_getting_started", "Hands-on getting started guide to React components and state.", "Tutorial Series"),
        ],
        "extra_videos": [
            ("React Components & Hooks", "React JS Full Course for Beginners", "Dave Gray", "https://www.youtube.com/watch?v=RVFAyFWO4go", "Beginner", 90),
        ],
        "note_syntax": "import { useState } from 'react';\nexport default function Counter() {\n  const [count, setCount] = useState(0);\n  return <button onClick={() => setCount(c => c + 1)}>Count: {count}</button>;\n}",
        "note_interview_qs": "1. Difference between props and state?\n2. What does the useEffect dependency array control?\n3. What is the Virtual DOM?",
    },
    {
        "slug": "mysql",
        "name": "MySQL",
        "icon_label": "SQL",
        "accent_color": "#0369A1",
        "course_slug": "mysql-database-management",
        "level": "Intermediate",
        "duration": "5 Weeks",
        "prerequisites": "Basic spreadsheet or logical table thinking.",
        "description": "Design normalized relational databases, write complex SQL JOINs & aggregations, add indexes, enforce constraints, and manage backups in phpMyAdmin.",
        "what_you_learn": "Design normalized 1NF–3NF database schemas\nWrite SELECT, INSERT, UPDATE, DELETE, JOIN, and GROUP BY queries\nApply Primary Keys, Foreign Keys, UNIQUE constraints, and indexes\nBackup and restore databases safely via mysqldump and phpMyAdmin",
        "career_opportunities": "Database Engineering & Administration\nBackend Development (Django/Java/Node)\nData Analytics & Business Intelligence",
        "related_roles": "SQL Developer, Database Administrator, Backend Developer, Data Analyst",
        "coding_questions": "Write a query finding the top 5 companies with the most applications.\nExplain INNER JOIN vs LEFT JOIN with examples.\nWrite a CREATE TABLE statement with a ForeignKey constraint.",
        "practical_assignments": "Normalize a flat student-course-grade sheet into 3 related tables.\nExport and verify a backup dump using mysqldump.",
        "mini_projects": "Library Management SQL Schema\nJob Portal Analytics Queries Pack",
        "resources": [
            ("MySQL Official Documentation", "https://dev.mysql.com/doc/", "Official MySQL Reference Manual covering SQL syntax and administration.", "Official Documentation"),
            ("W3Schools SQL Tutorial", "https://www.w3schools.com/sql/", "Interactive SQL queries covering JOINs, GROUP BY, and constraints.", "Interactive Tutorial"),
            ("phpMyAdmin Documentation", "https://docs.phpmyadmin.net/", "Guide to managing MySQL/MariaDB databases visually in phpMyAdmin.", "Official Tool Guide"),
        ],
        "extra_videos": [
            ("Relational Modeling & Keys", "MySQL Tutorial for Beginners", "Programming with Mosh", "https://www.youtube.com/watch?v=7S_tz1z_5bA", "Beginner", 180),
            ("SQL Queries, Joins & Aggregations", "SQL Tutorial — Full Database Course", "freeCodeCamp.org", "https://www.youtube.com/watch?v=HXV3zeQKqGY", "Beginner", 240),
        ],
        "note_syntax": "SELECT c.company_name, COUNT(a.id) AS total_apps\nFROM companyapp_companyprofile c\nLEFT JOIN accountapp_opportunity o ON o.company_profile_id = c.id\nLEFT JOIN accountapp_application a ON a.opportunity_id = o.id\nGROUP BY c.id;",
        "note_interview_qs": "1. Difference between WHERE and HAVING?\n2. What is ACID in database transactions?\n3. What is the purpose of database indexing?",
    },
    {
        "slug": "bootstrap",
        "name": "Bootstrap",
        "icon_label": "B5",
        "accent_color": "#7C3AED",
        "course_slug": "bootstrap",
        "level": "Beginner",
        "duration": "3 Weeks",
        "prerequisites": "Basic HTML and CSS.",
        "description": "Build responsive, mobile-first dashboards, forms, navbars, modals, tables, and card layouts rapidly with Bootstrap 5 utilities and components.",
        "what_you_learn": "Use the 12-column responsive Bootstrap 5 grid system\nCompose clean forms, navbars, dropdowns, alerts, and modals\nApply spacing, flex, shadow, and typography utility classes",
        "career_opportunities": "Rapid Admin & Dashboard UI Development\nFull-Stack Django Template Engineering\nFrontend Prototyping",
        "related_roles": "Frontend Developer, UI Developer, Full-Stack Developer",
        "coding_questions": "Build a 4-card KPI row that shows 2 cards on tablet and 1 on mobile.\nAdd a dismissible Bootstrap alert component.\nCreate a responsive table using table-responsive.",
        "practical_assignments": "Recreate a dashboard header with dropdown notifications.\nBuild a responsive modal confirmation dialog.",
        "mini_projects": "Admin Console UI Kit\nResponsive Startup Landing Page",
        "resources": [
            ("Bootstrap 5 Official Docs", "https://getbootstrap.com/docs/5.3/getting-started/introduction/", "Official component, layout, and utility documentation for Bootstrap 5.", "Official Documentation"),
            ("W3Schools Bootstrap 5", "https://www.w3schools.com/bootstrap5/", "Quick interactive Bootstrap 5 examples.", "Interactive Tutorial"),
        ],
        "extra_videos": [
            ("Bootstrap 5 Grid System", "Bootstrap CSS Framework — Full Course", "freeCodeCamp.org", "https://www.youtube.com/watch?v=-qfEOE4vtxE", "Beginner", 160),
        ],
        "note_syntax": "<div class=\"row g-3\">\n  <div class=\"col-12 col-md-6 col-xl-3\"><div class=\"card p-3\">KPI 1</div></div>\n</div>",
        "note_interview_qs": "1. How does Bootstrap's 12-column grid work?\n2. Difference between .container and .container-fluid?\n3. What changed in Bootstrap 5 (removed jQuery)?",
    },
    {
        "slug": "rest-api",
        "name": "REST API",
        "icon_label": "API",
        "accent_color": "#4F46E5",
        "course_slug": "rest-api-development",
        "level": "Intermediate",
        "duration": "4 Weeks",
        "prerequisites": "Python and basic Django knowledge.",
        "description": "Design and build secure, paginated RESTful APIs using Django REST Framework, serializers, status codes, JWT auth, and API testing.",
        "what_you_learn": "Design clean REST endpoints and HTTP status codes\nBuild validated DRF ModelSerializers and APIViews/ViewSets\nSecure endpoints with JWT/Session authentication & permissions\nAdd pagination, filtering, and automated API tests",
        "career_opportunities": "Backend API Engineering\nMobile App Backend Services\nMicroservices Integration",
        "related_roles": "API Developer, Backend Engineer, Python DRF Developer",
        "coding_questions": "Difference between PUT and PATCH HTTP methods?\nReturn 201 Created vs 400 Bad Request in DRF.\nWrite a ModelSerializer excluding sensitive fields like password.",
        "practical_assignments": "Build CRUD REST endpoints for a Jobs model with search.\nProtect write endpoints with IsAuthenticated.",
        "mini_projects": "Jobs & Applications REST API\nNotes Sync API with JWT Auth",
        "resources": [
            ("Django REST Framework Docs", "https://www.django-rest-framework.org/", "Official DRF tutorials, serializers, auth, and viewsets reference.", "Official Documentation"),
            ("MDN HTTP Overview", "https://developer.mozilla.org/en-US/docs/Web/HTTP", "Complete guide to HTTP methods, headers, cookies, and status codes.", "Official Reference"),
        ],
        "extra_videos": [
            ("HTTP Methods, Status Codes & JSON", "RESTful APIs in 100 Seconds & Full Guide", "Fireship", "https://www.youtube.com/watch?v=-MTSQjw5DrM", "Beginner", 12),
        ],
        "note_syntax": "from rest_framework import serializers\nclass JobSerializer(serializers.ModelSerializer):\n    class Meta:\n        model = Opportunity\n        fields = ['id', 'title', 'company', 'location', 'salary']",
        "note_interview_qs": "1. What makes an API RESTful?\n2. Difference between 401 Unauthorized and 403 Forbidden?\n3. What is JWT authentication?",
    },
    {
        "slug": "git-github",
        "name": "Git & GitHub",
        "icon_label": "Git",
        "accent_color": "#0F172A",
        "course_slug": "git-and-github",
        "level": "Beginner",
        "duration": "2 Weeks",
        "prerequisites": "Basic command line familiarity.",
        "description": "Track code history cleanly, collaborate with branches and pull requests, resolve merge conflicts, and protect secrets using .gitignore.",
        "what_you_learn": "Use git init, status, add, commit, diff, and log\nWork safely with feature branches and pull requests\nResolve merge conflicts and configure .gitignore properly",
        "career_opportunities": "Essential skill for every Software, Web, Data, and DevOps role",
        "related_roles": "Software Engineer, Web Developer, DevOps Trainee",
        "coding_questions": "Undo the last staged file without deleting local edits.\nResolve a conflict after git pull.\nExplain why .env must always be in .gitignore.",
        "practical_assignments": "Create a GitHub repo, push a Django starter project, and add a clean README.\nCreate a branch, open a PR, and merge it.",
        "mini_projects": "Team Portfolio Git Workflow\nOpen-Source Contribution Simulation",
        "resources": [
            ("Git Official Documentation", "https://git-scm.com/doc", "Free Pro Git book and complete command reference.", "Official Documentation"),
            ("GitHub Docs", "https://docs.github.com/en", "Guides to repositories, pull requests, actions, and security.", "Official Documentation"),
        ],
        "extra_videos": [
            ("Git Essentials & Workflow", "Git and GitHub for Beginners — Crash Course", "freeCodeCamp.org", "https://www.youtube.com/watch?v=RGOj5yH7evk", "Beginner", 68),
        ],
        "note_syntax": "git status\ngit add .\ngit commit -m \"Add feature module\"\ngit push origin main",
        "note_interview_qs": "1. Difference between git fetch and git pull?\n2. What is a merge conflict?\n3. Why should secrets never be committed to Git?",
    },
    {
        "slug": "web-development",
        "name": "Web Development",
        "icon_label": "Web",
        "accent_color": "#DB2777",
        "course_slug": "web-development-projects",
        "level": "Intermediate",
        "duration": "8 Weeks",
        "prerequisites": "Basic HTML, CSS, JavaScript, and Python familiarity.",
        "description": "Combine frontend (HTML, CSS, Bootstrap, JS/React) and backend (Python, Django, MySQL, REST API) skills to build and deploy complete web products.",
        "what_you_learn": "Plan ER diagrams, URLs, templates, and responsive user flows\nConnect frontends to Django + MySQL backends securely\nTest critical auth, search, and upload workflows\nDeploy production apps with DEBUG=False, env vars, and WhiteNoise",
        "career_opportunities": "Full-Stack Web Development\nProduct Engineering\nFreelance Web Solutions",
        "related_roles": "Full-Stack Developer, Web Developer, Software Engineer",
        "coding_questions": "Trace what happens from typing a URL in the browser to seeing HTML.\nExplain how CSRF, sessions, and HTTPS work together.\nDesign a scalable pagination + search pattern for a directory.",
        "practical_assignments": "Connect a responsive frontend form to a Django view persisting rows in MySQL.\nWrite automated Django TestCase checks for auth and CRUD.",
        "mini_projects": "IntelliCareer Job Portal Clone\nE-Learning Platform Capstone",
        "resources": [
            ("MDN Learn Web Development", "https://developer.mozilla.org/en-US/docs/Learn_web_development", "Comprehensive frontend + backend curriculum by Mozilla.", "Official Curriculum"),
            ("W3Schools Web Building", "https://www.w3schools.com/whatis/", "Overview roadmap of modern full-stack web technologies.", "Roadmap Guide"),
        ],
        "extra_videos": [
            ("Full-Stack Web Development", "Web Development Course — HTML, CSS, JS, Backend", "freeCodeCamp.org", "https://www.youtube.com/watch?v=PkZNo7MFNFg", "Beginner", 200),
        ],
        "note_syntax": "Browser -> HTTPS -> Gunicorn -> Django URLs -> View -> ORM (MySQL) -> Template -> Response",
        "note_interview_qs": "1. Explain frontend vs backend vs database layers.\n2. Why use environment variables in production?\n3. What is responsive design?",
    },
]


def _build_rich_note_text(skill_name: str, lesson_title: str, topics: str, syntax: str, exercise: str, interview_qs: str) -> str:
    return (
        f"{skill_name} — {lesson_title}\n"
        f"{'=' * 56}\n\n"
        f"1. OVERVIEW & SIMPLE EXPLANATION\n"
        f"This study guide walks you through {lesson_title} for {skill_name}. "
        f"Focus on understanding each concept practically by typing every example yourself.\n\n"
        f"2. KEY TOPICS & DEFINITIONS\n"
        f"{topics}\n\n"
        f"3. SYNTAX & CODE EXAMPLE\n"
        f"{syntax}\n\n"
        f"4. PRACTICAL EXERCISE\n"
        f"{exercise}\n\n"
        f"5. INTERVIEW QUESTIONS TO PRACTICE\n"
        f"{interview_qs}\n"
    )


class Command(BaseCommand):
    help = "Seed all 11 dedicated Skill Learning Pages with verified videos, rich PDF notes, external links, and quizzes."

    @transaction.atomic
    def handle(self, *args, **options):
        created_skills = 0
        updated_notes = 0
        created_resources = 0

        for idx, data in enumerate(SKILLS_DATA, start=1):
            skill, s_created = LearningSkill.objects.update_or_create(
                slug=data["slug"],
                defaults={
                    "name": data["name"],
                    "short_label": data["name"],
                    "icon_label": data["icon_label"],
                    "accent_color": data["accent_color"],
                    "description": data["description"],
                    "what_you_learn": data["what_you_learn"],
                    "level": data["level"],
                    "duration": data["duration"],
                    "prerequisites": data["prerequisites"],
                    "career_opportunities": data["career_opportunities"],
                    "related_roles": data["related_roles"],
                    "coding_questions": data["coding_questions"],
                    "practical_assignments": data["practical_assignments"],
                    "mini_projects": data["mini_projects"],
                    "is_published": True,
                    "display_order": idx,
                },
            )
            if s_created:
                created_skills += 1

            # Ensure a matching Course exists and link it to this LearningSkill
            course = Course.objects.filter(slug=data["course_slug"]).first()
            if not course:
                course = Course.objects.create(
                    slug=data["course_slug"],
                    skill=skill,
                    title=f"{data['name']} Course",
                    description=data["description"],
                    accent_color=data["accent_color"],
                    instructor="IntelliCareer Faculty",
                    level=data["level"],
                    duration=data["duration"],
                    is_published=True,
                    display_order=Course.objects.count() + 1,
                )
            elif course.skill_id != skill.id:
                course.skill = skill
                course.save(update_fields=["skill", "updated_at"])

            # Ensure at least 1 structured Lesson + Video + rich PDF Note + Quiz exist
            if course.lessons.count() == 0:
                for order_i, (lt, vt, ch, yt, lv, mins) in enumerate(data["extra_videos"], start=1):
                    lesson, _ = Lesson.objects.update_or_create(
                        course=course,
                        title=lt,
                        defaults={
                            "description": f"Guided {data['name']} lesson on {lt}.",
                            "topics": ", ".join(data["learn_points"] if "learn_points" in data else data["what_you_learn"].splitlines()[:3]),
                            "practice_exercise": data["practical_assignments"].splitlines()[0] if data["practical_assignments"] else "",
                            "order": order_i,
                            "duration_minutes": mins,
                        },
                    )
                    CourseVideo.objects.update_or_create(
                        course=course,
                        lesson=lesson,
                        title=vt,
                        defaults={
                            "description": f"Verified lecture for {data['name']}: {vt}.",
                            "youtube_url": yt,
                            "channel_name": ch,
                            "level": lv,
                            "embed_allowed": True,
                            "order": 1,
                            "duration_minutes": mins,
                        },
                    )
            else:
                # Enrich existing video metadata with verified channel names & levels
                for lt, vt, ch, yt, lv, mins in data["extra_videos"]:
                    CourseVideo.objects.filter(course=course, youtube_url=yt).update(
                        channel_name=ch, level=lv, embed_allowed=True
                    )

            # Enrich every CourseNote in this course with rich readable_content + real PDF bytes
            for l_idx, lesson in enumerate(course.lessons.order_by("order", "id"), start=1):
                rich_text = _build_rich_note_text(
                    data["name"],
                    lesson.title,
                    lesson.topics or data["what_you_learn"],
                    data["note_syntax"],
                    lesson.practice_exercise or data["practical_assignments"],
                    data["note_interview_qs"],
                )
                note, n_created = CourseNote.objects.get_or_create(
                    course=course,
                    lesson=lesson,
                    title=f"{lesson.title} — Study Notes (PDF)",
                    defaults={
                        "description": f"Readable study guide & PDF notes covering {lesson.title}.",
                        "readable_content": rich_text,
                        "order": 1,
                    },
                )
                if n_created or not note.readable_content:
                    note.readable_content = rich_text
                    pdf_bytes = build_resume_pdf_bytes(
                        {
                            "full_name": f"{data['name']} Study Notes",
                            "headline": lesson.title,
                            "contact_info": "IntelliCareer Skill-Based Learning Hub",
                            "summary": f"Simple Explanation:\n{lesson.description or data['description']}",
                            "skills": f"Key Topics:\n{lesson.topics or data['what_you_learn']}\n\nSyntax & Example:\n{data['note_syntax']}",
                            "experience": f"Practice Exercise:\n{lesson.practice_exercise or data['practical_assignments']}",
                            "education": f"Interview Questions:\n{data['note_interview_qs']}",
                            "projects": "",
                            "certifications": "",
                            "achievements": "",
                        }
                    )
                    note.pdf_file.save(f"{skill.slug}-lesson-{l_idx}.pdf", ContentFile(pdf_bytes), save=True)
                    updated_notes += 1

            # Ensure at least 1 quiz exists for this skill's course
            if not course.quizzes.exists():
                quiz = CourseQuiz.objects.create(
                    course=course,
                    title=f"{data['name']} — Skill Assessment Quiz",
                    description=f"Check your {data['name']} fundamentals.",
                    passing_percentage=60,
                )
                CourseQuizQuestion.objects.create(
                    quiz=quiz,
                    question_text=f"What is the primary purpose of {data['name']}?",
                    option_a=data["what_you_learn"].splitlines()[0][:120],
                    option_b="Managing hardware BIOS settings",
                    option_c="Replacing network routers",
                    option_d="None of the above",
                    correct_option="A",
                    explanation=f"{data['name']} focuses on: {data['what_you_learn'].splitlines()[0]}",
                    order=1,
                )

            # Seed verified external learning resources
            for r_order, (r_title, r_url, r_desc, r_type) in enumerate(data["resources"], start=1):
                _, r_created = LearningResource.objects.update_or_create(
                    skill=skill,
                    url=r_url,
                    defaults={
                        "title": r_title,
                        "description": r_desc,
                        "resource_type": r_type,
                        "order": r_order,
                    },
                )
                if r_created:
                    created_resources += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Skills seeded: {created_skills} new skills (total {LearningSkill.objects.count()}), "
                f"{updated_notes} rich PDF notes generated, {created_resources} verified external links added."
            )
        )
