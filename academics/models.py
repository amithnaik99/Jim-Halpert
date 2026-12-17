"""Academic structure models: departments, programmes, schemes, batches,
semesters, sections, subjects and teaching assignments.

The catalogue is intentionally data-driven so administrators can configure
NHCE programmes, schemes and curriculum without touching source code.
"""

from django.db import models
from django.utils import timezone


class ProgrammeLevel(models.TextChoices):
    UG = "UG", "Undergraduate"
    PG = "PG", "Postgraduate"


class SubjectType(models.TextChoices):
    THEORY = "theory", "Theory"
    LAB = "lab", "Laboratory"
    PROJECT = "project", "Project Work"
    ELECTIVE = "elective", "Elective"
    OPEN_ELECTIVE = "open_elective", "Open Elective"
    FOUNDATION = "foundation", "Foundation Course"
    MANDATORY = "mandatory", "Mandatory Course"
    INTERNSHIP = "internship", "Internship"


class Department(models.Model):
    name = models.CharField(max_length=150, unique=True)
    code = models.CharField(max_length=20, unique=True)
    hod = models.ForeignKey(
        "accounts.TeacherProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="headed_departments"
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"


class Programme(models.Model):
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=30, unique=True)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="programmes")
    level = models.CharField(max_length=5, choices=ProgrammeLevel.choices, default=ProgrammeLevel.UG)
    duration_years = models.PositiveSmallIntegerField(default=4)
    total_semesters = models.PositiveSmallIntegerField(default=8)
    description = models.TextField(blank=True)
    is_offered_current_year = models.BooleanField(
        default=True,
        help_text="Verified as offered for the current admission year. Disable historical programmes.",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["level", "name"]

    def __str__(self):
        return f"{self.name} ({self.code})"


class AcademicScheme(models.Model):
    """A regulation / scheme such as the VTU 2022 scheme."""

    name = models.CharField(max_length=120, unique=True)
    regulation_code = models.CharField(max_length=40, blank=True)
    effective_from_year = models.PositiveIntegerField(null=True, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-effective_from_year", "name"]

    def __str__(self):
        return self.name


class AdmissionBatch(models.Model):
    """An admission batch, e.g. 2023-2027, tied to the scheme it follows."""

    name = models.CharField(max_length=60, unique=True)
    admission_year = models.PositiveIntegerField()
    scheme = models.ForeignKey(AcademicScheme, on_delete=models.PROTECT, related_name="batches")
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-admission_year", "name"]

    def __str__(self):
        return self.name


class Semester(models.Model):
    programme = models.ForeignKey(Programme, on_delete=models.CASCADE, related_name="semesters")
    number = models.PositiveSmallIntegerField()
    label = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["programme", "number"]
        unique_together = ("programme", "number")

    def __str__(self):
        return self.label or f"Semester {self.number}"


class Section(models.Model):
    programme = models.ForeignKey(Programme, on_delete=models.CASCADE, related_name="sections")
    semester = models.ForeignKey(Semester, on_delete=models.CASCADE, related_name="sections")
    name = models.CharField(max_length=10, help_text="Section label, e.g. A, B, C")

    class Meta:
        ordering = ["programme", "semester__number", "name"]
        unique_together = ("programme", "semester", "name")

    def __str__(self):
        return f"{self.programme.code} - Sem {self.semester.number} - {self.name}"


class Subject(models.Model):
    """Curriculum subject, scoped to a programme + scheme + batch + semester."""

    code = models.CharField(max_length=40, db_index=True)
    name = models.CharField(max_length=200)
    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="subjects")
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="subjects")
    scheme = models.ForeignKey(AcademicScheme, on_delete=models.PROTECT, related_name="subjects")
    batch = models.ForeignKey(
        AdmissionBatch,
        on_delete=models.PROTECT,
        related_name="subjects",
        null=True,
        blank=True,
        help_text="Optional: leave blank for scheme-wide subjects shared by all batches.",
    )
    semester = models.ForeignKey(Semester, on_delete=models.PROTECT, related_name="subjects")
    credits = models.PositiveSmallIntegerField(default=3)
    planned_classes = models.PositiveSmallIntegerField(
        default=45,
        help_text="Expected total sessions in the semester (used for 75% attendance recovery checks).",
    )
    subject_type = models.CharField(max_length=20, choices=SubjectType.choices, default=SubjectType.THEORY)
    assigned_teacher = models.ForeignKey(
        "accounts.TeacherProfile",
        on_delete=models.SET_NULL,
        related_name="subjects",
        null=True,
        blank=True,
    )
    syllabus_file = models.FileField(upload_to="curriculum/syllabus/", blank=True, null=True)
    is_foundation_common = models.BooleanField(
        default=False, help_text="Common foundation subject shared across programmes in first year."
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["programme", "semester__number", "code"]
        # A subject code must be unique inside a programme + scheme + batch scope.
        constraints = [
            models.UniqueConstraint(
                fields=["code", "programme", "scheme", "batch"],
                name="unique_subject_code_per_scope",
            )
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"

    @property
    def display_teacher(self):
        return self.assigned_teacher.full_name if self.assigned_teacher else "Not assigned"


class TeachingAssignment(models.Model):
    """Explicit mapping of a teacher to a subject for a section."""

    teacher = models.ForeignKey("accounts.TeacherProfile", on_delete=models.CASCADE, related_name="assignments")
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="assignments")
    section = models.ForeignKey(Section, on_delete=models.SET_NULL, null=True, blank=True, related_name="assignments")
    academic_year = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["subject__code"]
        unique_together = ("teacher", "subject", "section", "academic_year")

    def __str__(self):
        return f"{self.teacher.full_name} -> {self.subject.code}"
