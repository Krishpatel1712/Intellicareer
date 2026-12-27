"""Django ModelForms for Company / Recruiter Dashboard."""

from django import forms

from accountapp.models import Opportunity

from .models import CompanyProfile, Interview


class CompanyProfileForm(forms.ModelForm):
    class Meta:
        model = CompanyProfile
        fields = [
            "company_name", "logo", "company_email", "contact_number", "website_url",
            "industry", "company_type", "description", "location", "city", "state", "country", "company_size", "established_year",
            "address", "linkedin_url", "twitter_url", "github_url",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "address": forms.TextInput(attrs={"placeholder": "Full street address"}),
            "company_name": forms.TextInput(attrs={"placeholder": "e.g., NovaTech Systems"}),
            "website_url": forms.URLInput(attrs={"placeholder": "https://yourcompany.com"}),
            "linkedin_url": forms.URLInput(attrs={"placeholder": "https://linkedin.com/company/..."}),
            "twitter_url": forms.URLInput(attrs={"placeholder": "https://x.com/..."}),
            "github_url": forms.URLInput(attrs={"placeholder": "https://github.com/..."}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            cls = "form-select" if isinstance(field.widget, forms.Select) else "form-control"
            field.widget.attrs["class"] = cls
        self.fields["company_name"].required = True

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if logo and hasattr(logo, "size") and logo.size > 3 * 1024 * 1024:
            raise forms.ValidationError("Company logo must be smaller than 3 MB.")
        return logo


class JobForm(forms.ModelForm):
    class Meta:
        model = Opportunity
        fields = [
            "title", "category", "description", "skills", "qualification",
            "experience", "salary", "job_type", "work_mode", "location",
            "vacancies", "deadline", "listing_status",
            "responsibilities", "requirements",
        ]
        labels = {
            "title": "Job Title",
            "description": "Job Description",
            "skills": "Required Skills (comma-separated)",
            "experience": "Experience Required",
            "salary": "Salary Range",
            "location": "Job Location",
            "vacancies": "Number of Vacancies",
            "deadline": "Application Deadline",
            "listing_status": "Job Status",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "responsibilities": forms.Textarea(attrs={"rows": 3, "placeholder": "One item per line"}),
            "requirements": forms.Textarea(attrs={"rows": 3, "placeholder": "One item per line"}),
            "deadline": forms.DateInput(attrs={"type": "date"}),
            "job_type": forms.Select(choices=[
                ("Full-Time", "Full-Time"),
                ("Part-Time", "Part-Time"),
                ("Contract", "Contract"),
            ]),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            cls = "form-select" if isinstance(field.widget, forms.Select) else "form-control"
            field.widget.attrs["class"] = cls


class InternshipForm(forms.ModelForm):
    class Meta:
        model = Opportunity
        fields = [
            "title", "category", "description", "skills", "qualification",
            "duration", "stipend", "work_mode", "location",
            "vacancies", "deadline", "listing_status",
            "responsibilities", "requirements",
        ]
        labels = {
            "title": "Internship Title",
            "skills": "Required Skills (comma-separated)",
            "duration": "Internship Duration",
            "vacancies": "Available Positions",
            "deadline": "Application Deadline",
            "listing_status": "Internship Status",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "responsibilities": forms.Textarea(attrs={"rows": 3, "placeholder": "One item per line"}),
            "requirements": forms.Textarea(attrs={"rows": 3, "placeholder": "One item per line"}),
            "deadline": forms.DateInput(attrs={"type": "date"}),
            "duration": forms.TextInput(attrs={"placeholder": "e.g., 3 Months"}),
            "stipend": forms.TextInput(attrs={"placeholder": "e.g., ₹12,000 / month"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            cls = "form-select" if isinstance(field.widget, forms.Select) else "form-control"
            field.widget.attrs["class"] = cls


class InterviewForm(forms.ModelForm):
    class Meta:
        model = Interview
        fields = [
            "student", "opportunity", "interview_date", "interview_time",
            "mode", "meeting_link", "location", "notes", "status",
        ]
        widgets = {
            "interview_date": forms.DateInput(attrs={"type": "date"}),
            "interview_time": forms.TimeInput(attrs={"type": "time"}),
            "notes": forms.Textarea(attrs={"rows": 3, "placeholder": "Agenda, instructions, or topics to prepare..."}),
            "meeting_link": forms.URLInput(attrs={"placeholder": "https://meet.google.com/..."}),
            "location": forms.TextInput(attrs={"placeholder": "Office address (for offline interviews)"}),
        }

    def __init__(self, *args, company_user=None, student_qs=None, **kwargs):
        super().__init__(*args, **kwargs)
        if company_user is not None:
            self.fields["opportunity"].queryset = Opportunity.objects.filter(posted_by=company_user)
        if student_qs is not None:
            self.fields["student"].queryset = student_qs
        for field in self.fields.values():
            cls = "form-select" if isinstance(field.widget, forms.Select) else "form-control"
            field.widget.attrs["class"] = cls
