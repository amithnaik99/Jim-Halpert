"""Student document tracking (admission, scholarship, exam, certificates)."""

from django.db import models
from django.utils import timezone


class DocumentType(models.Model):
    name = models.CharField(max_length=120, unique=True)
    description = models.CharField(max_length=255, blank=True)
    is_required = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class DocumentStatus(models.TextChoices):
    RECEIVED = "received", "Received"
    UNDER_REVIEW = "under_review", "Under Review"
    APPROVED = "approved", "Approved"
    NEEDS_CORRECTION = "needs_correction", "Needs Correction"


class DocumentSubmission(models.Model):
    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.CASCADE, related_name="documents")
    document_type = models.ForeignKey(DocumentType, on_delete=models.PROTECT, related_name="submissions")
    title = models.CharField(max_length=200, blank=True)
    file = models.FileField(upload_to="documents/")
    status = models.CharField(max_length=20, choices=DocumentStatus.choices, default=DocumentStatus.RECEIVED)
    remarks = models.TextField(blank=True, help_text="Reviewer remarks, especially for corrections.")
    uploaded_at = models.DateTimeField(default=timezone.now)
    reviewed_by = models.ForeignKey(
        "accounts.TeacherProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="reviewed_documents"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"{self.student.usn} - {self.document_type.name}"

    def save(self, *args, **kwargs):
        if self.status != DocumentStatus.RECEIVED and not self.reviewed_at:
            self.reviewed_at = timezone.now()
        super().save(*args, **kwargs)
