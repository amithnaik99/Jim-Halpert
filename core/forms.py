"""Administrator forms for institution branding and get-help content."""

from django import forms

from .models import GeneralInquiry, InstitutionConfig


class InstitutionConfigForm(forms.ModelForm):
    class Meta:
        model = InstitutionConfig
        fields = ["name", "short_name", "app_name", "tagline", "address", "logo", "anonymous_complaint_url"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "short_name": forms.TextInput(attrs={"class": "form-control"}),
            "app_name": forms.TextInput(attrs={"class": "form-control"}),
            "tagline": forms.TextInput(attrs={"class": "form-control"}),
            "address": forms.TextInput(attrs={"class": "form-control"}),
            "logo": forms.ClearableFileInput(attrs={"class": "form-control", "accept": "image/*"}),
            "anonymous_complaint_url": forms.URLInput(attrs={"class": "form-control"}),
        }


class GeneralInquiryForm(forms.ModelForm):
    class Meta:
        model = GeneralInquiry
        fields = [
            "office_name", "contact_number", "email",
            "office_location", "working_hours", "support_information",
        ]
        widgets = {
            "office_name": forms.TextInput(attrs={"class": "form-control"}),
            "contact_number": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "office_location": forms.TextInput(attrs={"class": "form-control"}),
            "working_hours": forms.TextInput(attrs={"class": "form-control"}),
            "support_information": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
        }
