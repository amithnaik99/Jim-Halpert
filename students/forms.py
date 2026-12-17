"""Administrator forms for the students app.

``StudentCreateForm`` lets an administrator add a single student by hand,
without preparing a CSV file. It mirrors the fields the CSV importer accepts so
both paths create identical records.
"""

from django import forms
from django.contrib.auth import get_user_model

from academics.models import (
    AcademicScheme,
    AdmissionBatch,
    Department,
    Programme,
    Section,
    Semester,
    Subject,
)

User = get_user_model()


class StudentCreateForm(forms.Form):
    """Manually add one student (login + profile + fee record)."""

    usn = forms.CharField(label="USN", max_length=30)
    full_name = forms.CharField(label="Full name", max_length=150)
    email = forms.EmailField(required=False)
    phone = forms.CharField(label="Phone", max_length=20, required=False)
    admission_number = forms.CharField(label="Admission number", max_length=40, required=False)
    date_of_birth = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"})
    )

    programme = forms.ModelChoiceField(queryset=Programme.objects.filter(is_active=True))
    department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True), required=False,
        help_text="Leave blank to use the programme's department.",
    )
    branch = forms.CharField(max_length=120, required=False)
    scheme = forms.ModelChoiceField(
        label="Academic scheme", queryset=AcademicScheme.objects.filter(is_active=True), required=False
    )
    batch = forms.ModelChoiceField(
        label="Admission batch", queryset=AdmissionBatch.objects.filter(is_active=True), required=False
    )
    academic_year = forms.CharField(max_length=20, required=False)
    semester = forms.ModelChoiceField(
        queryset=Semester.objects.select_related("programme"), required=False
    )
    section = forms.ModelChoiceField(
        queryset=Section.objects.select_related("programme", "semester"), required=False
    )
    subjects = forms.ModelMultipleChoiceField(
        queryset=Subject.objects.filter(is_active=True).select_related("programme", "semester"),
        required=False,
        help_text="Optional. Hold Ctrl/Cmd to select more than one.",
    )

    guardian_name = forms.CharField(max_length=150, required=False)
    guardian_contact = forms.CharField(max_length=20, required=False)
    profile_photo = forms.ImageField(required=False)

    total_fees = forms.DecimalField(
        required=False, min_value=0, decimal_places=2, label="Total fees (₹)"
    )
    paid_fees = forms.DecimalField(
        required=False, min_value=0, decimal_places=2, label="Paid fees (₹)"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            existing = widget.attrs.get("class", "")
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, forms.SelectMultiple):
                css = "form-select"
                widget.attrs.setdefault("size", 6)
            elif isinstance(widget, (forms.Select,)):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = f"{existing} {css}".strip()

    def clean_usn(self):
        usn = self.cleaned_data["usn"].strip().upper()
        if User.objects.filter(username__iexact=usn).exists():
            raise forms.ValidationError("A user account with this USN already exists.")
        return usn

    def clean(self):
        cleaned = super().clean()
        programme = cleaned.get("programme")
        semester = cleaned.get("semester")
        section = cleaned.get("section")

        if programme and semester and semester.programme_id != programme.id:
            self.add_error("semester", "Selected semester does not belong to the chosen programme.")
        if section:
            if programme and section.programme_id != programme.id:
                self.add_error("section", "Selected section does not belong to the chosen programme.")
            if semester and section.semester_id != semester.id:
                self.add_error("section", "Selected section does not belong to the chosen semester.")

        total = cleaned.get("total_fees")
        paid = cleaned.get("paid_fees")
        if total is not None and paid is not None and paid > total:
            self.add_error("paid_fees", "Paid fees cannot be greater than total fees.")
        return cleaned
