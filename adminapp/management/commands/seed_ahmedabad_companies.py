"""Seed curated, real, verifiable Ahmedabad IT companies into DirectoryCompany.

Safe and idempotent to re-run. Does NOT touch manually registered CompanyProfile records.
Does NOT claim completeness across every company in Ahmedabad.
"""

from django.core.management.base import BaseCommand

from adminapp.models import DirectoryCompany


VERIFIED_AHMEDABAD_COMPANIES = [
    {
        "company_name": "TatvaSoft",
        "website_url": "https://www.tatvasoft.com",
        "location": "Rajpath Club Road, Off SG Highway, Ahmedabad",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_SOFTWARE,
        "description": "Global software development company offering custom software, web, and mobile application development services.",
        "has_jobs": True,
        "has_internships": True,
        "source_url": "https://www.tatvasoft.com",
    },
    {
        "company_name": "Radixweb",
        "website_url": "https://radixweb.com",
        "location": "SG Highway / Chharodi, Ahmedabad",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_SOFTWARE,
        "description": "Custom software engineering and product development partner offering cloud consulting, BI/data analytics, DevOps, and enterprise IT solutions.",
        "has_jobs": True,
        "has_internships": True,
        "source_url": "https://radixweb.com",
    },
    {
        "company_name": "Cygnet.One",
        "website_url": "https://www.cygnet.one",
        "location": "Ahmedabad, Gujarat",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_WEB,
        "description": "Global technology solutions provider offering digital engineering, enterprise modernization, tax-tech automation, and quality engineering services.",
        "has_jobs": True,
        "has_internships": True,
        "source_url": "https://www.cygnet.one",
    },
    {
        "company_name": "Mindinventory",
        "website_url": "https://www.mindinventory.com",
        "location": "Ahmedabad, Gujarat",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_WEB,
        "description": "Software and mobile app development company providing custom web development, UI/UX design, enterprise software, and AI solutions.",
        "has_jobs": True,
        "has_internships": True,
        "source_url": "https://www.mindinventory.com",
    },
    {
        "company_name": "Hyperlink InfoSystem",
        "website_url": "https://www.hyperlinkinfosystem.com",
        "location": "Ahmedabad, Gujarat",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_MOBILE,
        "description": "Mobile app and web development agency in Ahmedabad offering AI/ML, blockchain, cloud computing, data analytics, and digital marketing services.",
        "has_jobs": True,
        "has_internships": True,
        "source_url": "https://www.hyperlinkinfosystem.com",
    },
    {
        "company_name": "eInfochips",
        "website_url": "https://www.einfochips.com",
        "location": "Ahmedabad, Gujarat",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_SERVICES,
        "description": "Arrow Electronics company providing product engineering, software engineering, and semiconductor design services with major operations in Ahmedabad.",
        "has_jobs": True,
        "has_internships": True,
        "source_url": "https://www.einfochips.com",
    },
    {
        "company_name": "Dev Information Technology Ltd (DEV IT)",
        "website_url": "https://www.devitpl.com",
        "location": "Ahmedabad, Gujarat",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_SERVICES,
        "description": "CMMI Level 5 appraised IT solutions and managed services provider headquartered in Ahmedabad, spanning cloud, cybersecurity, data analytics, and AI.",
        "has_jobs": True,
        "has_internships": True,
        "source_url": "https://www.devitpl.com",
    },
    {
        "company_name": "Simform",
        "website_url": "https://www.simform.com",
        "location": "Ahmedabad, Gujarat",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_CLOUD,
        "description": "AI-native digital and product engineering company specializing in cloud engineering, data platforms, mobile, and web application development.",
        "has_jobs": True,
        "has_internships": True,
        "source_url": "https://www.simform.com",
    },
    {
        "company_name": "Tridhya Tech",
        "website_url": "https://www.tridhyatech.com",
        "location": "Ahmedabad, Gujarat",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_CYBER,
        "description": "Digital transformation and enterprise software firm offering cybersecurity services (VAPT, audits), cloud & DevOps engineering, AI, and data engineering.",
        "has_jobs": True,
        "has_internships": False,
        "source_url": "https://www.tridhyatech.com",
    },
    {
        "company_name": "SoluLab",
        "website_url": "https://www.solulab.com",
        "location": "Ahmedabad, Gujarat",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_BLOCKCHAIN,
        "description": "Blockchain and artificial intelligence development company delivering smart contracts, DeFi, DApps, cloud solutions, and web/mobile engineering.",
        "has_jobs": True,
        "has_internships": True,
        "source_url": "https://www.solulab.com",
    },
    {
        "company_name": "Bacancy Technology",
        "website_url": "https://www.bacancytechnology.com",
        "location": "Times Corporate Park, Thaltej–SG Highway, Ahmedabad",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_AI,
        "description": "Product engineering, software, cloud, data analytics, and AI solutions provider headquartered in Ahmedabad.",
        "has_jobs": True,
        "has_internships": True,
        "source_url": "https://www.bacancytechnology.com",
    },
    {
        "company_name": "Xatch Software Inc.",
        "website_url": "https://www.xatchsoft.com",
        "location": "Palladium, Corporate Road, Prahlad Nagar, Ahmedabad",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_AI,
        "description": "Software solutions provider specializing in AI, computer vision, and web application development.",
        "has_jobs": True,
        "has_internships": False,
        "source_url": "https://www.xatchsoft.com",
    },
    {
        "company_name": "Globalique",
        "website_url": "https://www.globalique.com",
        "location": "Ahmedabad, Gujarat",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_DATA,
        "description": "Technology and marketing provider offering data analytics, ERP/automation, cloud services, website development, SEO, and performance digital marketing.",
        "has_jobs": True,
        "has_internships": False,
        "source_url": "https://www.globalique.com",
    },
    {
        "company_name": "ShoutnHike",
        "website_url": "https://www.shoutnhike.com",
        "location": "Ahmedabad, Gujarat",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "industry": DirectoryCompany.INDUSTRY_MARKETING,
        "description": "Digital marketing, SEO, and web design/development agency focused on branding, PPC, social media management, and online growth strategies.",
        "has_jobs": True,
        "has_internships": True,
        "source_url": "https://www.shoutnhike.com",
    },
]


class Command(BaseCommand):
    help = "Seed curated, real, verifiable Ahmedabad IT companies into DirectoryCompany (idempotent)."

    def handle(self, *args, **options):
        created_cnt = 0
        updated_cnt = 0
        for item in VERIFIED_AHMEDABAD_COMPANIES:
            _, created = DirectoryCompany.objects.update_or_create(
                company_name=item["company_name"],
                defaults={
                    "website_url": item["website_url"],
                    "location": item["location"],
                    "city": item["city"],
                    "state": item["state"],
                    "industry": item["industry"],
                    "description": item["description"],
                    "has_jobs": item["has_jobs"],
                    "has_internships": item["has_internships"],
                    "source_url": item["source_url"],
                    "is_approved": True,
                    "is_active": True,
                },
            )
            if created:
                created_cnt += 1
            else:
                updated_cnt += 1
        self.stdout.write(
            self.style.SUCCESS(
                f"Ahmedabad IT Directory synced: {created_cnt} created, {updated_cnt} updated "
                f"({DirectoryCompany.objects.count()} total directory records)."
            )
        )
