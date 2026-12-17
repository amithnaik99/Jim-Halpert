"""Practice tests and student submissions.

Practice test marks are strictly separate from official university exam
results and are labelled as such throughout the UI.
"""

from django.db import models
from django.utils import timezone


class PracticeTest(models.Model):
    subject = models.ForeignKey("academics.Subject", on_delete=models.CASCADE, related_name="practice_tests")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    paper_file = models.FileField(upload_to="practice_tests/")
    max_marks = models.PositiveIntegerField(default=20)
    due_date = models.DateTimeField(null=True, blank=True)
    published_by = models.ForeignKey(
        "accounts.TeacherProfile", on_delete=models.SET_NULL, null=True, related_name="practice_tests"
    )
    created_at = models.DateTimeField(default=timezone.now)
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.subject.code})"


class SubmissionStatus(models.TextChoices):
    SUBMITTED = "submitted", "Submitted"
    UNDER_REVIEW = "under_review", "Under Review"
    REVIEWED = "reviewed", "Reviewed"


class TestSubmission(models.Model):
    practice_test = models.ForeignKey(PracticeTest, on_delete=models.CASCADE, related_name="submissions")
    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.CASCADE, related_name="test_submissions")
    answer_file = models.FileField(upload_to="test_submissions/")
    submitted_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=20, choices=SubmissionStatus.choices, default=SubmissionStatus.SUBMITTED)
    marks_awarded = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    feedback = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]
        unique_together = ("practice_test", "student")

    def __str__(self):
        return f"{self.student.usn} - {self.practice_test.title}"
