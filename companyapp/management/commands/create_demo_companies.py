"""Create the 10 demo Company accounts (5 Job Companies + 5 Internship Companies).

Usage:
    python manage.py create_demo_companies

Idempotent: safe to run repeatedly without creating duplicate users, profiles, or listings.
"""

from __future__ import annotations

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from accountapp.auth_tracking import record_company_join, record_registration_event
from accountapp.models import JobCategory, Opportunity, UserProfile
from adminapp.models import CompanyVerificationRecord
from companyapp.models import CompanyProfile, CompanySettings

DEMO_COMPANIES = [
    # Five Job Companies
    {
        "company_name": "TechNova Solutions",
        "email": "hr@technova.demo",
        "password": "Tech@12345",
        "username": "demo_technova",
        "company_type": "Job Company",
        "industry": "Software Development",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "country": "India",
        "company_size": "51-200",
        "website_url": "https://technova.demo",
        "description": "Enterprise software engineering company building scalable Python, Django, and cloud platforms.",
        "listing": {
            "type": Opportunity.TYPE_JOB,
            "title": "Python Django Developer",
            "category_slug": "python",
            "location": "Ahmedabad, Gujarat",
            "work_mode": "Hybrid",
            "job_type": "Full-Time",
            "experience": "0-2 Years",
            "qualification": "B.Tech / BCA / MCA in CS or IT",
            "salary": "5 - 8 LPA",
            "skills": "Python, Django, REST API, MySQL, Git",
            "description": "Design and build scalable backend APIs and Django web applications for enterprise clients.",
            "responsibilities": "Develop Django models, views, and REST endpoints\nWrite clean unit tests and maintain code quality\nCollaborate with frontend developers and QA teams",
            "requirements": "Strong fundamentals in Python and OOP\nWorking knowledge of Django and SQL databases\nFamiliarity with Git and REST APIs",
        },
    },
    {
        "company_name": "CodeCraft Technologies",
        "email": "hr@codecraft.demo",
        "password": "Code@12345",
        "username": "demo_codecraft",
        "company_type": "Job Company",
        "industry": "Web Development",
        "city": "Pune",
        "state": "Maharashtra",
        "country": "India",
        "company_size": "51-200",
        "website_url": "https://codecraft.demo",
        "description": "Modern web application studio crafting responsive React, JavaScript, and full-stack digital products.",
        "listing": {
            "type": Opportunity.TYPE_JOB,
            "title": "Frontend React Developer",
            "category_slug": "react",
            "location": "Pune, Maharashtra",
            "work_mode": "Remote",
            "job_type": "Full-Time",
            "experience": "0-2 Years",
            "qualification": "B.Tech / B.Sc IT / MCA",
            "salary": "4.5 - 7 LPA",
            "skills": "React.js, JavaScript, HTML, CSS, Bootstrap",
            "description": "Build fast, accessible, responsive user interfaces using React.js and REST API integrations.",
            "responsibilities": "Build reusable React components\nIntegrate backend REST APIs cleanly\nOptimize UI responsiveness across devices",
            "requirements": "Solid HTML5, CSS3, and ES6+ JavaScript skills\nHands-on experience with React.js\nUnderstanding of responsive layouts",
        },
    },
    {
        "company_name": "InnovateTech Solutions",
        "email": "hr@innovatetech.demo",
        "password": "Inno@12345",
        "username": "demo_innovatetech",
        "company_type": "Job Company",
        "industry": "Enterprise IT",
        "city": "Bengaluru",
        "state": "Karnataka",
        "country": "India",
        "company_size": "201-500",
        "website_url": "https://innovatetech.demo",
        "description": "Product engineering firm delivering Java microservices, API platforms, and scalable enterprise apps.",
        "listing": {
            "type": Opportunity.TYPE_JOB,
            "title": "Java Backend Engineer",
            "category_slug": "java",
            "location": "Bengaluru, Karnataka",
            "work_mode": "Hybrid",
            "job_type": "Full-Time",
            "experience": "1-3 Years",
            "qualification": "B.E. / B.Tech / MCA",
            "salary": "6 - 10 LPA",
            "skills": "Java, Spring Boot, Hibernate, MySQL, REST API",
            "description": "Engineer high-throughput Java Spring Boot services supporting millions of monthly transactions.",
            "responsibilities": "Develop Spring Boot microservices\nDesign normalized relational schemas in MySQL\nParticipate in code reviews and sprint planning",
            "requirements": "Strong Core Java & OOP skills\nExperience with Spring Boot and MySQL\nKnowledge of RESTful architecture",
        },
    },
    {
        "company_name": "WebSphere Technologies",
        "email": "hr@websphere.demo",
        "password": "Web@12345",
        "username": "demo_websphere",
        "company_type": "Job Company",
        "industry": "Web Solutions",
        "city": "Mumbai",
        "state": "Maharashtra",
        "country": "India",
        "company_size": "11-50",
        "website_url": "https://websphere.demo",
        "description": "Full-stack web solutions agency building portals, CMS systems, and e-commerce platforms.",
        "listing": {
            "type": Opportunity.TYPE_JOB,
            "title": "Full Stack Web Developer",
            "category_slug": "web-development",
            "location": "Mumbai, Maharashtra",
            "work_mode": "On-site",
            "job_type": "Full-Time",
            "experience": "0-2 Years",
            "qualification": "B.Sc IT / BCA / B.Tech",
            "salary": "4 - 6.5 LPA",
            "skills": "HTML, CSS, JavaScript, Bootstrap, Python, MySQL",
            "description": "Deliver end-to-end responsive websites and dynamic web portals for growing businesses.",
            "responsibilities": "Develop responsive frontend pages with Bootstrap\nBuild server-side logic and database migrations\nDeploy and test cross-browser features",
            "requirements": "Proficiency in HTML, CSS, JavaScript, and Bootstrap\nBasic backend experience in Python or PHP\nGood problem-solving attitude",
        },
    },
    {
        "company_name": "CloudVision Technologies",
        "email": "hr@cloudvision.demo",
        "password": "Cloud@12345",
        "username": "demo_cloudvision",
        "company_type": "Job Company",
        "industry": "Data & Cloud Analytics",
        "city": "Hyderabad",
        "state": "Telangana",
        "country": "India",
        "company_size": "51-200",
        "website_url": "https://cloudvision.demo",
        "description": "Cloud analytics and BI engineering company helping organizations turn data into decisions.",
        "listing": {
            "type": Opportunity.TYPE_JOB,
            "title": "Data Analyst",
            "category_slug": "data-analytics",
            "location": "Hyderabad, Telangana",
            "work_mode": "Hybrid",
            "job_type": "Full-Time",
            "experience": "0-2 Years",
            "qualification": "B.Tech / B.Sc / M.Sc in Data or CS",
            "salary": "5 - 8.5 LPA",
            "skills": "Python, SQL, Excel, Power BI, Statistics",
            "description": "Analyze business datasets, build interactive dashboards, and surface actionable KPI insights.",
            "responsibilities": "Write SQL queries to extract and clean data\nBuild Power BI dashboards for leadership\nDocument metrics and analytical findings",
            "requirements": "Strong SQL and spreadsheet modeling skills\nExperience with Python data libraries\nAnalytical mindset with clear communication",
        },
    },
    # Five Internship Companies
    {
        "company_name": "SkillBridge Technologies",
        "email": "internship@skillbridge.demo",
        "password": "Skill@12345",
        "username": "demo_skillbridge",
        "company_type": "Internship Company",
        "industry": "EdTech & Software",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "country": "India",
        "company_size": "11-50",
        "website_url": "https://skillbridge.demo",
        "description": "Hands-on software engineering internship hub mentoring students on real Python and Django products.",
        "listing": {
            "type": Opportunity.TYPE_INTERNSHIP,
            "title": "Python Django Intern",
            "category_slug": "python",
            "location": "Ahmedabad, Gujarat",
            "work_mode": "Hybrid",
            "job_type": "Internship",
            "duration": "3 Months",
            "stipend": "10,000/month",
            "experience": "Fresher / Student",
            "qualification": "Pursuing B.Tech / BCA / MCA / B.Sc IT",
            "skills": "Python, Django, SQL, Git",
            "description": "Work with senior mentors to build web modules, write tests, and learn Django production workflows.",
            "responsibilities": "Implement assigned Django views and models\nFix bugs and test pull requests\nParticipate in weekly mentor reviews",
            "requirements": "Good grasp of Python basics\nInterest in backend web development\nAvailable for 3 months",
        },
    },
    {
        "company_name": "DevSpark Solutions",
        "email": "internship@devspark.demo",
        "password": "Dev@12345",
        "username": "demo_devspark",
        "company_type": "Internship Company",
        "industry": "Web Development",
        "city": "Surat",
        "state": "Gujarat",
        "country": "India",
        "company_size": "11-50",
        "website_url": "https://devspark.demo",
        "description": "Digital product team running structured frontend and responsive web development internships.",
        "listing": {
            "type": Opportunity.TYPE_INTERNSHIP,
            "title": "Web Development Intern",
            "category_slug": "web-development",
            "location": "Remote",
            "work_mode": "Remote",
            "job_type": "Internship",
            "duration": "6 Months",
            "stipend": "12,000/month",
            "experience": "Fresher / Student",
            "qualification": "Pursuing any CS/IT degree",
            "skills": "HTML, CSS, JavaScript, Bootstrap, Git",
            "description": "Build responsive client landing pages and interactive UI components alongside experienced developers.",
            "responsibilities": "Convert UI mockups into responsive HTML/CSS/Bootstrap pages\nAdd client-side JavaScript interactions\nCollaborate using Git and GitHub",
            "requirements": "Knowledge of HTML5, CSS3, and JavaScript\nPortfolio or mini-project link preferred\nSelf-motivated remote communicator",
        },
    },
    {
        "company_name": "DataMind Technologies",
        "email": "internship@datamind.demo",
        "password": "Data@12345",
        "username": "demo_datamind",
        "company_type": "Internship Company",
        "industry": "Data Analytics & AI",
        "city": "Bengaluru",
        "state": "Karnataka",
        "country": "India",
        "company_size": "51-200",
        "website_url": "https://datamind.demo",
        "description": "Data science and analytics company training interns on SQL reporting, Python analytics, and BI.",
        "listing": {
            "type": Opportunity.TYPE_INTERNSHIP,
            "title": "Data Analytics Intern",
            "category_slug": "data-analytics",
            "location": "Bengaluru, Karnataka",
            "work_mode": "Remote",
            "job_type": "Internship",
            "duration": "4 Months",
            "stipend": "15,000/month",
            "experience": "Fresher / Student",
            "qualification": "Pursuing B.Tech / B.Sc / BCA / M.Sc",
            "skills": "Python, SQL, Excel, Power BI",
            "description": "Support data cleaning, exploratory analysis, and dashboard automation for real analytics projects.",
            "responsibilities": "Prepare clean datasets using Python and SQL\nDesign weekly KPI summary charts\nPresent findings to mentors",
            "requirements": "Comfort with Excel and basic SQL\nFamiliarity with Python fundamentals\nAttention to detail",
        },
    },
    {
        "company_name": "AppVerse Technologies",
        "email": "internship@appverse.demo",
        "password": "App@12345",
        "username": "demo_appverse",
        "company_type": "Internship Company",
        "industry": "Mobile App Development",
        "city": "Pune",
        "state": "Maharashtra",
        "country": "India",
        "company_size": "11-50",
        "website_url": "https://appverse.demo",
        "description": "Cross-platform mobile development studio mentoring interns in Flutter, Dart, and UI/UX.",
        "listing": {
            "type": Opportunity.TYPE_INTERNSHIP,
            "title": "Mobile App Development Intern",
            "category_slug": "mobile-development",
            "location": "Pune, Maharashtra",
            "work_mode": "Hybrid",
            "job_type": "Internship",
            "duration": "3 Months",
            "stipend": "8,000/month",
            "experience": "Fresher / Student",
            "qualification": "Pursuing CS / IT / Diploma",
            "skills": "Flutter, Dart, Firebase, REST API",
            "description": "Contribute to mobile app screens, API integrations, and usability testing on Android & iOS builds.",
            "responsibilities": "Develop reusable Flutter widgets\nConnect mobile screens to REST APIs\nTest apps on emulators and physical devices",
            "requirements": "Basic understanding of Dart or OOP\nEagerness to learn mobile UI architecture\nAvailable for 3 months",
        },
    },
    {
        "company_name": "SecureNet Solutions",
        "email": "internship@securenet.demo",
        "password": "Secure@12345",
        "username": "demo_securenet",
        "company_type": "Internship Company",
        "industry": "Cybersecurity & Cloud",
        "city": "Mumbai",
        "state": "Maharashtra",
        "country": "India",
        "company_size": "51-200",
        "website_url": "https://securenet.demo",
        "description": "Security engineering company offering practical backend API security and QA internships.",
        "listing": {
            "type": Opportunity.TYPE_INTERNSHIP,
            "title": "UI/UX & Web Security Intern",
            "category_slug": "ui-ux-design",
            "location": "Mumbai, Maharashtra",
            "work_mode": "Hybrid",
            "job_type": "Internship",
            "duration": "3 Months",
            "stipend": "10,000/month",
            "experience": "Fresher / Student",
            "qualification": "Pursuing B.Tech / B.Sc IT / MCA",
            "skills": "Figma, Wireframing, HTML, CSS, Prototyping",
            "description": "Design secure, intuitive onboarding and dashboard flows for modern web security tools.",
            "responsibilities": "Create wireframes and clickable prototypes in Figma\nAssist in usability and accessibility audits\nDocument UI design components",
            "requirements": "Basic knowledge of Figma and web design\nInterest in user-centered design\nStrong communication skills",
        },
    },
]


