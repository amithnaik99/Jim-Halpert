"""Forms for Course, CourseModule, ModuleResource, ModuleQuestion, and Mock Checkout."""

from django import forms

from academics.models import Programme, Subject
from accounts.models import TeacherProfile

from .models import Course, CourseModule, CoursePaymentMethod, ModuleQuestion, ModuleResource


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = [
            "code",
            "title",
            "short_description",
            "description",
            "learning_objectives",
            "category",
            "level",
            "price",
            "subject",
            "programme",
            "semester_number",
            "instructor",
            "duration_hours",
            "max_seats",
            "is_published",
        ]
        widgets = {
            "code": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. CF-DSA-101"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "short_description": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "learning_objectives": forms.Textarea(
                attrs={"class": "form-control", "rows": 4, "placeholder": "One learning objective per line"}
            ),
            "category": forms.Select(attrs={"class": "form-select"}),
            "level": forms.Select(attrs={"class": "form-select"}),
            "price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "subject": forms.Select(attrs={"class": "form-select"}),
            "programme": forms.Select(attrs={"class": "form-select"}),
            "semester_number": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 10}),
            "instructor": forms.Select(attrs={"class": "form-select"}),
            "duration_hours": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "max_seats": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "is_published": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, teacher=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].queryset = Subject.objects.filter(is_active=True).select_related("programme", "semester")
        self.fields["programme"].queryset = Programme.objects.filter(is_active=True)
        self.fields["instructor"].queryset = TeacherProfile.objects.filter(is_active=True)
        if teacher is not None:
            from attendance.services import teacher_assigned_subjects

            self.fields["subject"].queryset = teacher_assigned_subjects(teacher)
            self.fields["instructor"].initial = teacher
            self.fields["instructor"].widget = forms.HiddenInput()
            # Only admins set/change course pricing
            self.fields["price"].disabled = True


class CourseModuleForm(forms.ModelForm):
    class Meta:
        model = CourseModule
        fields = [
            "order",
            "title",
            "description",
            "material_content",
            "estimated_minutes",
            "passing_percentage",
            "time_limit_minutes",
            "max_attempts",
            "questions_per_attempt",
            "is_published",
        ]
        widgets = {
            "order": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "material_content": forms.Textarea(
                attrs={"class": "form-control", "rows": 4, "placeholder": "Module lesson content and key concepts..."}
            ),
            "estimated_minutes": forms.NumberInput(attrs={"class": "form-control", "min": 5}),
            "passing_percentage": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 100}),
            "time_limit_minutes": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 180}),
            "max_attempts": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 20}),
            "questions_per_attempt": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 50}),
            "is_published": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class ModuleResourceForm(forms.ModelForm):
    class Meta:
        model = ModuleResource
        fields = ["title", "resource_type", "url", "file"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "resource_type": forms.Select(attrs={"class": "form-select"}),
            "url": forms.URLInput(attrs={"class": "form-control", "placeholder": "https://..."}),
            "file": forms.ClearableFileInput(attrs={"class": "form-control"}),
        }


class ModuleQuestionForm(forms.ModelForm):
    class Meta:
        model = ModuleQuestion
        fields = [
            "question_text",
            "option_a",
            "option_b",
            "option_c",
            "option_d",
            "correct_option",
            "explanation",
        ]
        widgets = {
            "question_text": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "option_a": forms.TextInput(attrs={"class": "form-control"}),
            "option_b": forms.TextInput(attrs={"class": "form-control"}),
            "option_c": forms.TextInput(attrs={"class": "form-control"}),
            "option_d": forms.TextInput(attrs={"class": "form-control"}),
            "correct_option": forms.Select(attrs={"class": "form-select"}),
            "explanation": forms.TextInput(attrs={"class": "form-control", "placeholder": "Optional explanation shown after submission"}),
        }


class SimulatedCheckoutForm(forms.Form):
    """Simulated checkout form (never collects real card/CVV/UPI credentials)."""

    payment_method = forms.ChoiceField(
        choices=CoursePaymentMethod.choices,
        initial=CoursePaymentMethod.UPI,
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
    )
    simulated_reference = forms.CharField(
        required=False,
        max_length=80,
        label="Simulated Payment Label (Demo Only)",
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "e.g. Demo UPI / Test Bank (do not enter real details)"}
        ),
    )


class CourseRefundRequestForm(forms.Form):
    """Student confirmation form for requesting a 7-day refund back to original payment source.

    Note: Deliberately provides NO fields for progress, bank account, or UPI ID — progress is
    calculated server-side and refunds strictly return to the original CoursePayment source.
    """

    reason = forms.CharField(
        required=False,
        max_length=500,
        label="Reason for Refund (Optional)",
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Optional feedback on why you are requesting a refund...",
            }
        ),
    )
    confirm_revoke = forms.BooleanField(
        required=True,
        label="I understand that requesting a refund will cancel my access to this course once the refund is successfully processed.",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
