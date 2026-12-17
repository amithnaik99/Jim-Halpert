"""Notification / announcement models with targeted audience filters."""

from django.conf import settings
from django.db import models
from django.utils import timezone


class NotificationCategory(models.TextChoices):
    EXAM = "exam", "Exam Notification"
    ASSIGNMENT = "assignment", "Assignment Reminder"
    COLLEGE = "college", "College Announcement"
    EVENT = "event", "Event Notification"
    DEADLINE = "deadline", "Deadline Reminder"
    EMERGENCY = "emergency", "Emergency Notice"


class NotificationAudience(models.TextChoices):
    ALL = "all", "Everyone"
    STUDENTS = "students", "Students"
    TEACHERS = "teachers", "Teachers"


class Notification(models.Model):
    """A published announcement, optionally targeted by academic filters.

    Blank filters mean "applies to that dimension entirely". This keeps the
    targeting logic simple while still supporting the combinations the spec
    requires (course / department / branch / semester / section).
    """

    title = models.CharField(max_length=200)
    message = models.TextField()
    category = models.CharField(max_length=20, choices=NotificationCategory.choices, default=NotificationCategory.COLLEGE)
    audience = models.CharField(max_length=20, choices=NotificationAudience.choices, default=NotificationAudience.ALL)

    programme = models.ForeignKey(
        "academics.Programme", on_delete=models.SET_NULL, null=True, blank=True, related_name="notifications"
    )
    department = models.ForeignKey(
        "academics.Department", on_delete=models.SET_NULL, null=True, blank=True, related_name="notifications"
    )
    semester = models.ForeignKey(
        "academics.Semester", on_delete=models.SET_NULL, null=True, blank=True, related_name="notifications"
    )
    section = models.ForeignKey(
        "academics.Section", on_delete=models.SET_NULL, null=True, blank=True, related_name="notifications"
    )
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="targeted_notifications",
        help_text="Optional single recipient (e.g. refund result alert).",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="notifications_created"
    )
    created_at = models.DateTimeField(default=timezone.now)
    is_published = models.BooleanField(default=True)
    is_emergency = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def matches_student(self, student):
        """True when this notification should be shown to the given student."""
        if not self.is_published:
            return False
        if self.audience == NotificationAudience.TEACHERS:
            return False
        if self.programme_id and student.programme_id != self.programme_id:
            return False
        if self.department_id and student.department_id != self.department_id:
            return False
        if self.semester_id and student.semester_id != self.semester_id:
            return False
        if self.section_id and student.section_id != self.section_id:
            return False
        if self.target_user_id and student.user_id != self.target_user_id:
            return False
        return True


class NotificationRead(models.Model):
    notification = models.ForeignKey(Notification, on_delete=models.CASCADE, related_name="reads")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_reads")
    read_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ("notification", "user")

    def __str__(self):
        return f"{self.user} read {self.notification_id}"
