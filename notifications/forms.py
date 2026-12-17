"""Form for publishing targeted notifications."""

from django import forms

from academics.models import Department, Programme, Section, Semester

from .models import Notification


class NotificationForm(forms.ModelForm):
    """Publish an announcement, optionally targeted by academic filters."""

    class Meta:
        model = Notification
        fields = [
            "title", "message", "category", "audience",
            "programme", "department", "semester", "section",
            "is_emergency", "is_published",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "message": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "audience": forms.Select(attrs={"class": "form-select"}),
            "programme": forms.Select(attrs={"class": "form-select"}),
            "department": forms.Select(attrs={"class": "form-select"}),
            "semester": forms.Select(attrs={"class": "form-select"}),
            "section": forms.Select(attrs={"class": "form-select"}),
            "is_emergency": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "is_published": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["programme"].queryset = Programme.objects.filter(is_active=True)
        self.fields["department"].queryset = Department.objects.filter(is_active=True)
        self.fields["semester"].queryset = Semester.objects.select_related("programme")
        self.fields["section"].queryset = Section.objects.select_related("programme", "semester")
        for name in ("programme", "department", "semester", "section"):
            self.fields[name].required = False
