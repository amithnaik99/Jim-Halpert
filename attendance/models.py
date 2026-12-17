"""Timetable, Attendance, 48-Hour Locking, Audit History, Holidays, and Medical Leave models."""

import uuid
from datetime import datetime, time, timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


def get_private_medical_storage():
    """Private filesystem storage outside MEDIA_ROOT (never served publicly)."""
    location = getattr(settings, "PRIVATE_MEDIA_ROOT", Path(settings.BASE_DIR) / "private_media")
    return FileSystemStorage(location=str(location))


def medical_certificate_upload_path(instance, filename):
    """Generate an unguessable storage path for uploaded medical certificates."""
    ext = Path(filename).suffix.lower()
    return f"medical_certificates/{instance.student_id}/{uuid.uuid4().hex}{ext}"


class DayOfWeek(models.IntegerChoices):
    MONDAY = 0, "Monday"
    TUESDAY = 1, "Tuesday"
    WEDNESDAY = 2, "Wednesday"
    THURSDAY = 3, "Thursday"
    FRIDAY = 4, "Friday"
    SATURDAY = 5, "Saturday"


class AttendanceStatus(models.TextChoices):
    PRESENT = "present", "Present"
    ABSENT = "absent", "Absent"
    ON_DUTY = "on_duty", "On Duty"
    MEDICAL_LEAVE = "medical_leave", "Medical Leave"


class MedicalLeaveStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    UNDER_REVIEW = "under_review", "Under Review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    EXPIRED = "expired", "Expired"


class MedicalLeaveAuditAction(models.TextChoices):
    SUBMITTED = "submitted", "Initial Leave Request"
    CERTIFICATE_UPLOADED = "certificate_uploaded", "Certificate Uploaded"
    CERTIFICATE_REPLACED = "certificate_replaced", "Certificate Replaced"
    APPROVED = "approved", "Faculty / HOD Approval"
    REJECTED = "rejected", "Faculty / HOD Rejection"
    EXPIRED = "expired", "Certificate Deadline Expired"
    ATTENDANCE_UPDATED = "attendance_updated", "Attendance Status Change"


