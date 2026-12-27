"""Demonstration catalog data for IntelliCareer (sample listings, not live vacancies)."""

from __future__ import annotations

CATEGORIES = [
    {
        "slug": "software-development",
        "title": "Software Development",
        "description": "Python, Java, React, Django and full-stack engineering roles.",
        "skills": ["Python", "Java", "React", "Django"],
        "icon": "code",
        "count_label": "Demo Roles",
        "accent": "blue",
    },
    {
        "slug": "data-analytics",
        "title": "Data & Analytics",
        "description": "SQL, Excel, Power BI and business intelligence insights.",
        "skills": ["SQL", "Excel", "Power BI"],
        "icon": "chart",
        "count_label": "Demo Roles",
        "accent": "purple",
    },
    {
        "slug": "ui-ux-design",
        "title": "UI/UX Design",
        "description": "Figma, wireframing, user research and interactive design systems.",
        "skills": ["Figma", "UI", "UX"],
        "icon": "palette",
        "count_label": "Demo Roles",
        "accent": "pink",
    },
    {
        "slug": "cyber-security",
        "title": "Cyber Security",
        "description": "Networking, threat detection and application security foundations.",
        "skills": ["Networking", "Security"],
        "icon": "shield",
        "count_label": "Demo Roles",
        "accent": "emerald",
    },
    {
        "slug": "cloud-computing",
        "title": "Cloud Computing",
        "description": "AWS, Azure, DevOps pipelines and scalable cloud infrastructure.",
        "skills": ["AWS", "Azure", "DevOps"],
        "icon": "cloud",
        "count_label": "Demo Roles",
        "accent": "sky",
    },
    {
        "slug": "business-marketing",
        "title": "Business & Marketing",
        "description": "Sales strategy, SEO, content growth and digital marketing.",
        "skills": ["Sales", "Digital Marketing"],
        "icon": "briefcase",
        "count_label": "Demo Roles",
        "accent": "amber",
    },
]

