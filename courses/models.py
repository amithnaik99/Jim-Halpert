"""Course Catalogue, Payments, Sequential Modules, Assessments, Automatic Completion & Milestones (PS 14A)."""

import json
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class CourseCategory(models.TextChoices):
    CORE_ACADEMIC = "core_academic", "Core Academic Companion"
    PROGRAMMING = "programming", "Programming & Software"
    AI_ML = "ai_ml", "AI, ML & Data Science"
    SYSTEMS = "systems", "Systems & Cloud"
    CAREER_SKILLS = "career_skills", "Aptitude & Interview Prep"
    CERTIFICATION = "certification", "Industry Certification"


class DifficultyLevel(models.TextChoices):
    BEGINNER = "beginner", "Beginner"
    INTERMEDIATE = "intermediate", "Intermediate"
    ADVANCED = "advanced", "Advanced"


class ResourceType(models.TextChoices):
    VIDEO = "video", "Video Lecture"
    PDF = "pdf", "Reading / PDF"
    SLIDES = "slides", "Presentation Slides"
    LAB = "lab", "Hands-on Lab / Code"
    LINK = "link", "External Reference"


class CoursePaymentMethod(models.TextChoices):
    UPI = "upi", "UPI"
    CARD = "card", "Debit / Credit Card"
    NETBANKING = "netbanking", "Net Banking"


class CoursePaymentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SUCCESS = "success", "Success"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"


class Course(models.Model):
    """Self-paced / supplementary course, optionally linked to an academic Subject."""

    code = models.CharField(max_length=30, unique=True, db_index=True)
    title = models.CharField(max_length=200)
    short_description = models.CharField(max_length=280)
    description = models.TextField()
    learning_objectives = models.TextField(
        help_text="Enter one learning objective per line.",
    )
    category = models.CharField(
        max_length=30, choices=CourseCategory.choices, default=CourseCategory.CORE_ACADEMIC
    )
    level = models.CharField(
        max_length=20, choices=DifficultyLevel.choices, default=DifficultyLevel.BEGINNER
    )
    price = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Course fee in INR (0.00 for free courses).",
    )
    instructor = models.ForeignKey(
        "accounts.TeacherProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="courses_taught",
    )
    subject = models.ForeignKey(
        "academics.Subject",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="courses",
        help_text="Link to an official academic subject where applicable.",
    )
    programme = models.ForeignKey(
        "academics.Programme",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="courses",
        help_text="Optional target programme for recommendations.",
    )
    semester_number = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Optional recommended semester number (e.g. 3).",
    )
    duration_hours = models.PositiveSmallIntegerField(default=12)
    max_seats = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Optional enrolment capacity. Leave blank for unlimited seats.",
    )
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return f"{self.code} - {self.title}"

    @property
    def is_paid(self):
        return self.price > Decimal("0.00")

    @property
    def price_display(self):
        return f"₹{self.price:,.2f}" if self.is_paid else "Free"

    @property
    def objective_list(self):
        return [line.strip(" -•\t") for line in (self.learning_objectives or "").splitlines() if line.strip()]

    @property
    def instructor_name(self):
        return self.instructor.full_name if self.instructor else "XYZ College Of Engineering Faculty"

    @property
    def enrolled_count(self):
        return self.enrolments.filter(is_active=True).count()

    @property
    def seats_remaining(self):
        if self.max_seats is None:
            return None
        return max(0, self.max_seats - self.enrolled_count)

    @property
    def is_available_for_enrolment(self):
        if not self.is_published:
            return False
        if self.max_seats is not None and self.enrolled_count >= self.max_seats:
            return False
        return True

    @property
    def availability_label(self):
        if not self.is_published:
            return "Closed"
        if self.max_seats is None:
            return "Open"
        rem = self.seats_remaining
        return f"{rem} seats left" if rem > 0 else "Full"


