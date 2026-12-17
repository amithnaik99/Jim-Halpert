"""Campus location model with per-location QR token for public navigation."""

import uuid

from django.db import models


class LocationCategory(models.TextChoices):
    MAIN_ENTRANCE = "main_entrance", "Main Entrance"
    ADMIN_BLOCK = "administrative_block", "Administrative Block"
    PRINCIPAL_OFFICE = "principal_office", "Principal's Office"
    GENERAL_INQUIRY = "general_inquiry", "General Inquiry"
    ACADEMIC_BLOCK = "academic_block", "Academic Block"
    CLASSROOM = "classroom", "Classroom"
    COMPUTER_LAB = "computer_lab", "Computer Laboratory"
    LIBRARY = "library", "Library"
    SEMINAR_HALL = "seminar_hall", "Seminar Hall"
    STAFF_ROOM = "staff_room", "Staff Room"
    CANTEEN = "canteen", "Canteen"
    HOSTEL = "hostel", "Hostel"
    PARKING = "parking", "Parking"
    WASHROOM = "washroom", "Washroom"
    OTHER = "other", "Other"


class CampusLocation(models.Model):
    """A configurable campus directory entry.

    These are administrator-maintained entries, not verified physical building
    names or GPS coordinates. Directions are free text provided by staff.
    """

    name = models.CharField(max_length=150)
    category = models.CharField(max_length=30, choices=LocationCategory.choices, default=LocationCategory.OTHER)
    description = models.TextField(blank=True)
    building = models.CharField(max_length=120, blank=True)
    floor = models.CharField(max_length=40, blank=True)
    room_number = models.CharField(max_length=40, blank=True)
    directions = models.TextField(blank=True, help_text="Plain-language directions written by the administrator.")
    contact = models.CharField(max_length=120, blank=True)
    photo = models.ImageField(upload_to="campus/locations/", blank=True, null=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    qr_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["category", "display_order", "name"]

    def __str__(self):
        return f"{self.name} ({self.get_category_display()})"

    @property
    def google_maps_link(self):
        if self.latitude is None or self.longitude is None:
            return ""
        return f"https://www.google.com/maps?q={self.latitude},{self.longitude}"