class TimetableSlot(models.Model):
    """Scheduled class session for a programme, semester and section.

    Enforces conflict-free scheduling across faculty, classrooms, and student sections.
    """

    programme = models.ForeignKey("academics.Programme", on_delete=models.CASCADE, related_name="timetable_slots")
    semester = models.ForeignKey("academics.Semester", on_delete=models.CASCADE, related_name="timetable_slots")
    section = models.ForeignKey("academics.Section", on_delete=models.CASCADE, related_name="timetable_slots")
    subject = models.ForeignKey("academics.Subject", on_delete=models.CASCADE, related_name="timetable_slots")
    teacher = models.ForeignKey(
        "accounts.TeacherProfile", on_delete=models.CASCADE, related_name="timetable_slots"
    )
    classroom = models.CharField(max_length=60, help_text="e.g. Block A - 301 or CS Lab 1")
    day_of_week = models.PositiveSmallIntegerField(choices=DayOfWeek.choices)
    effective_date = models.DateField(
        null=True,
        blank=True,
        help_text="Optional specific date for special/makeup classes; leave blank for weekly recurring schedule.",
    )
    start_time = models.TimeField()
    end_time = models.TimeField()
    academic_year = models.CharField(max_length=20, default="2025-26")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["day_of_week", "start_time", "section__name"]

    def __str__(self):
        return (
            f"{self.get_day_of_week_display()} {self.start_time:%H:%M}-{self.end_time:%H:%M} | "
            f"{self.subject.code} ({self.section})"
        )

    @property
    def time_range_label(self):
        return f"{self.start_time:%I:%M %p} - {self.end_time:%I:%M %p}"

    @property
    def session_label_default(self):
        return f"{self.start_time:%H:%M}-{self.end_time:%H:%M}"

    def clean(self):
        errors = {}
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            errors["end_time"] = "End time must be after start time."

        if self.semester_id and self.programme_id and self.semester.programme_id != self.programme_id:
            errors["semester"] = "Selected semester does not belong to the chosen programme."

        if self.section_id and self.semester_id and self.section.semester_id != self.semester_id:
            errors["section"] = "Selected section does not belong to the chosen semester."

        if self.subject_id and self.programme_id and self.subject.programme_id != self.programme_id:
            errors["subject"] = "Selected subject does not belong to the chosen programme."

        if self.subject_id and self.semester_id and self.subject.semester_id != self.semester_id:
            errors["subject"] = "Selected subject does not belong to the chosen semester."

        if self.classroom:
            self.classroom = self.classroom.strip()

        if errors:
            raise ValidationError(errors)

        if not self.is_active or self.day_of_week is None or not self.start_time or not self.end_time:
            return

        # Overlapping time slots on the same day of week
        same_day = TimetableSlot.objects.filter(
            is_active=True,
            day_of_week=self.day_of_week,
            start_time__lt=self.end_time,
            end_time__gt=self.start_time,
        ).exclude(pk=self.pk)

        if self.effective_date:
            same_day = same_day.filter(
                models.Q(effective_date__isnull=True) | models.Q(effective_date=self.effective_date)
            )

        # 1. Faculty conflict check
        if self.teacher_id:
            faculty_conflict = same_day.filter(teacher_id=self.teacher_id).select_related("subject", "section").first()
            if faculty_conflict:
                raise ValidationError(
                    f"Faculty conflict: {self.teacher.full_name} is already scheduled for "
                    f"{faculty_conflict.subject.code} ({faculty_conflict.section}) from "
                    f"{faculty_conflict.start_time:%H:%M} to {faculty_conflict.end_time:%H:%M}."
                )

        # 2. Classroom conflict check
        if self.classroom:
            room_conflict = (
                same_day.filter(classroom__iexact=self.classroom).select_related("subject", "section").first()
            )
            if room_conflict:
                raise ValidationError(
                    f"Classroom conflict: '{self.classroom}' is already booked by "
                    f"{room_conflict.subject.code} ({room_conflict.section}) from "
                    f"{room_conflict.start_time:%H:%M} to {room_conflict.end_time:%H:%M}."
                )

        # 3. Section conflict check
        if self.section_id:
            section_conflict = same_day.filter(section_id=self.section_id).select_related("subject").first()
            if section_conflict:
                raise ValidationError(
                    f"Section conflict: {self.section} already has {section_conflict.subject.code} "
                    f"from {section_conflict.start_time:%H:%M} to {section_conflict.end_time:%H:%M}."
                )


