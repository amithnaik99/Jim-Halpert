from django.urls import path

from . import views

app_name = "attendance"

urlpatterns = [
    # Student
    path("my/timetable/", views.my_timetable, name="my_timetable"),
    path("my/attendance/", views.my_attendance, name="my_attendance"),

    # Medical Leave (Student, Faculty/HOD, Admin & Secure Certificate Streaming)
    path("medical-leave/", views.medical_leave_list, name="medical_leave_list"),
    path("medical-leave/apply/", views.medical_leave_apply, name="medical_leave_apply"),
    path("medical-leave/review/", views.medical_leave_manage, name="medical_leave_manage"),
    path("medical-leave/<int:pk>/", views.medical_leave_detail, name="medical_leave_detail"),
    path("medical-leave/<int:pk>/upload-certificate/", views.medical_leave_upload_certificate, name="medical_leave_upload_certificate"),
    path("medical-leave/<int:pk>/decide/", views.medical_leave_decide, name="medical_leave_decide"),
    path("medical-leave/<int:pk>/certificate/", views.medical_certificate_download, name="medical_certificate_download"),

    # Faculty
    path("faculty/timetable/", views.faculty_timetable, name="faculty_timetable"),
    path("mark/", views.mark_attendance, name="mark_attendance"),
    path("history/", views.attendance_history, name="attendance_history"),
    path("faculty/audit-log/", views.faculty_audit_log, name="faculty_audit_log"),
    path("session/<int:pk>/", views.session_detail, name="session_detail"),

    # Admin
    path("manage/timetable/", views.timetable_manage, name="timetable_manage"),
    path("manage/timetable/create/", views.timetable_create, name="timetable_create"),
    path("manage/timetable/<int:pk>/edit/", views.timetable_edit, name="timetable_edit"),
    path("manage/timetable/<int:pk>/delete/", views.timetable_delete, name="timetable_delete"),
    path("manage/reports/", views.admin_reports, name="admin_reports"),
    path("manage/reports/export/", views.admin_shortage_csv, name="admin_shortage_csv"),
    path("manage/audit-log/", views.audit_log, name="audit_log"),
    path("manage/locked-sessions/", views.locked_sessions, name="locked_sessions"),
    path("manage/holidays/", views.holiday_manage, name="holiday_manage"),
    path("manage/holidays/<int:pk>/delete/", views.holiday_delete, name="holiday_delete"),
    path("manage/policy/", views.attendance_policy_manage, name="policy_manage"),
]
