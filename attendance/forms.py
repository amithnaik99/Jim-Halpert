"""Forms for Timetable scheduling and Attendance session management."""

from django import forms
from django.utils import timezone

from academics.models import Programme, Section, Semester, Subject
from accounts.models import TeacherProfile

from .models import AttendancePolicy, AttendanceSession, Holiday, TimetableSlot
from .services import validate_certificate_file


class TimetableSlotForm(forms.ModelForm):
    """Create or update a conflict-checked timetable slot."""

    class Meta:
        model = TimetableSlot
        fields = [
            "programme",
            "semester",
            "section",
            "subject",
            "teacher",
            "classroom",
            "day_of_week",
            "start_time",
            "end_time",
            "effective_date",
            "academic_year",
            "is_active",
        ]
        widgets = {
            "programme": forms.Select(attrs={"class": "form-select"}),
            "semester": forms.Select(attrs={"class": "form-select"}),
            "section": forms.Select(attrs={"class": "form-select"}),
            "subject": forms.Select(attrs={"class": "form-select"}),
            "teacher": forms.Select(attrs={"class": "form-select"}),
            "classroom": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. Block A - 301"}),
            "day_of_week": forms.Select(attrs={"class": "form-select"}),
            "start_time": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "end_time": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "effective_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "academic_year": forms.TextInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["programme"].queryset = Programme.objects.filter(is_active=True)
        self.fields["semester"].queryset = Semester.objects.select_related("programme").order_by(
            "programme__code", "number"
        )
        self.fields["section"].queryset = Section.objects.select_related("programme", "semester").order_by(
            "programme__code", "semester__number", "name"
        )
        self.fields["subject"].queryset = Subject.objects.filter(is_active=True).select_related(
            "programme", "semester"
        ).order_by("programme__code", "semester__number", "code")
        self.fields["teacher"].queryset = TeacherProfile.objects.filter(is_active=True).order_by("full_name")


class AttendanceSessionCreateForm(forms.Form):
    """Metadata validated when creating a new attendance session."""

    date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}),
    )
    session_label = forms.CharField(
        max_length=40,
        initial="09:00-10:00",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. 09:00-10:00 or Session 1"}),
    )
    topic_covered = forms.CharField(
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Optional topic covered in class"}),
    )

    def clean_session_label(self):
        val = self.cleaned_data["session_label"].strip()
        if not val:
            raise forms.ValidationError("Session identifier is required.")
        return val


class AttendanceSessionUpdateForm(forms.ModelForm):
    modification_reason = forms.CharField(
        max_length=255,
        required=False,
        label="Reason for Modification",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "Required when changing any student's attendance status (e.g., Medical OD / Late entry)",
            }
        ),
    )

    class Meta:
        model = AttendanceSession
        fields = ["topic_covered"]
        widgets = {
            "topic_covered": forms.TextInput(attrs={"class": "form-control"}),
        }


class HolidayForm(forms.ModelForm):
    class Meta:
        model = Holiday
        fields = ["date", "title", "description", "is_active"]
        widgets = {
            "date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "title": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. Republic Day / College Fest"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class AttendancePolicyForm(forms.ModelForm):
    class Meta:
        model = AttendancePolicy
        fields = [
            "certificate_deadline_days",
            "count_approved_medical_leave_as_attended",
            "route_exceptional_to_hod",
            "max_certificate_size_mb",
        ]
        widgets = {
            "certificate_deadline_days": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 30}),
            "count_approved_medical_leave_as_attended": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "route_exceptional_to_hod": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "max_certificate_size_mb": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 20}),
        }


class MedicalLeaveApplyForm(forms.Form):
    reason = forms.CharField(
        label="Reason for Medical Absence",
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 3, "placeholder": "Describe the medical reason for your absence..."}
        ),
    )
    certificate = forms.FileField(
        required=False,
        label="Medical Certificate (PDF, JPG, PNG)",
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".pdf,.jpg,.jpeg,.png"}),
        help_text="You can upload your certificate now or later before the deadline.",
    )

    def clean_certificate(self):
        cert = self.cleaned_data.get("certificate")
        if cert:
            policy = AttendancePolicy.get_solo()
            validate_certificate_file(cert, max_size_mb=policy.max_certificate_size_mb)
        return cert


class MedicalLeaveCertificateForm(forms.Form):
    certificate = forms.FileField(
        required=True,
        label="Upload Medical Certificate (PDF, JPG, PNG)",
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".pdf,.jpg,.jpeg,.png"}),
    )

    def clean_certificate(self):
        cert = self.cleaned_data.get("certificate")
        policy = AttendancePolicy.get_solo()
        validate_certificate_file(cert, max_size_mb=policy.max_certificate_size_mb)
        return cert