class AttendanceSession(models.Model):
    """A single conducted class session for which attendance was recorded."""

    subject = models.ForeignKey("academics.Subject", on_delete=models.CASCADE, related_name="attendance_sessions")
    section = models.ForeignKey("academics.Section", on_delete=models.CASCADE, related_name="attendance_sessions")
    timetable_slot = models.ForeignKey(
        TimetableSlot, on_delete=models.SET_NULL, null=True, blank=True, related_name="attendance_sessions"
    )
    teacher = models.ForeignKey(
        "accounts.TeacherProfile", on_delete=models.SET_NULL, null=True, related_name="attendance_sessions"
    )
    date = models.DateField(default=timezone.localdate, db_index=True)
    session_label = models.CharField(
        max_length=40,
        default="Session 1",
        help_text="Period or time slot identifier (e.g. 09:00-10:00 or Session 1).",
    )
    topic_covered = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["subject", "section", "date", "session_label"],
                name="unique_attendance_session_per_slot",
            )
        ]

    def __str__(self):
        return f"{self.subject.code} · {self.section.name} · {self.date} ({self.session_label})"

    @property
    def reference_datetime(self):
        """Return timezone-aware start timestamp for enforcing the 48-hour edit lock.

        Uses the earlier of ``created_at`` and the scheduled class start time on ``date``
        so neither backdated sessions nor aged records can bypass the 48-hour window.
        """
        slot_time = self.timetable_slot.start_time if self.timetable_slot_id else time(9, 0)
        tz = timezone.get_current_timezone()
        class_dt = timezone.make_aware(datetime.combine(self.date, slot_time), tz)
        if self.created_at:
            created = self.created_at
            if timezone.is_naive(created):
                created = timezone.make_aware(created, tz)
            return min(created, class_dt)
        return class_dt

    @property
    def lock_deadline(self):
        """Exact timestamp after which this session becomes permanently locked."""
        return self.reference_datetime + timedelta(hours=48)

    @property
    def is_locked(self):
        """True once 48 hours have elapsed since the original class session."""
        return timezone.now() >= self.lock_deadline

    @property
    def hours_until_lock(self):
        """Remaining editable hours (0.0 once locked)."""
        remaining = (self.lock_deadline - timezone.now()).total_seconds()
        return max(0.0, round(remaining / 3600, 1))

    def clean(self):
        if self.session_label:
            self.session_label = self.session_label.strip()
        if self.section_id and self.subject_id:
            if self.section.programme_id != self.subject.programme_id or self.section.semester_id != self.subject.semester_id:
                raise ValidationError("Selected section does not match the subject's programme and semester.")


class AttendanceRecord(models.Model):
    """Per-student attendance entry within an AttendanceSession."""

    session = models.ForeignKey(AttendanceSession, on_delete=models.CASCADE, related_name="records")
    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.CASCADE, related_name="attendance_records")
    status = models.CharField(max_length=15, choices=AttendanceStatus.choices, default=AttendanceStatus.PRESENT)
    remarks = models.CharField(max_length=150, blank=True)
    marked_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["student__usn"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "student"],
                name="unique_student_per_attendance_session",
            )
        ]

    def __str__(self):
        return f"{self.student.usn} - {self.get_status_display()}"

    @property
    def is_counted_present(self):
        return self.status in (AttendanceStatus.PRESENT, AttendanceStatus.ON_DUTY)


class AttendanceAuditLog(models.Model):
    """Immutable audit log recording initial marking and every attendance modification."""

    session = models.ForeignKey(AttendanceSession, on_delete=models.CASCADE, related_name="audit_logs")
    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.CASCADE, related_name="attendance_audits")
    subject = models.ForeignKey("academics.Subject", on_delete=models.CASCADE, related_name="attendance_audits")
    session_date = models.DateField(db_index=True)

    # Snapshot fields preserve exact identity at the time of change
    student_name = models.CharField(max_length=150)
    student_usn = models.CharField(max_length=30)

    previous_status = models.CharField(max_length=20)
    new_status = models.CharField(max_length=20)

    changed_by_teacher = models.ForeignKey(
        "accounts.TeacherProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="attendance_audits"
    )
    changed_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="attendance_audits"
    )
    changed_by_name = models.CharField(max_length=150)
    changed_by_id_code = models.CharField(max_length=50)

    changed_at = models.DateTimeField(default=timezone.now, db_index=True)
    reason = models.CharField(max_length=255)

    class Meta:
        ordering = ["-changed_at", "-id"]

    def __str__(self):
        return f"{self.student_usn} | {self.subject.code} | {self.previous_status} -> {self.new_status}"

    @property
    def previous_status_label(self):
        if self.previous_status == "not_marked":
            return "Initial Marking"
        return dict(AttendanceStatus.choices).get(self.previous_status, self.previous_status)

    @property
    def new_status_label(self):
        return dict(AttendanceStatus.choices).get(self.new_status, self.new_status)


class Holiday(models.Model):
    """Academic holiday dates shown on the student calendar and excluded from conducted classes."""

    date = models.DateField(unique=True, db_index=True)
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.date} - {self.title}"


