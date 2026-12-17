"""Institution configuration and general-inquiry / get-help content."""

from django.db import models


class InstitutionConfig(models.Model):
    """Singleton row holding administrator-editable branding for NHCE."""

    name = models.CharField(max_length=200, default="NEW HORIZON COLLEGE OF ENGINEERING")
    short_name = models.CharField(max_length=40, default="NHCE")
    app_name = models.CharField(max_length=120, default="NHCE DIGITAL CAMPUS")
    tagline = models.CharField(
        max_length=255,
        default="Autonomous Engineering College affiliated to Visvesvaraya Technological University (VTU)",
    )
    address = models.CharField(max_length=255, default="Bellandur Main Road, Bengaluru, Karnataka, India")
    logo = models.ImageField(upload_to="branding/", blank=True, null=True)
    anonymous_complaint_url = models.URLField(
        blank=True,
        help_text="External anonymous complaint form URL. Leave blank to fall back to the configured default.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Institution configuration"
        verbose_name_plural = "Institution configuration"

    def __str__(self):
        return self.name

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class GeneralInquiry(models.Model):
    """Get Help / student support office details, editable by administrators."""

    office_name = models.CharField(max_length=150, default="General Inquiry & Student Support")
    contact_number = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)
    office_location = models.CharField(max_length=200, blank=True)
    working_hours = models.CharField(max_length=150, blank=True)
    support_information = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "General inquiry office"
        verbose_name_plural = "General inquiry office"

    def __str__(self):
        return self.office_name

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
