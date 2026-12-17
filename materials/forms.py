"""Forms for uploading study materials and recorded classes."""

from django import forms

from academics.models import Subject

from .models import RecordedClass, StudyMaterial


class StudyMaterialForm(forms.ModelForm):
    """Teacher/admin form to publish a study material for a subject."""

    class Meta:
        model = StudyMaterial
        fields = ["subject", "title", "material_type", "description", "file", "is_published"]
        widgets = {
            "subject": forms.Select(attrs={"class": "form-select"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "material_type": forms.Select(attrs={"class": "form-select"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "file": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "is_published": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].queryset = Subject.objects.filter(is_active=True)


class RecordedClassForm(forms.ModelForm):
    """Teacher/admin form to publish a recorded class.

    A recording must have a file or an external URL; validating this in the
    form keeps the UI honest and blocks empty records server-side.
    """

    class Meta:
        model = RecordedClass
        fields = [
            "subject",
            "title",
            "description",
            "video_file",
            "video_url",
            "recorded_on",
            "is_published",
        ]
        widgets = {
            "subject": forms.Select(attrs={"class": "form-select"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "video_file": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "video_url": forms.URLInput(attrs={"class": "form-control", "placeholder": "https://..."}),
            "recorded_on": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "is_published": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].queryset = Subject.objects.filter(is_active=True)

    def clean(self):
        cleaned = super().clean()
        has_file = bool(cleaned.get("video_file")) or bool(getattr(self.instance, "video_file", None))
        has_url = bool(cleaned.get("video_url"))
        if not has_file and not has_url:
            raise forms.ValidationError("Provide either a recorded video file or an external video URL.")
        return cleaned