class AttendancePolicy(models.Model):
    """Singleton institutional policy governing medical leave deadlines and attendance math."""

    certificate_deadline_days = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(30)],
        help_text="Number of days from the absence/request within which a medical certificate must be submitted.",
    )
    count_approved_medical_leave_as_attended = models.BooleanField(
        default=False,
        help_text=(
            "When unchecked (default), approved medical leave is recorded separately and does NOT "
            "automatically count as physically attended classes."
        ),
    )
    route_exceptional_to_hod = models.BooleanField(
        default=True,
        help_text=(
            "Route exceptional medical leave requests (including sessions past the 48-hour faculty lock) to the HOD."
        ),
    )
    max_certificate_size_mb = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(20)],
        help_text="Maximum allowed medical certificate upload size in MB.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Attendance & Medical Leave Policy"
        verbose_name_plural = "Attendance & Medical Leave Policy"

    def __str__(self):
        return f"Attendance Policy (Deadline: {self.certificate_deadline_days}d)"

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class MedicalLeaveRequest(models.Model):
    """Student medical leave request tied directly to an absent AttendanceRecord."""

    student = models.ForeignKey(
        "accounts.StudentProfile", on_delete=models.CASCADE, related_name="medical_leave_requests"
    )
    attendance_record = models.ForeignKey(
        AttendanceRecord, on_delete=models.CASCADE, related_name="medical_leave_requests"
    )
    subject = models.ForeignKey(
        "academics.Subject", on_delete=models.CASCADE, related_name="medical_leave_requests"
    )
    leave_date = models.DateField(db_index=True)
    reason = models.TextField()

    certificate = models.FileField(
        storage=get_private_medical_storage,
        upload_to=medical_certificate_upload_path,
        blank=True,
        null=True,
    )
    certificate_original_name = models.CharField(max_length=255, blank=True)
    certificate_uploaded_at = models.DateTimeField(null=True, blank=True)
    certificate_deadline = models.DateTimeField()

    status = models.CharField(
        max_length=20, choices=MedicalLeaveStatus.choices, default=MedicalLeaveStatus.PENDING, db_index=True
    )
    is_exceptional_hod = models.BooleanField(
        default=False,
        help_text="Routed to Department HOD (e.g. session older than 48h or flagged exceptional).",
    )

    reviewed_by = models.ForeignKey(
        "accounts.TeacherProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="reviewed_medical_leaves"
    )
    reviewed_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviewed_medical_leaves"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.student.usn} | {self.subject.code} | {self.leave_date} ({self.get_status_display()})"

    @property
    def has_certificate(self):
        return bool(self.certificate and self.certificate.name)

    @property
    def is_deadline_passed(self):
        return timezone.now() > self.certificate_deadline

    @property
    def can_upload_certificate(self):
        return (
            self.status in (MedicalLeaveStatus.PENDING, MedicalLeaveStatus.UNDER_REVIEW)
            and not self.is_deadline_passed
        )

    @property
    def requires_hod_approval(self):
        return self.is_exceptional_hod or self.attendance_record.session.is_locked


class MedicalLeaveAuditLog(models.Model):
    """Immutable audit trail for every medical leave request, certificate upload, and decision."""

    leave_request = models.ForeignKey(
        MedicalLeaveRequest, on_delete=models.CASCADE, related_name="audit_logs"
    )
    action = models.CharField(max_length=30, choices=MedicalLeaveAuditAction.choices)
    previous_status = models.CharField(max_length=30, blank=True)
    new_status = models.CharField(max_length=30, blank=True)
    actor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="medical_leave_audits"
    )
    actor_name = models.CharField(max_length=150)
    actor_role = models.CharField(max_length=40)
    details = models.CharField(max_length=255, blank=True)
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-timestamp", "-id"]

    def __str__(self):
        return f"ML#{self.leave_request_id} · {self.get_action_display()} by {self.actor_name}"