class CourseModule(models.Model):
    """Sequential learning module inside a Course with study material and assessment test."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="modules")
    order = models.PositiveSmallIntegerField(default=1)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    material_content = models.TextField(
        blank=True,
        help_text="Core lesson material students must read before unlocking the module assessment.",
    )
    estimated_minutes = models.PositiveSmallIntegerField(default=45)

    # Strict module assessment configuration
    passing_percentage = models.PositiveSmallIntegerField(
        default=80,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="Minimum score (%) required to pass and unlock the next module (default 80%).",
    )
    time_limit_minutes = models.PositiveSmallIntegerField(
        default=15,
        validators=[MinValueValidator(1), MaxValueValidator(180)],
        help_text="Time limit for each test attempt in minutes.",
    )
    max_attempts = models.PositiveSmallIntegerField(
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(20)],
        help_text="Maximum allowed attempts per student (default 3).",
    )
    questions_per_attempt = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(50)],
        help_text="Number of random questions selected from this module's question bank.",
    )
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "id"]
        unique_together = ("course", "order")

    def __str__(self):
        return f"{self.course.code} · M{self.order}: {self.title}"


class ModuleResource(models.Model):
    """Learning resource (video, PDF, slides, lab link) attached to a CourseModule."""

    module = models.ForeignKey(CourseModule, on_delete=models.CASCADE, related_name="resources")
    title = models.CharField(max_length=200)
    resource_type = models.CharField(max_length=20, choices=ResourceType.choices, default=ResourceType.LINK)
    url = models.URLField(blank=True, help_text="External video, article, or lab URL.")
    file = models.FileField(upload_to="course_resources/", blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.title} ({self.get_resource_type_display()})"

    def clean(self):
        if not self.url and not self.file:
            raise ValidationError("Provide either a resource URL or upload a file.")


class ModuleQuestion(models.Model):
    """Multiple-choice question belonging to a module's assessment question bank."""

    OPTION_CHOICES = [
        ("A", "Option A"),
        ("B", "Option B"),
        ("C", "Option C"),
        ("D", "Option D"),
    ]

    module = models.ForeignKey(CourseModule, on_delete=models.CASCADE, related_name="questions")
    question_text = models.TextField()
    option_a = models.CharField(max_length=300)
    option_b = models.CharField(max_length=300)
    option_c = models.CharField(max_length=300)
    option_d = models.CharField(max_length=300)
    correct_option = models.CharField(max_length=1, choices=OPTION_CHOICES)
    explanation = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.module.course.code} M{self.module.order} Q{self.pk}"

    def option_pairs(self):
        return [
            ("A", self.option_a),
            ("B", self.option_b),
            ("C", self.option_c),
            ("D", self.option_d),
        ]

    def correct_text(self):
        return dict(self.option_pairs()).get(self.correct_option, "")


class CoursePayment(models.Model):
    """Simulated checkout transaction for paid course enrolments."""

    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.CASCADE, related_name="course_payments")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    payment_method = models.CharField(
        max_length=20, choices=CoursePaymentMethod.choices, default=CoursePaymentMethod.UPI
    )
    status = models.CharField(
        max_length=20, choices=CoursePaymentStatus.choices, default=CoursePaymentStatus.PENDING
    )
    transaction_id = models.CharField(max_length=50, unique=True, db_index=True)
    gateway_provider = models.CharField(max_length=20, default="mock")
    gateway_payment_id = models.CharField(
        max_length=100,
        blank=True,
        help_text="External gateway payment ID (e.g. Razorpay pay_xxx) in production mode.",
    )
    payment_note = models.CharField(
        max_length=120,
        blank=True,
        help_text="Simulated demo label only — never stores real card numbers, CVVs, or UPI PINs.",
    )
    created_at = models.DateTimeField(default=timezone.now)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.transaction_id} · {self.student.usn} · {self.course.code} ({self.status})"

    @property
    def receipt_number(self):
        return f"CF-RCPT-{self.pk:06d}" if self.pk else "CF-RCPT-PENDING"