class Command(BaseCommand):
    help = "Create 10 demo Company accounts (5 Job Companies + 5 Internship Companies) with profiles and active listings."

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        created_users = 0
        updated_users = 0
        created_listings = 0
        deadline = date.today() + timedelta(days=90)

        for entry in DEMO_COMPANIES:
            email = entry["email"].strip().lower()
            user = User.objects.filter(email__iexact=email).first()
            if not user:
                user = User.objects.filter(username__iexact=entry["username"]).first()

            if not user:
                user = User(
                    username=entry["username"],
                    email=email,
                    first_name=entry["company_name"].split()[0],
                    is_active=True,
                )
                user.set_password(entry["password"])
                user.save()
                created_users += 1
            else:
                changed = False
                if not user.check_password(entry["password"]):
                    user.set_password(entry["password"])
                    changed = True
                if user.email != email:
                    user.email = email
                    changed = True
                if not user.is_active:
                    user.is_active = True
                    changed = True
                if changed:
                    user.save()
                updated_users += 1

            profile, _ = UserProfile.objects.update_or_create(
                user=user,
                defaults={
                    "role": UserProfile.ROLE_RECRUITER,
                    "full_name": entry["company_name"],
                    "company_name": entry["company_name"],
                    "location": f"{entry['city']}, {entry['state']}",
                    "email_verified": True,
                    "profile_completed": True,
                },
            )
            company, _ = CompanyProfile.objects.update_or_create(
                user=user,
                defaults={
                    "company_name": entry["company_name"],
                    "company_email": email,
                    "website_url": entry["website_url"],
                    "industry": entry["industry"],
                    "company_type": entry["company_type"],
                    "description": entry["description"],
                    "location": f"{entry['city']}, {entry['state']}, {entry['country']}",
                    "city": entry["city"],
                    "state": entry["state"],
                    "country": entry["country"],
                    "company_size": entry["company_size"],
                    "profile_completed": True,
                    "is_active": True,
                },
            )
            CompanySettings.objects.get_or_create(user=user)
            CompanyVerificationRecord.objects.update_or_create(
                company_profile=company,
                defaults={
                    "status": CompanyVerificationRecord.STATUS_APPROVED,
                    "notes": "Demo company account verified via create_demo_companies.",
                },
            )
            record_registration_event(user, method=UserProfile.METHOD_EMAIL, verified=True)
            record_company_join(company)

            lst = entry["listing"]
            cat = JobCategory.objects.filter(slug=lst["category_slug"]).first()
            opp, opp_created = Opportunity.objects.get_or_create(
                posted_by=user,
                title=lst["title"],
                opportunity_type=lst["type"],
                defaults={
                    "company_profile": company,
                    "company": company.company_name,
                    "category": cat,
                    "location": lst["location"],
                    "work_mode": lst["work_mode"],
                    "job_type": lst.get("job_type", "Full-Time"),
                    "experience": lst.get("experience", "0-2 Years"),
                    "qualification": lst.get("qualification", ""),
                    "salary": lst.get("salary", ""),
                    "duration": lst.get("duration", ""),
                    "stipend": lst.get("stipend", ""),
                    "skills": lst["skills"],
                    "description": lst["description"],
                    "responsibilities": lst.get("responsibilities", ""),
                    "requirements": lst.get("requirements", ""),
                    "deadline": deadline,
                    "listing_status": Opportunity.STATUS_ACTIVE,
                    "is_active": True,
                    "is_featured": True,
                    "is_sample": False,
                },
            )
            if opp_created:
                created_listings += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo companies ready: {created_users} created, {updated_users} synced "
                f"(total {len(DEMO_COMPANIES)}), {created_listings} new active listings created."
            )
        )
