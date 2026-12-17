"""Forms for practice tests and submission review."""

from django import forms

from academics.models import Subject

from .models import PracticeTest, SubmissionStatus, TestSubmission


class PracticeTestForm(forms.ModelForm):
    """Teacher/admin form to publish a practice test for a subject."""

    class Meta:
        model = PracticeTest
        fields = ["subject", "title", "description", "paper_file", "max_marks", "due_date", "is_published"]
        widgets = {
            "subject": forms.Select(attrs={"class": "form-select"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "paper_file": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "max_marks": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "due_date": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "is_published": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].queryset = Subject.objects.filter(is_active=True)
        # Accept the value submitted by an <input type="datetime-local">.
        self.fields["due_date"].input_formats = [
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
        ]
        if not self.instance.pk:
            self.fields["due_date"].widget.is_localized = False


class SubmissionReviewForm(forms.ModelForm):
    """Teacher form to record marks, feedback and the review status.

    Status is deliberately restricted to UNDER_REVIEW / REVIEWED: a teacher
    never sets the initial SUBMITTED state here.
    """

    class Meta:
        model = TestSubmission
        fields = ["marks_awarded", "feedback", "status"]
        widgets = {
            "marks_awarded": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": 0}),
            "feedback": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "status": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status"].choices = [
            (SubmissionStatus.UNDER_REVIEW, SubmissionStatus.UNDER_REVIEW.label),
            (SubmissionStatus.REVIEWED, SubmissionStatus.REVIEWED.label),
        ]