class CourseEnrolment(models.Model):
    """Student enrolment in a Course. Prevents duplicate enrolments via UniqueConstraint."""

    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.CASCADE, related_name="course_enrolments")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="enrolments")
    payment = models.OneToOneField(
        CoursePayment, on_delete=models.SET_NULL, null=True, blank=True, related_name="enrolment"
    )
    enrolled_at = models.DateTimeField(default=timezone.now)
    is_active = models.BooleanField(
        default=True,
        help_text="Set to False when a 7-day refund succeeds to revoke course access while preserving records.",
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-enrolled_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "course"],
                name="unique_student_course_enrolment",
            )
        ]

    def __str__(self):
        return f"{self.student.usn} -> {self.course.code}"

    @property
    def total_modules_count(self):
        return self.course.modules.filter(is_published=True).count()

    @property
    def completed_modules_count(self):
        # Strictly count ONLY modules whose assessment test has been passed
        return self.completions.filter(module__is_published=True, passed=True).count()

    @property
    def completion_percentage(self):
        total = self.total_modules_count
        if total == 0:
            return 0
        return round((self.completed_modules_count / total) * 100)

    @property
    def is_completed(self):
        if hasattr(self, "course_completion"):
            return True
        total = self.total_modules_count
        return total > 0 and self.completed_modules_count >= total

    @property
    def completed_at(self):
        completion = getattr(self, "course_completion", None)
        return completion.completed_at if completion else None

    @property
    def fast_starter_milestone(self):
        return getattr(self, "learning_milestone", None)


class ModuleCompletion(models.Model):
    """Tracks material completion and assessment-verified module completion.

    Note: ``passed=True`` and ``completed_at`` are ONLY set automatically when the
    student passes the module assessment test. Strictly separate from official attendance.
    """

    enrolment = models.ForeignKey(CourseEnrolment, on_delete=models.CASCADE, related_name="completions")
    module = models.ForeignKey(CourseModule, on_delete=models.CASCADE, related_name="completions")
    material_completed = models.BooleanField(default=False)
    material_completed_at = models.DateTimeField(null=True, blank=True)
    passed = models.BooleanField(default=False)
    best_score = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal("0.0"))
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-completed_at", "module__order"]
        constraints = [
            models.UniqueConstraint(
                fields=["enrolment", "module"],
                name="unique_module_completion_per_enrolment",
            )
        ]

    def __str__(self):
        state = "Passed" if self.passed else ("Material Done" if self.material_completed else "In Progress")
        return f"{self.enrolment.student.usn} | {self.module} ({state})"

    def clean(self):
        if self.enrolment_id and self.module_id and self.module.course_id != self.enrolment.course_id:
            raise ValidationError("Module does not belong to the enrolled course.")


class ModuleTestAttempt(models.Model):
    """Persisted assessment attempt for a specific enrolled student and module."""

    enrolment = models.ForeignKey(CourseEnrolment, on_delete=models.CASCADE, related_name="test_attempts")
    module = models.ForeignKey(CourseModule, on_delete=models.CASCADE, related_name="test_attempts")
    attempt_number = models.PositiveSmallIntegerField(default=1)
    question_ids_json = models.TextField(default="[]")
    answers_json = models.TextField(default="{}")
    started_at = models.DateTimeField(default=timezone.now)
    submitted_at = models.DateTimeField(null=True, blank=True)
    score_percentage = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal("0.0"))
    correct_count = models.PositiveSmallIntegerField(default=0)
    total_questions = models.PositiveSmallIntegerField(default=0)
    passed = models.BooleanField(default=False)
    timed_out = models.BooleanField(default=False)

    class Meta:
        ordering = ["-started_at", "-attempt_number"]

    def __str__(self):
        return f"{self.enrolment.student.usn} | {self.module} | Attempt #{self.attempt_number}"

    @property
    def question_ids(self):
        try:
            return json.loads(self.question_ids_json or "[]")
        except json.JSONDecodeError:
            return []

    @property
    def answers_map(self):
        try:
            return json.loads(self.answers_json or "{}")
        except json.JSONDecodeError:
            return {}

    @property
    def is_submitted(self):
        return self.submitted_at is not None


