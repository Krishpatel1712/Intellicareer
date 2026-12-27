"""Django ModelForms for AdminApp CRUD operations."""

from django import forms
from django.contrib.auth.models import User

from accountapp.models import Opportunity, UserProfile
from companyapp.models import CompanyProfile

from .models import DirectoryCompany


class AdminStudentEditForm(forms.ModelForm):
    phone = forms.CharField(max_length=24, required=False, widget=forms.TextInput(attrs={"class": "form-control form-control-sm"}))
    location = forms.CharField(max_length=120, required=False, widget=forms.TextInput(attrs={"class": "form-control form-control-sm"}))
    college = forms.CharField(max_length=180, required=False, widget=forms.TextInput(attrs={"class": "form-control form-control-sm"}))
    degree = forms.CharField(max_length=120, required=False, widget=forms.TextInput(attrs={"class": "form-control form-control-sm"}))
    skills = forms.CharField(max_length=300, required=False, widget=forms.TextInput(attrs={"class": "form-control form-control-sm"}))

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "is_active"]
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "last_name": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "email": forms.EmailInput(attrs={"class": "form-control form-control-sm"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, profile: UserProfile | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self._profile = profile
        if profile:
            self.fields["phone"].initial = profile.phone
            self.fields["location"].initial = profile.location
            self.fields["college"].initial = profile.college
            self.fields["degree"].initial = profile.degree
            self.fields["skills"].initial = profile.skills

    def save(self, commit=True):
        user = super().save(commit=commit)
        if self._profile and commit:
            self._profile.phone = self.cleaned_data.get("phone", "")
            self._profile.location = self.cleaned_data.get("location", "")
            self._profile.college = self.cleaned_data.get("college", "")
            self._profile.degree = self.cleaned_data.get("degree", "")
            self._profile.skills = self.cleaned_data.get("skills", "")
            self._profile.save(update_fields=["phone", "location", "college", "degree", "skills", "updated_at"])
        return user


class AdminCompanyEditForm(forms.ModelForm):
    class Meta:
        model = CompanyProfile
        fields = [
            "company_name",
            "logo",
            "company_email",
            "contact_number",
            "website_url",
            "industry",
            "location",
            "city",
            "state",
            "company_size",
            "description",
            "is_active",
        ]
        widgets = {
            "company_name": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "logo": forms.ClearableFileInput(attrs={"class": "form-control form-control-sm"}),
            "company_email": forms.EmailInput(attrs={"class": "form-control form-control-sm"}),
            "contact_number": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "website_url": forms.URLInput(attrs={"class": "form-control form-control-sm"}),
            "industry": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "location": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "city": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "state": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "company_size": forms.Select(attrs={"class": "form-select form-select-sm"}),
            "description": forms.Textarea(attrs={"class": "form-control form-control-sm", "rows": 3}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class DirectoryCompanyForm(forms.ModelForm):
    class Meta:
        model = DirectoryCompany
        fields = [
            "company_name",
            "logo",
            "website_url",
            "location",
            "city",
            "state",
            "industry",
            "description",
            "source_url",
            "has_jobs",
            "has_internships",
            "is_approved",
            "is_active",
        ]
        widgets = {
            "company_name": forms.TextInput(attrs={"class": "form-control form-control-sm", "placeholder": "Official company name"}),
            "logo": forms.ClearableFileInput(attrs={"class": "form-control form-control-sm"}),
            "website_url": forms.URLInput(attrs={"class": "form-control form-control-sm", "placeholder": "https://example.com"}),
            "location": forms.TextInput(attrs={"class": "form-control form-control-sm", "placeholder": "e.g., SG Highway, Prahlad Nagar"}),
            "city": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "state": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "industry": forms.Select(attrs={"class": "form-select form-select-sm"}),
            "description": forms.Textarea(attrs={"class": "form-control form-control-sm", "rows": 3}),
            "source_url": forms.URLInput(attrs={"class": "form-control form-control-sm", "placeholder": "Verifiable source URL"}),
            "has_jobs": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "has_internships": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "is_approved": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class AdminOpportunityForm(forms.ModelForm):
    class Meta:
        model = Opportunity
        fields = [
            "title",
            "company",
            "category",
            "location",
            "work_mode",
            "job_type",
            "experience",
            "salary",
            "duration",
            "stipend",
            "skills",
            "qualification",
            "vacancies",
            "deadline",
            "description",
            "listing_status",
            "is_active",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "company": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "category": forms.Select(attrs={"class": "form-select form-select-sm"}),
            "location": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "work_mode": forms.Select(attrs={"class": "form-select form-select-sm"}),
            "job_type": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "experience": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "salary": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "duration": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "stipend": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "skills": forms.TextInput(attrs={"class": "form-control form-control-sm", "placeholder": "Comma-separated skills"}),
            "qualification": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "vacancies": forms.NumberInput(attrs={"class": "form-control form-control-sm", "min": 1}),
            "deadline": forms.DateInput(attrs={"class": "form-control form-control-sm", "type": "date"}),
            "description": forms.Textarea(attrs={"class": "form-control form-control-sm", "rows": 4}),
            "listing_status": forms.Select(attrs={"class": "form-select form-select-sm"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }
