"""Forms for authentication and profile management."""

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

User = get_user_model()


class LoginForm(forms.Form):
    """Role-aware login. Role is used for UX only; credentials decide access."""

    ROLE_CHOICES = [
        ("student", "Student"),
        ("teacher", "Teacher"),
        ("admin", "Administrator"),
    ]
    username = forms.CharField(label="USN / Username", max_length=150)
    password = forms.CharField(label="Password", widget=forms.PasswordInput)
    role = forms.ChoiceField(choices=ROLE_CHOICES, required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class ForcePasswordChangeForm(forms.Form):
    """Mandatory first-login password change."""

    new_password1 = forms.CharField(
        label="New password", widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"})
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
    )

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("new_password1")
        p2 = cleaned.get("new_password2")
        if p1 and p2 and p1 != p2:
            self.add_error("new_password2", "The two passwords do not match.")
            return cleaned
        if p1:
            if p1 == settings.DEFAULT_STUDENT_PASSWORD:
                self.add_error("new_password1", "You cannot reuse the default password.")
            try:
                validate_password(p1, self.user)
            except forms.ValidationError as exc:
                self.add_error("new_password1", exc)
        return cleaned

    def save(self):
        password = self.cleaned_data["new_password1"]
        self.user.set_password(password)
        self.user.must_change_password = False
        self.user.save(update_fields=["password", "must_change_password"])
        return self.user


class ProfilePasswordChangeForm(forms.Form):
    """Optional later password change from the profile page."""

    current_password = forms.CharField(
        label="Current password", widget=forms.PasswordInput(attrs={"class": "form-control"})
    )
    new_password1 = forms.CharField(
        label="New password", widget=forms.PasswordInput(attrs={"class": "form-control"})
    )
    new_password2 = forms.CharField(
        label="Confirm new password", widget=forms.PasswordInput(attrs={"class": "form-control"})
    )

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_current_password(self):
        value = self.cleaned_data["current_password"]
        if not self.user.check_password(value):
            raise forms.ValidationError("Your current password is incorrect.")
        return value

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("new_password1")
        p2 = cleaned.get("new_password2")
        if p1 and p2 and p1 != p2:
            self.add_error("new_password2", "The two passwords do not match.")
        if p1:
            try:
                validate_password(p1, self.user)
            except forms.ValidationError as exc:
                self.add_error("new_password1", exc)
        return cleaned

    def save(self):
        self.user.set_password(self.cleaned_data["new_password1"])
        self.user.save(update_fields=["password"])
        return self.user


class StudentContactForm(forms.ModelForm):
    """Lets a student maintain their own contact details and photo."""

    class Meta:
        from .models import StudentProfile

        model = StudentProfile
        fields = ["email", "phone", "profile_photo", "guardian_name", "guardian_contact"]
        widgets = {field: forms.TextInput(attrs={"class": "form-control"}) for field in
                   ["email", "phone", "guardian_name", "guardian_contact"]}


class TeacherContactForm(forms.ModelForm):
    class Meta:
        from .models import TeacherProfile

        model = TeacherProfile
        fields = ["email", "phone", "designation", "photo"]
        widgets = {field: forms.TextInput(attrs={"class": "form-control"}) for field in
                   ["email", "phone", "designation"]}


class FacultyCreateForm(forms.Form):
    """Administrator form to create a new Faculty user and TeacherProfile."""

    employee_id = forms.CharField(
        label="Employee ID / Username",
        max_length=30,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. T1002"}),
    )
    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Dr. Priya Menon"}),
    )
    designation = forms.CharField(
        max_length=120,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Associate Professor"}),
    )
    department = forms.ModelChoiceField(
        queryset=None,
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    email = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    password = forms.CharField(
        label="Initial Password",
        initial="CampusFlow@123",
        widget=forms.TextInput(attrs={"class": "form-control"}),
        help_text="Minimum 8 characters recommended.",
    )
    can_publish_notifications = forms.BooleanField(
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def __init__(self, *args, **kwargs):
        from academics.models import Department

        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = Department.objects.filter(is_active=True)

    def clean_employee_id(self):
        from .models import TeacherProfile

        emp_id = self.cleaned_data["employee_id"].strip().upper()
        if TeacherProfile.objects.filter(employee_id__iexact=emp_id).exists() or User.objects.filter(
            username__iexact=emp_id
        ).exists():
            raise forms.ValidationError(f"A user or faculty member with ID '{emp_id}' already exists.")
        return emp_id


class FacultyEditForm(forms.ModelForm):
    """Administrator form to update an existing TeacherProfile."""

    class Meta:
        from .models import TeacherProfile

        model = TeacherProfile
        fields = [
            "full_name",
            "designation",
            "department",
            "email",
            "phone",
            "can_publish_notifications",
            "is_active",
        ]
        widgets = {
            "full_name": forms.TextInput(attrs={"class": "form-control"}),
            "designation": forms.TextInput(attrs={"class": "form-control"}),
            "department": forms.Select(attrs={"class": "form-select"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "can_publish_notifications": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

