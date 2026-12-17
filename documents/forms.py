"""Forms for student document uploads and reviewer decisions."""

from django import forms
from django.conf import settings

from .models import DocumentSubmission


class DocumentUploadForm(forms.ModelForm):
    """Students supply a document type, an optional title and the file."""

    class Meta:
        model = DocumentSubmission
        fields = ["document_type", "title", "file"]
        labels = {"file": "Document file"}
        widgets = {
            "document_type": forms.Select(attrs={"class": "form-select"}),
            "title": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Optional label for this document"}
            ),
        }

    def clean_file(self):
        file = self.cleaned_data.get("file")
        allowed = getattr(settings, "ALLOWED_DOCUMENT_EXTENSIONS", None)
        if file and allowed and not any(file.name.lower().endswith(ext) for ext in allowed):
            raise forms.ValidationError("Unsupported file type. Please upload a permitted document format.")
        return file


class DocumentReviewForm(forms.ModelForm):
    """Reviewers set the new status and can leave remarks for the student."""

    class Meta:
        model = DocumentSubmission
        fields = ["status", "remarks"]
        widgets = {
            "status": forms.Select(attrs={"class": "form-select"}),
            "remarks": forms.Textarea(
                attrs={"class": "form-control", "rows": 3, "placeholder": "Notes shown to the student"}
            ),
        }
