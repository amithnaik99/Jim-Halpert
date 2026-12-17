"""Hostel management: buildings, rooms, applications and complaints."""

from django.db import models
from django.utils import timezone


class HostelType(models.TextChoices):
    BOYS = "boys", "Boys"
    GIRLS = "girls", "Girls"
    COED = "coed", "Co-ed / Staff"


class HostelBuilding(models.Model):
    name = models.CharField(max_length=120, unique=True)
    hostel_type = models.CharField(max_length=10, choices=HostelType.choices, default=HostelType.BOYS)
    description = models.TextField(blank=True)
    facilities = models.TextField(blank=True)
    rules = models.TextField(blank=True)
    mess_timings = models.CharField(max_length=255, blank=True)
    mess_charges = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    warden_name = models.CharField(max_length=120, blank=True)
    warden_contact = models.CharField(max_length=40, blank=True)
    photo = models.ImageField(upload_to="hostel/buildings/", blank=True, null=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class RoomType(models.TextChoices):
    SINGLE = "single", "Single Occupancy"
    DOUBLE = "double", "Double Sharing"
    TRIPLE = "triple", "Triple Sharing"
    DORMITORY = "dormitory", "Dormitory"


class HostelRoom(models.Model):
    building = models.ForeignKey(HostelBuilding, on_delete=models.CASCADE, related_name="rooms")
    room_number = models.CharField(max_length=20)
    room_type = models.CharField(max_length=20, choices=RoomType.choices, default=RoomType.DOUBLE)
    total_beds = models.PositiveSmallIntegerField(default=2)
    occupied_beds = models.PositiveSmallIntegerField(default=0)
    rent_per_year = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    photo = models.ImageField(upload_to="hostel/rooms/", blank=True, null=True)
    is_available = models.BooleanField(default=True)

    class Meta:
        ordering = ["building", "room_number"]
        unique_together = ("building", "room_number")

    def __str__(self):
        return f"{self.building.name} - {self.room_number}"

    @property
    def beds_available(self):
        return max(self.total_beds - self.occupied_beds, 0)


class ApplicationStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class HostelApplication(models.Model):
    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.CASCADE, related_name="hostel_applications")
    room = models.ForeignKey(HostelRoom, on_delete=models.PROTECT, related_name="applications")
    status = models.CharField(max_length=20, choices=ApplicationStatus.choices, default=ApplicationStatus.PENDING)
    remarks = models.TextField(blank=True)
    requested_at = models.DateTimeField(default=timezone.now)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        "accounts.TeacherProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="hostel_decisions"
    )

    class Meta:
        ordering = ["-requested_at"]

    def __str__(self):
        return f"{self.student.usn} -> {self.room} ({self.status})"


class ComplaintStatus(models.TextChoices):
    OPEN = "open", "Open"
    IN_PROGRESS = "in_progress", "In Progress"
    RESOLVED = "resolved", "Resolved"


class HostelComplaint(models.Model):
    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.CASCADE, related_name="hostel_complaints")
    building = models.ForeignKey(HostelBuilding, on_delete=models.SET_NULL, null=True, blank=True, related_name="complaints")
    subject = models.CharField(max_length=200)
    description = models.TextField()
    status = models.CharField(max_length=20, choices=ComplaintStatus.choices, default=ComplaintStatus.OPEN)
    created_at = models.DateTimeField(default=timezone.now)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.subject} ({self.student.usn})"
