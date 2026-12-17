from django.contrib import admin

from .models import (
    AttendanceAuditLog,
    AttendancePolicy,
    AttendanceRecord,
    AttendanceSession,
    Holiday,
    MedicalLeaveAuditLog,
    MedicalLeaveRequest,
    TimetableSlot,
)


@admin.register(TimetableSlot)
class TimetableSlotAdmin(admin.ModelAdmin):
    list_display = ("day_of_week", "start_time", "end_time", "subject", "section", "teacher", "classroom", "is_active")
    list_filter = ("day_of_week", "programme", "semester", "is_active")
    search_fields = ("subject__code", "subject__name", "classroom", "teacher__full_name")


class AttendanceRecordInline(admin.TabularInline):
    model = AttendanceRecord
    extra = 0


@admin.register(AttendanceSession)
class AttendanceSessionAdmin(admin.ModelAdmin):
    list_display = ("date", "subject", "section", "session_label", "teacher")
    list_filter = ("date", "subject__programme", "subject")
    inlines = [AttendanceRecordInline]


@admin.register(AttendanceAuditLog)
class AttendanceAuditLogAdmin(admin.ModelAdmin):
    list_display = ("changed_at", "student_usn", "subject", "session_date", "previous_status", "new_status", "changed_by_name")
    list_filter = ("subject", "session_date")
    search_fields = ("student_usn", "student_name", "changed_by_name", "reason")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Holiday)
class HolidayAdmin(admin.ModelAdmin):
    list_display = ("date", "title", "is_active")
    list_filter = ("is_active",)


@admin.register(AttendancePolicy)
class AttendancePolicyAdmin(admin.ModelAdmin):
    list_display = ("certificate_deadline_days", "count_approved_medical_leave_as_attended", "route_exceptional_to_hod", "max_certificate_size_mb")


@admin.register(MedicalLeaveRequest)
class MedicalLeaveRequestAdmin(admin.ModelAdmin):
    list_display = ("student", "subject", "leave_date", "status", "is_exceptional_hod", "certificate_deadline", "reviewed_by")
    list_filter = ("status", "is_exceptional_hod", "leave_date")
    search_fields = ("student__usn", "student__full_name", "subject__code")


@admin.register(MedicalLeaveAuditLog)
class MedicalLeaveAuditLogAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "leave_request", "action", "previous_status", "new_status", "actor_name")
    list_filter = ("action",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