DEMO_JOBS = [
    {
        "slug": "python-developer",
        "title": "Python Developer",
        "company": "NovaTech Systems",
        "company_initials": "NT",
        "logo_bg": "#2563EB",
        "location": "Ahmedabad, Gujarat",
        "salary": "₹4.5 – 7.5 LPA",
        "experience": "0–2 Years",
        "job_type": "Full-Time",
        "work_mode": "Hybrid",
        "category": "software-development",
        "skills": ["Python", "Django", "SQL", "REST API"],
        "featured": True,
        "posted": "Sample Listing",
        "description": (
            "Build clean REST APIs and scalable backend services using Python and Django. "
            "Collaborate with frontend developers and product mentors on real-world web platforms."
        ),
        "responsibilities": [
            "Develop and maintain Django views, serializers, and database models.",
            "Write clean, well-documented, testable Python code.",
            "Optimize SQL queries and integrate third-party services securely.",
        ],
        "requirements": [
            "Strong foundation in Python, OOP, and relational databases.",
            "Familiarity with Django or Flask and Git workflows.",
            "Good problem-solving and communication skills.",
        ],
    },
    {
        "slug": "frontend-developer",
        "title": "Frontend Developer",
        "company": "PixelCraft Labs",
        "company_initials": "PC",
        "logo_bg": "#7C3AED",
        "location": "Bengaluru, Karnataka",
        "salary": "₹5.0 – 8.0 LPA",
        "experience": "Fresher / 1–2 Years",
        "job_type": "Full-Time",
        "work_mode": "Remote",
        "category": "software-development",
        "skills": ["HTML", "CSS", "JavaScript", "React"],
        "featured": True,
        "posted": "Sample Listing",
        "description": (
            "Craft fast, accessible and responsive interfaces for modern SaaS products. "
            "Translate Figma designs into clean, reusable UI components."
        ),
        "responsibilities": [
            "Build responsive web layouts for desktop, tablet, and mobile devices.",
            "Collaborate with UI/UX designers to implement smooth micro-interactions.",
            "Improve frontend performance and cross-browser compatibility.",
        ],
        "requirements": [
            "Solid knowledge of HTML5, CSS3, modern JavaScript, and React.",
            "Eye for spacing, typography, and accessible interface design.",
            "Portfolio or academic projects demonstrating UI development.",
        ],
    },
    {
        "slug": "backend-developer",
        "title": "Backend Developer",
        "company": "CloudGrid Solutions",
        "company_initials": "CG",
        "logo_bg": "#0EA5E9",
        "location": "Pune, Maharashtra",
        "salary": "₹6.0 – 9.5 LPA",
        "experience": "1–3 Years",
        "job_type": "Full-Time",
        "work_mode": "Hybrid",
        "category": "software-development",
        "skills": ["Python", "Node.js", "PostgreSQL", "API Design"],
        "featured": True,
        "posted": "Sample Listing",
        "description": (
            "Design reliable server-side architectures, authentication workflows, and data APIs "
            "supporting high-traffic student and recruiter dashboards."
        ),
        "responsibilities": [
            "Architect RESTful endpoints with secure authentication and validation.",
            "Model efficient database schemas and manage migrations.",
            "Monitor API latency and collaborate on deployment automation.",
        ],
        "requirements": [
            "Experience building backend services with Python/Django or Node.js.",
            "Understanding of SQL databases, caching, and API security.",
            "Comfort with Linux, Git, and debugging production logs.",
        ],
    },
    {
        "slug": "java-developer",
        "title": "Java Developer",
        "company": "FinEdge Digital",
        "company_initials": "FE",
        "logo_bg": "#059669",
        "location": "Surat, Gujarat",
        "salary": "₹4.8 – 8.2 LPA",
        "experience": "0–2 Years",
        "job_type": "Full-Time",
        "work_mode": "On-site",
        "category": "software-development",
        "skills": ["Java", "Spring Boot", "MySQL", "Git"],
        "featured": True,
        "posted": "Sample Listing",
        "description": (
            "Join an agile engineering team building secure enterprise modules in Java and Spring Boot "
            "with structured mentorship for college graduates and freshers."
        ),
        "responsibilities": [
            "Develop backend microservices using Java and Spring Boot.",
            "Write unit tests and participate in peer code reviews.",
            "Integrate relational database queries and reporting exports.",
        ],
        "requirements": [
            "Strong grasp of Core Java, Collections, and OOP principles.",
            "Exposure to Spring Boot, MySQL, and REST APIs.",
            "Analytical mindset and eagerness to learn enterprise patterns.",
        ],
    },
    {
        "slug": "data-analyst-associate",
        "title": "Data Analyst Associate",
        "company": "InsightPulse Analytics",
        "company_initials": "IP",
        "logo_bg": "#D97706",
        "location": "Mumbai, Maharashtra",
        "salary": "₹4.2 – 6.8 LPA",
        "experience": "Fresher / 0–1 Year",
        "job_type": "Full-Time",
        "work_mode": "Hybrid",
        "category": "data-analytics",
        "skills": ["SQL", "Excel", "Power BI", "Python"],
        "featured": False,
        "posted": "Sample Listing",
        "description": (
            "Transform business datasets into clear dashboards and actionable insights using SQL, "
            "Excel, and Power BI for product and growth teams."
        ),
        "responsibilities": [
            "Clean, validate, and query structured data using SQL.",
            "Build interactive Power BI dashboards and weekly KPI reports.",
            "Support teams with trend analysis and data storytelling.",
        ],
        "requirements": [
            "Proficiency in SQL queries, Excel formulas, and data visualization.",
            "Basic familiarity with Power BI or Tableau.",
            "Strong attention to detail and clear presentation skills.",
        ],
    },
    {
        "slug": "cloud-devops-trainee",
        "title": "Cloud & DevOps Trainee",
        "company": "SkyScale Infra",
        "company_initials": "SS",
        "logo_bg": "#4F46E5",
        "location": "Hyderabad, Telangana",
        "salary": "₹5.0 – 7.5 LPA",
        "experience": "0–1 Year",
        "job_type": "Full-Time",
        "work_mode": "Remote",
        "category": "cloud-computing",
        "skills": ["AWS", "Azure", "Docker", "DevOps"],
        "featured": False,
        "posted": "Sample Listing",
        "description": (
            "Learn cloud infrastructure automation, CI/CD workflows, and container orchestration "
            "while supporting real deployment environments."
        ),
        "responsibilities": [
            "Assist with CI/CD pipeline configuration and automated builds.",
            "Monitor cloud services across AWS and Azure sandboxes.",
            "Document deployment checklists and security best practices.",
        ],
        "requirements": [
            "Basic knowledge of Linux, networking, and Git.",
            "Interest in AWS, Azure, Docker, and DevOps practices.",
            "Strong troubleshooting habits and curiosity to learn.",
        ],
    },
]

