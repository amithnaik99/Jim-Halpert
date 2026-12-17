"""Forms for the academics catalogue.

Every ModelForm subclasses :class:`BootstrapModelForm`, which applies the right
Bootstrap 5 class (``form-control`` / ``form-select`` / ``form-check-input``) to
each widget so a plain ``{{ field }}`` renders neatly in templates.
"""

from django import forms

from .models import (
    AcademicScheme,
    AdmissionBatch,
    Department,
    Programme,
    Section,
    Semester,
    Subject,
    TeachingAssignment,
)


class BootstrapModelForm(forms.ModelForm):
    """Base ModelForm that sprinkles the correct Bootstrap classes on widgets."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            existing = widget.attrs.get("class", "")
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = f"{existing} {css}".strip()


class DepartmentForm(BootstrapModelForm):
    class Meta:
        model = Department
        fields = ["name", "code", "hod", "description", "is_active"]


class ProgrammeForm(BootstrapModelForm):
    class Meta:
        model = Programme
        fields = [
            "name",
            "code",
            "department",
            "level",
            "duration_years",
            "total_semesters",
            "description",
            "is_offered_current_year",
            "is_active",
        ]


class AcademicSchemeForm(BootstrapModelForm):
    class Meta:
        model = AcademicScheme
        fields = ["name", "regulation_code", "effective_from_year", "description", "is_active"]


class AdmissionBatchForm(BootstrapModelForm):
    class Meta:
        model = AdmissionBatch
        fields = ["name", "admission_year", "scheme", "description", "is_active"]


class SemesterForm(BootstrapModelForm):
    class Meta:
        model = Semester
        fields = ["programme", "number", "label"]


class SectionForm(BootstrapModelForm):
    class Meta:
        model = Section
        fields = ["programme", "semester", "name"]


class SubjectForm(BootstrapModelForm):
    class Meta:
        model = Subject
        fields = [
            "code",
            "name",
            "programme",
            "department",
            "scheme",
            "batch",
            "semester",
            "credits",
            "planned_classes",
            "subject_type",
            "assigned_teacher",
            "syllabus_file",
            "is_foundation_common",
            "is_active",
        ]


class TeachingAssignmentForm(BootstrapModelForm):
    class Meta:
        model = TeachingAssignment
        fields = ["teacher", "subject", "section", "academic_year", "is_active"]


class CurriculumImportForm(forms.Form):
    """Upload form for the curriculum subject CSV importer."""

    csv_file = forms.FileField(
        label="Curriculum CSV",
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".csv"}),
    )
