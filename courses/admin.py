from django.contrib import admin

from .models import (
    Course,
    CourseCertificate,
    CourseCompletion,
    CourseEnrolment,
    CourseModule,
    CoursePayment,
    CourseRefundAuditLog,
    CourseRefundRequest,
    LearningMilestone,
    ModuleCompletion,
    ModuleQuestion,
    ModuleResource,
    ModuleTestAttempt,
)


class CourseModuleInline(admin.TabularInline):
    model = CourseModule
    extra = 1


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "price", "category", "level", "subject", "instructor", "is_published")
    list_filter = ("category", "level", "is_published")
    search_fields = ("code", "title", "description")
    inlines = [CourseModuleInline]


@admin.register(CourseModule)
class CourseModuleAdmin(admin.ModelAdmin):
    list_display = ("course", "order", "title", "passing_percentage", "max_attempts", "time_limit_minutes", "is_published")
    list_filter = ("course",)


@admin.register(ModuleResource)
class ModuleResourceAdmin(admin.ModelAdmin):
    list_display = ("title", "module", "resource_type")


@admin.register(ModuleQuestion)
class ModuleQuestionAdmin(admin.ModelAdmin):
    list_display = ("module", "question_text", "correct_option")
    list_filter = ("module__course",)


@admin.register(CoursePayment)
class CoursePaymentAdmin(admin.ModelAdmin):
    list_display = ("transaction_id", "student", "course", "amount", "payment_method", "status", "created_at")
    list_filter = ("status", "payment_method")


@admin.register(CourseEnrolment)
class CourseEnrolmentAdmin(admin.ModelAdmin):
    list_display = ("student", "course", "enrolled_at")


@admin.register(ModuleCompletion)
class ModuleCompletionAdmin(admin.ModelAdmin):
    list_display = ("enrolment", "module", "material_completed", "passed", "best_score", "completed_at")


@admin.register(ModuleTestAttempt)
class ModuleTestAttemptAdmin(admin.ModelAdmin):
    list_display = ("enrolment", "module", "attempt_number", "score_percentage", "passed", "submitted_at")


@admin.register(CourseCompletion)
class CourseCompletionAdmin(admin.ModelAdmin):
    list_display = ("student", "course", "average_score", "completed_at")


@admin.register(CourseCertificate)
class CourseCertificateAdmin(admin.ModelAdmin):
    list_display = ("certificate_id", "student", "course", "issued_at")
    search_fields = ("certificate_id", "student__usn", "student__full_name", "course__code")


@admin.register(LearningMilestone)
class LearningMilestoneAdmin(admin.ModelAdmin):
    list_display = ("badge_name", "student", "course", "progress_at_award", "awarded_at")


@admin.register(CourseRefundRequest)
class CourseRefundRequestAdmin(admin.ModelAdmin):
    list_display = (
        "refund_id",
        "student",
        "course",
        "amount",
        "progress_at_request",
        "status",
        "gateway_provider",
        "gateway_refund_id",
        "requested_at",
    )
    list_filter = ("status", "gateway_provider", "is_simulated")
    search_fields = ("refund_id", "gateway_refund_id", "student__usn", "course__code", "payment__transaction_id")
    readonly_fields = (
        "enrolment",
        "student",
        "course",
        "payment",
        "refund_id",
        "gateway_provider",
        "gateway_refund_id",
        "status",
        "progress_at_request",
        "amount",
        "requested_at",
        "processed_at",
    )


@admin.register(CourseRefundAuditLog)
class CourseRefundAuditLogAdmin(admin.ModelAdmin):
    list_display = ("refund_request", "action", "previous_status", "new_status", "actor", "created_at")
    list_filter = ("action", "new_status")
    readonly_fields = ("refund_request", "action", "previous_status", "new_status", "actor", "details", "created_at")