DEMO_INTERNSHIPS = [
    {
        "slug": "python-developer-intern",
        "title": "Python Developer Intern",
        "company": "CodeSphere Studio",
        "company_initials": "CS",
        "logo_bg": "#2563EB",
        "location": "Ahmedabad, Gujarat",
        "duration": "3 Months",
        "stipend": "₹12,000 / month",
        "work_mode": "Hybrid",
        "category": "software-development",
        "skills": ["Python", "Django", "SQL", "Git"],
        "posted": "Sample Internship",
        "description": (
            "Hands-on internship focused on building Django modules, writing unit tests, "
            "and collaborating on live student-friendly web projects."
        ),
        "responsibilities": [
            "Implement backend features guided by senior Python mentors.",
            "Test API endpoints and fix bugs reported during QA sprints.",
            "Participate in weekly engineering demos and code reviews.",
        ],
        "requirements": [
            "Currently pursuing or recently completed CS/IT or related degree.",
            "Basic Python, HTML, and database fundamentals.",
            "Strong willingness to learn and ship clean code.",
        ],
    },
    {
        "slug": "web-developer-intern",
        "title": "Web Developer Intern",
        "company": "BrightWeb Media",
        "company_initials": "BW",
        "logo_bg": "#7C3AED",
        "location": "Remote",
        "duration": "6 Months",
        "stipend": "₹15,000 / month",
        "work_mode": "Remote",
        "category": "software-development",
        "skills": ["HTML", "CSS", "JavaScript", "React"],
        "posted": "Sample Internship",
        "description": (
            "Contribute to responsive landing pages, interactive dashboards, and accessible "
            "component libraries for growing startup clients."
        ),
        "responsibilities": [
            "Convert UI mockups into responsive web pages.",
            "Maintain reusable CSS and JavaScript modules.",
            "Collaborate with product designers during sprint reviews.",
        ],
        "requirements": [
            "Good command of HTML, CSS, and JavaScript basics.",
            "Familiarity with responsive design and Git.",
            "1–2 personal or college web projects to share.",
        ],
    },
    {
        "slug": "ui-ux-designer-intern",
        "title": "UI/UX Designer Intern",
        "company": "DesignHive Collective",
        "company_initials": "DH",
        "logo_bg": "#EC4899",
        "location": "Bengaluru, Karnataka",
        "duration": "3 Months",
        "stipend": "₹10,000 / month",
        "work_mode": "Remote",
        "category": "ui-ux-design",
        "skills": ["Figma", "UI", "UX", "Prototyping"],
        "posted": "Sample Internship",
        "description": (
            "Work alongside product designers to conduct user research, craft Figma wireframes, "
            "and polish high-fidelity prototypes for web and mobile apps."
        ),
        "responsibilities": [
            "Create low- and high-fidelity wireframes in Figma.",
            "Support usability testing sessions and organize feedback.",
            "Maintain design tokens, icons, and component documentation.",
        ],
        "requirements": [
            "Familiarity with Figma and core UI/UX design principles.",
            "A creative portfolio or classroom design case study.",
            "Openness to constructive feedback and iteration.",
        ],
    },
    {
        "slug": "data-analyst-intern",
        "title": "Data Analyst Intern",
        "company": "MetricWorks India",
        "company_initials": "MW",
        "logo_bg": "#0891B2",
        "location": "Surat, Gujarat",
        "duration": "4 Months",
        "stipend": "₹14,000 / month",
        "work_mode": "On-site",
        "category": "data-analytics",
        "skills": ["SQL", "Excel", "Power BI", "Data Cleaning"],
        "posted": "Sample Internship",
        "description": (
            "Gain practical exposure to real-world analytics workflows including spreadsheet modeling, "
            "SQL reporting, and executive dashboard storytelling."
        ),
        "responsibilities": [
            "Assist analysts in cleaning and summarizing weekly datasets.",
            "Design clean visual charts and KPI scorecards in Power BI.",
            "Present findings clearly to non-technical stakeholders.",
        ],
        "requirements": [
            "Working knowledge of Excel and basic SQL queries.",
            "Strong curiosity about numbers, patterns, and dashboards.",
            "Good communication and documentation skills.",
        ],
    },
]