class CourseCompletion(models.Model):
    """Automatic course completion record created when all modules & tests are passed."""

    enrolment = models.OneToOneField(CourseEnrolment, on_delete=models.CASCADE, related_name="course_completion")
    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.CASCADE, related_name="course_completions")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="completions")
    completed_at = models.DateTimeField(default=timezone.now)
    average_score = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal("0.0"))

    class Meta:
        ordering = ["-completed_at"]

    def __str__(self):
        return f"{self.student.usn} completed {self.course.code} on {self.completed_at:%Y-%m-%d}"


class CourseCertificate(models.Model):
    """Single completion certificate record issued automatically upon course completion."""

    completion = models.OneToOneField(CourseCompletion, on_delete=models.CASCADE, related_name="certificate")
    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.CASCADE, related_name="certificates")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="certificates")
    certificate_id = models.CharField(max_length=40, unique=True, db_index=True)
    issued_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-issued_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "course"],
                name="unique_certificate_per_student_course",
            )
        ]

    def __str__(self):
        return f"{self.certificate_id} · {self.student.usn} · {self.course.code}"


class LearningMilestone(models.Model):
    """Automatic 7-day learning consistency milestone ('Fast Starter' badge)."""

    enrolment = models.OneToOneField(CourseEnrolment, on_delete=models.CASCADE, related_name="learning_milestone")
    student = models.ForeignKey("accounts.StudentProfile", on_delete=models.CASCADE, related_name="learning_milestones")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="milestones")
    badge_name = models.CharField(max_length=80, default="Fast Starter")
    progress_at_award = models.PositiveSmallIntegerField(default=20)
    awarded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-awarded_at"]

    def __str__(self):
        return f"{self.badge_name}: {self.student.usn} - {self.course.code} ({self.progress_at_award}%)"


class CourseRefundStatus(models.TextChoices):
    PENDING = "pending", "Pending Gateway Confirmation"
    PROCESSING = "processing", "Processing"
    REFUNDED = "refunded", "Refunded"
    FAILED = "failed", "Failed"


class CourseRefundRequest(models.Model):
    """7-Day Course Refund request bound strictly 1:1 to a paid CourseEnrolment.

    Never deletes historical CoursePayment or CourseCompletion/ModuleCompletion records.
    Refunds go strictly back to the original CoursePayment source transaction.
    """

    enrolment = models.OneToOneField(
        CourseEnrolment, on_delete=models.CASCADE, related_name="refund_request"
    )
    student = models.ForeignKey(
        "accounts.StudentProfile", on_delete=models.CASCADE, related_name="course_refunds"
    )
    course = models.ForeignKey(
        Course, on_delete=models.CASCADE, related_name="refund_requests"
    )
    payment = models.ForeignKey(
        CoursePayment, on_delete=models.PROTECT, related_name="refund_requests"
    )
    refund_id = models.CharField(max_length=50, unique=True, db_index=True)
    gateway_provider = models.CharField(max_length=20, default="mock")
    gateway_refund_id = models.CharField(max_length=80, blank=True, db_index=True)
    is_simulated = models.BooleanField(default=True)
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    progress_at_request = models.PositiveSmallIntegerField(default=0)
    reason = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=CourseRefundStatus.choices,
        default=CourseRefundStatus.PENDING,
    )
    gateway_response_message = models.CharField(max_length=255, blank=True)
    gateway_payload_json = models.TextField(blank=True, default="{}")
    requested_at = models.DateTimeField(default=timezone.now)
    processed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-requested_at"]

    def __str__(self):
        return f"{self.refund_id} · {self.student.usn} · {self.course.code} ({self.status})"


class CourseRefundAuditLog(models.Model):
    """Immutable audit log of refund requests, gateway calls, webhooks, and status changes."""

    refund_request = models.ForeignKey(
        CourseRefundRequest, on_delete=models.CASCADE, related_name="audit_logs"
    )
    action = models.CharField(max_length=60)
    previous_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    details = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.refund_request.refund_id} | {self.action} ({self.previous_status}->{self.new_status})"
