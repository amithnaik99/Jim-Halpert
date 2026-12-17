"""User, role and profile models for NHCE Digital Campus."""

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone

from .constants import Role


class User(AbstractUser):
    """Custom user with a role so RBAC can be enforced everywhere.

    Students log in with their USN as the username and a default password
    that must be changed on first login.
    """

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STUDENT)
    phone = models.CharField(max_length=20, blank=True)
    must_change_password = models.BooleanField(
        default=False,
        help_text="When true the user is forced to change their password before using the app.",
    )

    class Meta:
        ordering = ["username"]

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"

    # -- role helpers -----------------------------------------------------
    @property
    def is_student(self):
        return self.role == Role.STUDENT

    @property
    def is_teacher(self):
        return self.role == Role.TEACHER

    @property
    def is_admin_staff(self):
        return self.role == Role.ADMIN or self.is_superuser

    @property
    def display_name(self):
        if self.is_student and hasattr(self, "student_profile"):
            return self.student_profile.full_name
        if self.is_teacher and hasattr(self, "teacher_profile"):
            return self.teacher_profile.full_name
        return self.get_full_name() or self.username


class StudentProfile(models.Model):
    """Academic record of a student. Populated mainly through CSV import."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="student_profile")
    usn = models.CharField("USN", max_length=30, unique=True, db_index=True)
    full_name = models.CharField(max_length=150)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    admission_number = models.CharField(max_length=40, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)

    programme = models.ForeignKey(
        "academics.Programme", on_delete=models.PROTECT, related_name="students", null=True
    )
    department = models.ForeignKey(
        "academics.Department", on_delete=models.PROTECT, related_name="students", null=True
    )
    branch = models.CharField(max_length=120, blank=True)
    academic_scheme = models.ForeignKey(
        "academics.AcademicScheme", on_delete=models.PROTECT, related_name="students", null=True
    )
    admission_batch = models.ForeignKey(
        "academics.AdmissionBatch", on_delete=models.PROTECT, related_name="students", null=True
    )
    academic_year = models.CharField(max_length=20, blank=True)
    semester = models.ForeignKey(
        "academics.Semester", on_delete=models.PROTECT, related_name="students", null=True
    )
    section = models.ForeignKey(
        "academics.Section", on_delete=models.PROTECT, related_name="students", null=True, blank=True
    )
    subjects = models.ManyToManyField(
        "academics.Subject", related_name="students", blank=True
    )

    guardian_name = models.CharField(max_length=150, blank=True)
    guardian_contact = models.CharField(max_length=20, blank=True)
    profile_photo = models.ImageField(upload_to="students/photos/", blank=True, null=True)

    # Stable, unguessable identifier embedded in the digital ID QR code.
    digital_id = models.CharField(max_length=40, unique=True, blank=True)

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["usn"]

    def __str__(self):
        return f"{self.usn} - {self.full_name}"

    def save(self, *args, **kwargs):
        if not self.digital_id:
            import uuid

            self.digital_id = uuid.uuid4().hex[:20].upper()
        super().save(*args, **kwargs)

    @property
    def programme_label(self):
        return self.programme.name if self.programme else self.branch

    @property
    def fee_record_or_none(self):
        return getattr(self, "fee_record", None)


class TeacherProfile(models.Model):
    """Profile of a teaching staff member."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="teacher_profile")
    employee_id = models.CharField(max_length=30, unique=True, db_index=True)
    full_name = models.CharField(max_length=150)
    designation = models.CharField(max_length=120, blank=True)
    department = models.ForeignKey(
        "academics.Department", on_delete=models.SET_NULL, related_name="teachers", null=True, blank=True
    )
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    photo = models.ImageField(upload_to="teachers/photos/", blank=True, null=True)
    can_publish_notifications = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return f"{self.full_name} ({self.employee_id})"
