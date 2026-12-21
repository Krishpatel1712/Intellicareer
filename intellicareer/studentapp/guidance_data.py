"""Structured Career Guidance content for the Student Dashboard."""

ROADMAPS = [
    {
        "slug": "python-developer",
        "title": "Python Developer Roadmap",
        "level": "Beginner → Job Ready",
        "duration": "12 Weeks",
        "accent": "blue",
        "steps": [
            "Core Python syntax, loops, functions, comprehensions, and exception handling",
            "Data structures: lists, tuples, dicts, sets, strings, and time complexity basics",
            "Object-Oriented Programming (classes, inheritance, dataclasses, modules)",
            "Working with files, JSON, REST APIs (requests/httpx), Git & virtual environments",
            "SQL fundamentals + building 2–3 portfolio CLI/automation/API projects",
        ],
    },
    {
        "slug": "django-developer",
        "title": "Django Developer Roadmap",
        "level": "Beginner → Intermediate",
        "duration": "10 Weeks",
        "accent": "emerald",
        "steps": [
            "MTV architecture, URL routing, function & class-based views, template inheritance",
            "Models, relationships (ForeignKey, OneToOne, ManyToMany), migrations & ORM queries",
            "Forms, CSRF protection, authentication, authorization & role-based permissions",
            "Django REST Framework (serializers, viewsets, JWT/session auth, pagination)",
            "Testing, static/media handling, PostgreSQL & deploying cleanly with Gunicorn",
        ],
    },
    {
        "slug": "full-stack-developer",
        "title": "Full Stack Developer Roadmap",
        "level": "Beginner → Job Ready",
        "duration": "16 Weeks",
        "accent": "purple",
        "steps": [
            "Semantic HTML5, modern CSS3 (Flexbox, Grid, responsive breakpoints), accessibility",
            "Modern JavaScript (ES6+, async/await, Fetch API, DOM manipulation)",
            "Frontend framework mastery (React components, state, hooks, routing)",
            "Backend APIs with Python/Django or Node.js + relational database modeling",
            "Git collaboration, CI/CD basics, authentication flows & cloud deployment",
        ],
    },
    {
        "slug": "data-analyst",
        "title": "Data Analyst Roadmap",
        "level": "Beginner → Intermediate",
        "duration": "12 Weeks",
        "accent": "sky",
        "steps": [
            "Spreadsheets (Excel formulas, pivot tables, XLOOKUP, data cleaning)",
            "SQL queries (JOINs, CTEs, window functions, GROUP BY / HAVING)",
            "Python for analysis (Pandas, NumPy, Matplotlib / Plotly visualization)",
            "BI dashboards with Power BI or Tableau (DAX basics & KPI storytelling)",
            "Statistics essentials & 2 end-to-end dashboard case studies on GitHub",
        ],
    },
    {
        "slug": "blockchain-developer",
        "title": "Blockchain Developer Roadmap",
        "level": "Intermediate",
        "duration": "14 Weeks",
        "accent": "amber",
        "steps": [
            "Cryptography fundamentals (hashing, public/private keys, digital signatures)",
            "Distributed ledger concepts, consensus mechanisms & Ethereum architecture",
            "Smart contract development with Solidity, Hardhat/Foundry & unit testing",
            "Web3 integration (ethers.js / web3.py, wallet connection, event listeners)",
            "Smart contract security auditing basics (reentrancy, overflow, access control)",
        ],
    },
]

TECHNICAL_INTERVIEW_QS = [
    ("Python", "What is the difference between a list, tuple, and set in Python?", "Lists are ordered and mutable; tuples are ordered and immutable; sets are unordered collections of unique elements."),
    ("Django", "How does Django prevent CSRF and SQL Injection attacks?", "CSRF tokens validate POST requests via CsrfViewMiddleware; Django's ORM uses parameterized queries by default to prevent SQL injection."),
    ("Databases", "Explain the difference between INNER JOIN and LEFT JOIN.", "INNER JOIN returns only matching rows from both tables; LEFT JOIN returns all rows from the left table plus matches from the right (or NULL)."),
    ("Web / APIs", "What is the difference between GET and POST HTTP methods?", "GET retrieves data via URL parameters and should be idempotent/safe; POST sends data in the request body to create or modify server state."),
    ("Frontend", "What is the CSS Box Model?", "Every element consists of content, padding, border, and margin wrapping outward from the element box."),
]

HR_INTERVIEW_QS = [
    ("Tell me about yourself.", "Use Present → Past → Future: your current degree/skills, 1–2 relevant projects or internships, and why this role excites you."),
    ("What is your biggest strength and weakness?", "Pick a role-relevant strength backed by a project example, and a real growth area you are actively improving."),
    ("Describe a challenging project you worked on.", "Follow STAR (Situation, Task, Action, Result): focus clearly on your specific technical contribution and measurable outcome."),
    ("Why should we hire you as a fresher?", "Highlight fast learning habits, hands-on project proof, strong fundamentals, and genuine curiosity about the team's product."),
]

CAREER_TIPS = [
    "Keep your resume to one clean page and lead project bullets with action verbs and measurable results.",
    "Maintain 2–3 well-documented GitHub projects with clear READMEs, screenshots, and setup instructions.",
    "Practice explaining your project architecture and trade-offs out loud before technical interviews.",
    "Apply thoughtfully to roles matching 60%+ of listed skills—nobody checks every single box on day one.",
]

LEARNING_RESOURCES = [
    {"title": "Official Python Documentation & Tutorial", "category": "Python", "url": "https://docs.python.org/3/tutorial/"},
    {"title": "Official Django Getting Started Guide", "category": "Django", "url": "https://docs.djangoproject.com/en/5.2/intro/"},
    {"title": "MDN Web Docs — HTML, CSS & JavaScript", "category": "Web Dev", "url": "https://developer.mozilla.org/en-US/learn"},
    {"title": "SQLBolt — Interactive SQL Lessons", "category": "Data / SQL", "url": "https://sqlbolt.com/"},
    {"title": "Ethereum Developer Documentation", "category": "Blockchain", "url": "https://ethereum.org/en/developers/docs/"},
]
