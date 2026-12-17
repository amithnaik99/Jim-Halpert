"""Study materials and recorded classes."""

from django.db import models
from django.utils import timezone


class MaterialType(models.TextChoices):
    NOTES = "notes", "PDF Notes"
    SYLLABUS = "syllabus", "Syllabus"
    ASSIGNMENT = "assignment", "Assignment"
    QUESTION_PAPER = "question_paper", "Question Paper"
    OTHER = "other", "Other Learning Material"


class StudyMaterial(models.Model):
    subject = models.ForeignKey("academics.Subject", on_delete=models.CASCADE, related_name="materials")
    title = models.CharField(max_length=200)
    material_type = models.CharField(max_length=20, choices=MaterialType.choices, default=MaterialType.NOTES)
    description = models.TextField(blank=True)
    file = models.FileField(upload_to="materials/")
    uploaded_by = models.ForeignKey(
        "accounts.TeacherProfile", on_delete=models.SET_NULL, null=True, related_name="materials"
    )
    uploaded_at = models.DateTimeField(default=timezone.now)
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"{self.title} ({self.subject.code})"


class RecordedClass(models.Model):
    subject = models.ForeignKey("academics.Subject", on_delete=models.CASCADE, related_name="recorded_classes")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    video_file = models.FileField(upload_to="recorded_classes/", blank=True, null=True)
    video_url = models.URLField(blank=True, help_text="External recording link if not uploading a file.")
    recorded_on = models.DateField(null=True, blank=True)
    uploaded_by = models.ForeignKey(
        "accounts.TeacherProfile", on_delete=models.SET_NULL, null=True, related_name="recorded_classes"
    )
    uploaded_at = models.DateTimeField(default=timezone.now)
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"{self.title} ({self.subject.code})"

    @property
    def has_source(self):
        return bool(self.video_file or self.video_url)


class SavedMaterial(models.Model):
    """Lets a student bookmark a study material for later."""

    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.CASCADE, related_name="saved_materials")
    material = models.ForeignKey(StudyMaterial, on_delete=models.CASCADE, related_name="saved_by")
    saved_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ("student", "material")
        ordering = ["-saved_at"]