HOW_IT_WORKS_STEPS = [
    {
        "number": "01",
        "title": "Create Your Account",
        "description": "Register on IntelliCareer in seconds to unlock personalized job and internship tools.",
        "icon": "user-plus",
    },
    {
        "number": "02",
        "title": "Build Your Profile",
        "description": "Add your education, skills, projects and resume to showcase your potential clearly.",
        "icon": "file-text",
    },
    {
        "number": "03",
        "title": "Explore & Apply",
        "description": "Search suitable jobs and internships matching your goals and apply with ease.",
        "icon": "compass",
    },
    {
        "number": "04",
        "title": "Track Your Progress",
        "description": "Track applications, save favorite roles, and prepare confidently for interviews.",
        "icon": "trending-up",
    },
]

WHY_CHOOSE_FEATURES = [
    {
        "title": "Smart Job Matching",
        "description": "Discover roles aligned with your skills, preferred location, and career stage without endless scrolling.",
        "icon": "sparkles",
        "accent": "blue",
    },
    {
        "title": "Student Friendly Platform",
        "description": "Clean workflows crafted specifically for college students, freshers, and early-career job seekers.",
        "icon": "graduation",
        "accent": "purple",
    },
    {
        "title": "Professional Resume Builder",
        "description": "Draft a structured, recruiter-ready resume with real-time preview and instant print-to-PDF support.",
        "icon": "file-check",
        "accent": "indigo",
    },
    {
        "title": "Skill Development",
        "description": "Spot in-demand skills for your target domain and follow structured learning roadmaps step by step.",
        "icon": "layers",
        "accent": "emerald",
    },
    {
        "title": "Job Notifications",
        "description": "Stay updated on new internship tracks, application tips, and career milestones in one hub.",
        "icon": "bell",
        "accent": "amber",
    },
    {
        "title": "Application Tracking",
        "description": "Save interesting openings locally and keep every application organized from start to interview.",
        "icon": "check-circle",
        "accent": "sky",
    },
]

CAREER_GUIDANCE_CARDS = [
    {
        "slug": "career-roadmap",
        "title": "Career Roadmap",
        "description": "Step-by-step paths for Software Dev, Data Analytics, UI/UX, Cyber Security, and Cloud roles.",
        "icon": "map",
        "highlights": [
            "Semester-by-semester learning milestones for students",
            "Portfolio project ideas recruiters actually notice",
            "Transition tips from college labs to production teams",
        ],
    },
    {
        "slug": "skill-development",
        "title": "Skill Development",
        "description": "Build high-demand technical and workplace skills with focused practice plans.",
        "icon": "cpu",
        "highlights": [
            "Core language & framework priorities by job track",
            "Weekly practice checklist for SQL, Git, and APIs",
            "Communication and teamwork habits for freshers",
        ],
    },
    {
        "slug": "interview-preparation",
        "title": "Interview Preparation",
        "description": "Prepare confidently for aptitude tests, technical rounds, and HR conversations.",
        "icon": "mic",
        "highlights": [
            "Structured STAR method templates for HR answers",
            "Common fresher coding and system fundamentals checklist",
            "Smart questions to ask interviewers at the end",
        ],
    },
    {
        "slug": "resume-tips",
        "title": "Resume Tips",
        "description": "Craft clear, ATS-friendly resumes that highlight projects, impact, and measurable results.",
        "icon": "award",
        "highlights": [
            "Action-verb bullet formulas for academic projects",
            "Clean one-page formatting rules for freshers",
            "Common layout mistakes to avoid before applying",
        ],
    },
]
