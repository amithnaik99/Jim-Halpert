"""Views for Timetable Management and Attendance (PS 19A)."""

import csv
import io
import json
import mimetypes
from datetime import datetime, time, timedelta
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from academics.models import Programme, Section, Semester, Subject
from accounts.decorators import admin_required, student_required, teacher_or_admin_required, teacher_required
from accounts.models import StudentProfile, TeacherProfile

from . import services
from .forms import (
    AttendancePolicyForm,
    AttendanceSessionCreateForm,
    AttendanceSessionUpdateForm,
    HolidayForm,
    MedicalLeaveApplyForm,
    MedicalLeaveCertificateForm,
    TimetableSlotForm,
)
from .models import (
    AttendanceAuditLog,
    AttendancePolicy,
    AttendanceRecord,
    AttendanceSession,
    AttendanceStatus,
    DayOfWeek,
    Holiday,
    MedicalLeaveAuditAction,
    MedicalLeaveRequest,
    MedicalLeaveStatus,
    TimetableSlot,
)


# ---------------------------------------------------------------------------
# Student Timetable & Attendance
# ---------------------------------------------------------------------------

@student_required
def my_timetable(request):
    """Student daily & weekly timetable view with today's attendance status."""
    student = getattr(request.user, "student_profile", None)
    if student is None:
        return render(request, "dashboard/student_no_profile.html")

    today = timezone.localdate()
    selected_day = request.GET.get("day", "")
    if selected_day.isdigit() and 0 <= int(selected_day) <= 5:
        active_day = int(selected_day)
    else:
        active_day = today.weekday() if today.weekday() <= 5 else 0

    slots = []
    if student.section_id:
        slots = list(
            TimetableSlot.objects.filter(section_id=student.section_id, is_active=True)
            .select_related("subject", "teacher")
            .order_by("day_of_week", "start_time")
        )

    weekly_grid = {day_val: {"label": day_label, "slots": []} for day_val, day_label in DayOfWeek.choices}
    for slot in slots:
        weekly_grid[slot.day_of_week]["slots"].append(slot)

    today_schedule = services.get_student_today_schedule(student, today)
    daily_slots = weekly_grid[active_day]["slots"]

    return render(
        request,
        "attendance/student_timetable.html",
        {
            "student": student,
            "today": today,
            "today_weekday": today.weekday(),
            "active_day": active_day,
            "day_choices": DayOfWeek.choices,
            "daily_slots": daily_slots,
            "weekly_grid": weekly_grid,
            "today_schedule": today_schedule,
        },
    )


@student_required
def my_attendance(request):
    """Student monthly attendance calendar, subject-wise analytics, charts, and 75% alerts."""
    student = getattr(request.user, "student_profile", None)
    if student is None:
        return render(request, "dashboard/student_no_profile.html")

    today = timezone.localdate()
    try:
        cal_year = int(request.GET.get("year", today.year))
        cal_month = int(request.GET.get("month", today.month))
        if not (1 <= cal_month <= 12) or not (2000 <= cal_year <= 2100):
            raise ValueError
    except ValueError:
        cal_year, cal_month = today.year, today.month

    calendar_data = services.get_student_monthly_calendar(student, cal_year, cal_month)
    summary = services.get_student_attendance_summary(student)
    recent_records = (
        AttendanceRecord.objects.filter(student=student)
        .select_related("session__subject", "session__teacher", "session__section")
        .order_by("-session__date", "-marked_at")[:15]
    )

    chart_labels = [row["subject"].code for row in summary["subjects"]]
    chart_percentages = [row["percentage"] if row["percentage"] is not None else 0 for row in summary["subjects"]]
    chart_colors = [
        "#dc2626" if row["status_key"] == "critical" else ("#d97706" if row["is_below_threshold"] else "#4f46e5")
        for row in summary["subjects"]
    ]

    return render(
        request,
        "attendance/student_attendance.html",
        {
            "student": student,
            "summary": summary,
            "recent_records": recent_records,
            "calendar_data": calendar_data,
            "day_details_json": json.dumps(calendar_data["day_details"]),
            "today_iso": today.isoformat(),
            "chart_labels_json": json.dumps(chart_labels),
            "chart_percentages_json": json.dumps(chart_percentages),
            "chart_colors_json": json.dumps(chart_colors),
        },
    )


# ---------------------------------------------------------------------------
# Faculty Timetable & Attendance Marking
# ---------------------------------------------------------------------------

@teacher_required
def faculty_timetable(request):
    """Faculty daily & weekly teaching schedule with one-click attendance marking."""
    teacher = getattr(request.user, "teacher_profile", None)
    if teacher is None:
        return render(request, "dashboard/teacher_no_profile.html")

    today = timezone.localdate()
    slots = list(
        TimetableSlot.objects.filter(teacher=teacher, is_active=True)
        .select_related("subject", "section", "programme", "semester")
        .order_by("day_of_week", "start_time")
    )

    weekly_grid = {day_val: {"label": day_label, "slots": []} for day_val, day_label in DayOfWeek.choices}
    for slot in slots:
        weekly_grid[slot.day_of_week]["slots"].append(slot)

    today_schedule = services.get_teacher_today_schedule(teacher, today)

    return render(
        request,
        "attendance/faculty_timetable.html",
        {
            "teacher": teacher,
            "today": today,
            "today_weekday": today.weekday(),
            "weekly_grid": weekly_grid,
            "today_schedule": today_schedule,
        },
    )


@teacher_or_admin_required
def mark_attendance(request):
    """Faculty/admin selects an assigned class and marks Present / Absent / On Duty."""
    teacher = getattr(request.user, "teacher_profile", None)
    is_admin = request.user.is_admin_staff

    if not is_admin and teacher is None:
        return render(request, "dashboard/teacher_no_profile.html")

    # Build list of selectable (subject, section) classes
    if is_admin:
        all_classes = []
        for subj in Subject.objects.filter(is_active=True).select_related("programme", "semester"):
            for sec in Section.objects.filter(programme=subj.programme, semester=subj.semester):
                all_classes.append((subj, sec))
    else:
        all_classes = services.teacher_assigned_classes(teacher)

    slot_id = request.GET.get("slot") or request.POST.get("slot_id")
    selected_slot = None
    if slot_id and str(slot_id).isdigit():
        selected_slot = get_object_or_404(
            TimetableSlot.objects.select_related("subject", "section", "teacher"),
            pk=int(slot_id),
        )
        if not is_admin and not services.teacher_can_access_subject(
            teacher, selected_slot.subject, selected_slot.section
        ):
            raise PermissionDenied("You are not assigned to this class.")

    subject_id = request.GET.get("subject") or request.POST.get("subject_id")
    section_id = request.GET.get("section") or request.POST.get("section_id")

    selected_subject = selected_slot.subject if selected_slot else None
    selected_section = selected_slot.section if selected_slot else None

    if selected_subject is None and subject_id and str(subject_id).isdigit():
        selected_subject = get_object_or_404(Subject, pk=int(subject_id))
    if selected_section is None and section_id and str(section_id).isdigit():
        selected_section = get_object_or_404(Section, pk=int(section_id))

    if selected_subject and not is_admin:
        if not services.teacher_can_access_subject(teacher, selected_subject, selected_section):
            raise PermissionDenied("You can only mark attendance for subjects assigned to you.")

    students = []
    if selected_subject and selected_section:
        students = list(
            StudentProfile.objects.filter(section=selected_section, subjects=selected_subject)
            .select_related("user")
            .order_by("usn")
        )
        if not students:
            students = list(
                StudentProfile.objects.filter(section=selected_section).select_related("user").order_by("usn")
            )

    initial_meta = {"date": timezone.localdate()}
    if selected_slot:
        initial_meta["session_label"] = selected_slot.session_label_default

    meta_form = AttendanceSessionCreateForm(request.POST or None, initial=initial_meta)
    duplicate_session = None

    if request.method == "POST" and selected_subject and selected_section and meta_form.is_valid():
        session_date = meta_form.cleaned_data["date"]
        session_label = meta_form.cleaned_data["session_label"]
        topic_covered = meta_form.cleaned_data["topic_covered"]

        existing = AttendanceSession.objects.filter(
            subject=selected_subject,
            section=selected_section,
            date=session_date,
            session_label=session_label,
        ).first()

        slot_time = selected_slot.start_time if selected_slot else time(9, 0)
        class_dt = timezone.make_aware(datetime.combine(session_date, slot_time), timezone.get_current_timezone())
        is_past_48h = timezone.now() >= (class_dt + timedelta(hours=48))

        if Holiday.objects.filter(date=session_date, is_active=True).exists():
            messages.error(request, f"{session_date} is marked as an official holiday. Attendance cannot be recorded on a holiday.")
        elif is_past_48h:
            messages.error(
                request,
                "48-hour restriction: Cannot mark attendance for a class session older than 48 hours.",
            )
        elif existing:
            duplicate_session = existing
            messages.error(
                request,
                f"Attendance for {selected_subject.code} (Sec {selected_section.name}) on "
                f"{session_date} ({session_label}) already exists. Edit the existing session instead.",
            )
        elif not students:
            messages.error(request, "No students are enrolled in the selected subject and section.")
        else:
            valid_statuses = {choice[0] for choice in AttendanceStatus.choices}
            try:
                with transaction.atomic():
                    session = AttendanceSession.objects.create(
                        subject=selected_subject,
                        section=selected_section,
                        timetable_slot=selected_slot,
                        teacher=teacher or (selected_slot.teacher if selected_slot else selected_subject.assigned_teacher),
                        date=session_date,
                        session_label=session_label,
                        topic_covered=topic_covered,
                    )
                    records = []
                    for stu in students:
                        status_val = request.POST.get(f"status_{stu.id}", AttendanceStatus.PRESENT)
                        if status_val not in valid_statuses:
                            status_val = AttendanceStatus.PRESENT
                        remarks_val = (request.POST.get(f"remarks_{stu.id}", "") or "").strip()[:150]
                        records.append(
                            AttendanceRecord(
                                session=session,
                                student=stu,
                                status=status_val,
                                remarks=remarks_val,
                            )
                        )
                    AttendanceRecord.objects.bulk_create(records)
                    # Record initial attendance marking in the immutable audit log
                    for rec in records:
                        services.create_audit_log_entry(
                            session=session,
                            student=rec.student,
                            previous_status="not_marked",
                            new_status=rec.status,
                            actor_user=request.user,
                            actor_teacher=teacher,
                            reason="Initial attendance marking",
                        )
                messages.success(
                    request,
                    f"Attendance saved for {selected_subject.code} · Section {selected_section.name} ({len(records)} students).",
                )
                return redirect("attendance:session_detail", pk=session.pk)
            except IntegrityError:
                messages.error(request, "Duplicate attendance record prevented.")

    return render(
        request,
        "attendance/mark_attendance.html",
        {
            "teacher": teacher,
            "is_admin": is_admin,
            "assigned_classes": all_classes,
            "selected_slot": selected_slot,
            "selected_subject": selected_subject,
            "selected_section": selected_section,
            "students": students,
            "meta_form": meta_form,
            "status_choices": AttendanceStatus.choices,
            "duplicate_session": duplicate_session,
        },
    )


@teacher_or_admin_required
def attendance_history(request):
    """List past attendance sessions conducted by this faculty member (or all for admin)."""
    teacher = getattr(request.user, "teacher_profile", None)
    is_admin = request.user.is_admin_staff

    sessions = AttendanceSession.objects.select_related(
        "subject", "section", "section__programme", "teacher"
    ).annotate(
        total_students=Count("records"),
        present_count=Count("records", filter=Q(records__status=AttendanceStatus.PRESENT)),
        on_duty_count=Count("records", filter=Q(records__status=AttendanceStatus.ON_DUTY)),
        absent_count=Count("records", filter=Q(records__status=AttendanceStatus.ABSENT)),
    )

    if not is_admin:
        if teacher is None:
            return render(request, "dashboard/teacher_no_profile.html")
        allowed_subjects = services.teacher_assigned_subjects(teacher)
        sessions = sessions.filter(Q(teacher=teacher) | Q(subject__in=allowed_subjects))
    else:
        allowed_subjects = Subject.objects.filter(is_active=True)

    subject_id = request.GET.get("subject", "").strip()
    date_filter = request.GET.get("date", "").strip()
    if subject_id.isdigit():
        sessions = sessions.filter(subject_id=int(subject_id))
    if date_filter:
        sessions = sessions.filter(date=date_filter)

    return render(
        request,
        "attendance/attendance_history.html",
        {
            "sessions": sessions[:100],
            "subjects": allowed_subjects,
            "selected_subject": subject_id,
            "date_filter": date_filter,
        },
    )


@teacher_or_admin_required
def session_detail(request, pk):
    """View and update an existing AttendanceSession (enforces strict 48-hour edit lock)."""
    session = get_object_or_404(
        AttendanceSession.objects.select_related("subject", "section", "teacher", "timetable_slot"),
        pk=pk,
    )
    teacher = getattr(request.user, "teacher_profile", None)
    if not request.user.is_admin_staff:
        if teacher is None or not services.teacher_can_access_subject(teacher, session.subject, session.section):
            raise PermissionDenied("You do not have permission to view or edit this attendance session.")

    records = list(session.records.select_related("student").order_by("student__usn"))
    is_locked = session.is_locked
    form = AttendanceSessionUpdateForm(request.POST or None, instance=session)

    if request.method == "POST":
        # Strict 48-hour rule enforced on backend for BOTH faculty and administrators
        if is_locked:
            raise PermissionDenied(
                "This attendance session is permanently locked after 48 hours and cannot be modified."
            )
        if form.is_valid():
            valid_statuses = {choice[0] for choice in AttendanceStatus.choices}
            reason = (form.cleaned_data.get("modification_reason") or "").strip()

            # Check if any student's attendance status changed
            status_changes = []
            for rec in records:
                new_status = request.POST.get(f"status_{rec.id}", rec.status)
                if new_status in valid_statuses and rec.status != new_status:
                    status_changes.append((rec, rec.status, new_status))

            if status_changes and not reason:
                form.add_error("modification_reason", "Please provide a reason for modifying attendance status.")
            else:
                with transaction.atomic():
                    form.save()
                    for rec in records:
                        new_status = request.POST.get(f"status_{rec.id}", rec.status)
                        new_remarks = (request.POST.get(f"remarks_{rec.id}", rec.remarks) or "").strip()[:150]
                        old_status = rec.status
                        if new_status in valid_statuses and (old_status != new_status or rec.remarks != new_remarks):
                            rec.status = new_status
                            rec.remarks = new_remarks
                            rec.save(update_fields=["status", "remarks"])
                            if old_status != new_status:
                                services.create_audit_log_entry(
                                    session=session,
                                    student=rec.student,
                                    previous_status=old_status,
                                    new_status=new_status,
                                    actor_user=request.user,
                                    actor_teacher=teacher,
                                    reason=reason,
                                )
                messages.success(request, "Attendance session updated and logged to audit history.")
                return redirect("attendance:session_detail", pk=session.pk)

    present_n = sum(1 for r in records if r.status == AttendanceStatus.PRESENT)
    od_n = sum(1 for r in records if r.status == AttendanceStatus.ON_DUTY)
    absent_n = sum(1 for r in records if r.status == AttendanceStatus.ABSENT)
    session_logs = session.audit_logs.select_related("student", "subject")[:30]

    return render(
        request,
        "attendance/session_detail.html",
        {
            "session": session,
            "records": records,
            "form": form,
            "is_locked": is_locked,
            "session_logs": session_logs,
            "status_choices": AttendanceStatus.choices,
            "counts": {"present": present_n, "on_duty": od_n, "absent": absent_n, "total": len(records)},
        },
    )


# ---------------------------------------------------------------------------
# Administrator Timetable CRUD & Analytics Reports
# ---------------------------------------------------------------------------

@admin_required
def timetable_manage(request):
    """Administrator timetable manager with filters and conflict-free schedule view."""
    slots = TimetableSlot.objects.select_related(
        "programme", "semester", "section", "subject", "teacher"
    ).order_by("day_of_week", "start_time", "section__name")

    prog_id = request.GET.get("programme", "").strip()
    sem_id = request.GET.get("semester", "").strip()
    sec_id = request.GET.get("section", "").strip()
    teacher_id = request.GET.get("teacher", "").strip()
    day = request.GET.get("day", "").strip()

    if prog_id.isdigit():
        slots = slots.filter(programme_id=int(prog_id))
    if sem_id.isdigit():
        slots = slots.filter(semester_id=int(sem_id))
    if sec_id.isdigit():
        slots = slots.filter(section_id=int(sec_id))
    if teacher_id.isdigit():
        slots = slots.filter(teacher_id=int(teacher_id))
    if day.isdigit():
        slots = slots.filter(day_of_week=int(day))

    return render(
        request,
        "attendance/timetable_manage.html",
        {
            "slots": slots,
            "programmes": Programme.objects.filter(is_active=True),
            "semesters": Semester.objects.select_related("programme").order_by("programme__code", "number"),
            "sections": Section.objects.select_related("programme", "semester").order_by(
                "programme__code", "semester__number", "name"
            ),
            "teachers": TeacherProfile.objects.filter(is_active=True),
            "day_choices": DayOfWeek.choices,
            "selected": {
                "programme": prog_id,
                "semester": sem_id,
                "section": sec_id,
                "teacher": teacher_id,
                "day": day,
            },
        },
    )


@admin_required
def timetable_create(request):
    form = TimetableSlotForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        slot = form.save()
        messages.success(request, f"Scheduled {slot.subject.code} on {slot.get_day_of_week_display()} ({slot.time_range_label}).")
        return redirect("attendance:timetable_manage")
    return render(
        request,
        "attendance/timetable_form.html",
        {"form": form, "form_title": "Add Timetable Slot"},
    )


@admin_required
def timetable_edit(request, pk):
    slot = get_object_or_404(TimetableSlot, pk=pk)
    form = TimetableSlotForm(request.POST or None, instance=slot)
    if request.method == "POST" and form.is_valid():
        slot = form.save()
        messages.success(request, "Timetable slot updated.")
        return redirect("attendance:timetable_manage")
    return render(
        request,
        "attendance/timetable_form.html",
        {"form": form, "form_title": f"Edit Timetable Slot · {slot.subject.code}", "slot": slot},
    )


@admin_required
def timetable_delete(request, pk):
    slot = get_object_or_404(TimetableSlot, pk=pk)
    if request.method == "POST":
        slot.delete()
        messages.success(request, "Timetable slot deleted.")
    return redirect("attendance:timetable_manage")


@admin_required
def admin_reports(request):
    """Administrator attendance statistics, shortage (<75%) reports, and charts."""
    prog_id = request.GET.get("programme", "").strip()
    sem_id = request.GET.get("semester", "").strip()
    subj_id = request.GET.get("subject", "").strip()

    shortage_rows = services.get_shortage_report_rows(
        programme_id=int(prog_id) if prog_id.isdigit() else None,
        semester_id=int(sem_id) if sem_id.isdigit() else None,
        subject_id=int(subj_id) if subj_id.isdigit() else None,
    )

    total_sessions = AttendanceSession.objects.count()
    total_records = AttendanceRecord.objects.count()
    present_records = AttendanceRecord.objects.filter(
        status__in=[AttendanceStatus.PRESENT, AttendanceStatus.ON_DUTY]
    ).count()
    overall_rate = round((present_records / total_records) * 100, 1) if total_records else 0.0

    # Programme-wise attendance rate for Chart.js
    prog_labels = []
    prog_rates = []
    for prog in Programme.objects.filter(is_active=True):
        recs = AttendanceRecord.objects.filter(session__subject__programme=prog)
        tot = recs.count()
        if tot > 0:
            att = recs.filter(status__in=[AttendanceStatus.PRESENT, AttendanceStatus.ON_DUTY]).count()
            prog_labels.append(prog.code)
            prog_rates.append(round((att / tot) * 100, 1))

    # Status distribution
    dist_counts = {
        "present": AttendanceRecord.objects.filter(status=AttendanceStatus.PRESENT).count(),
        "on_duty": AttendanceRecord.objects.filter(status=AttendanceStatus.ON_DUTY).count(),
        "absent": AttendanceRecord.objects.filter(status=AttendanceStatus.ABSENT).count(),
    }

    return render(
        request,
        "attendance/admin_reports.html",
        {
            "shortage_rows": shortage_rows,
            "total_sessions": total_sessions,
            "total_records": total_records,
            "overall_rate": overall_rate,
            "shortage_student_count": len({r["student"].id for r in shortage_rows}),
            "programmes": Programme.objects.filter(is_active=True),
            "semesters": Semester.objects.select_related("programme").order_by("programme__code", "number"),
            "subjects": Subject.objects.filter(is_active=True).order_by("code"),
            "selected": {"programme": prog_id, "semester": sem_id, "subject": subj_id},
            "prog_labels_json": json.dumps(prog_labels),
            "prog_rates_json": json.dumps(prog_rates),
            "dist_counts_json": json.dumps([dist_counts["present"], dist_counts["on_duty"], dist_counts["absent"]]),
        },
    )


@admin_required
def admin_shortage_csv(request):
    """Export the <75% attendance shortage report to CSV."""
    prog_id = request.GET.get("programme", "").strip()
    sem_id = request.GET.get("semester", "").strip()
    subj_id = request.GET.get("subject", "").strip()

    rows = services.get_shortage_report_rows(
        programme_id=int(prog_id) if prog_id.isdigit() else None,
        semester_id=int(sem_id) if sem_id.isdigit() else None,
        subject_id=int(subj_id) if subj_id.isdigit() else None,
    )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "USN",
        "Student Name",
        "Programme",
        "Semester",
        "Section",
        "Subject Code",
        "Subject Name",
        "Attended",
        "Total Classes",
        "Attendance %",
        "Consecutive Classes Needed for 75%",
        "Recoverable Before Sem End",
    ])
    for r in rows:
        stu = r["student"]
        subj = r["subject"]
        writer.writerow([
            stu.usn,
            stu.full_name,
            stu.programme.code if stu.programme else "",
            stu.semester.number if stu.semester else "",
            stu.section.name if stu.section else "",
            subj.code,
            subj.name,
            r["attended"],
            r["total"],
            r["percentage"],
            r["classes_needed"],
            "Yes" if r["is_recoverable"] else "Critical",
        ])

    response = HttpResponse(buf.getvalue(), content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="campusflow_attendance_shortage_report.csv"'
    return response


# ---------------------------------------------------------------------------
# Audit History, Locked Attendance & Holidays
# ---------------------------------------------------------------------------

@admin_required
def audit_log(request):
    """Immutable attendance change history for administrators."""
    logs = AttendanceAuditLog.objects.select_related("subject", "session", "student").all()
    subject_id = request.GET.get("subject", "").strip()
    only_edits = request.GET.get("edits", "") == "1"
    query = request.GET.get("q", "").strip()

    if subject_id.isdigit():
        logs = logs.filter(subject_id=int(subject_id))
    if only_edits:
        logs = logs.exclude(previous_status="not_marked")
    if query:
        logs = logs.filter(
            Q(student_usn__icontains=query)
            | Q(student_name__icontains=query)
            | Q(changed_by_name__icontains=query)
            | Q(reason__icontains=query)
        )

    return render(
        request,
        "attendance/audit_log.html",
        {
            "logs": logs[:200],
            "subjects": Subject.objects.filter(is_active=True).order_by("code"),
            "selected_subject": subject_id,
            "only_edits": only_edits,
            "query": query,
            "is_faculty_view": False,
        },
    )


@teacher_required
def faculty_audit_log(request):
    """Faculty view of their own attendance marking & modification audit history."""
    teacher = getattr(request.user, "teacher_profile", None)
    if teacher is None:
        return render(request, "dashboard/teacher_no_profile.html")

    logs = AttendanceAuditLog.objects.filter(
        Q(changed_by_teacher=teacher) | Q(changed_by_user=request.user)
    ).select_related("subject", "session", "student")

    only_edits = request.GET.get("edits", "") == "1"
    if only_edits:
        logs = logs.exclude(previous_status="not_marked")

    return render(
        request,
        "attendance/audit_log.html",
        {
            "logs": logs[:200],
            "only_edits": only_edits,
            "is_faculty_view": True,
        },
    )


@admin_required
def locked_sessions(request):
    """Administrator view of attendance sessions locked by the 48-hour rule."""
    sessions = (
        AttendanceSession.objects.select_related("subject", "section", "teacher", "timetable_slot")
        .annotate(record_count=Count("records"))
        .order_by("-date", "-created_at")
    )
    locked = [s for s in sessions if s.is_locked]
    editable = [s for s in sessions if not s.is_locked]
    return render(
        request,
        "attendance/locked_sessions.html",
        {"locked_sessions": locked[:100], "editable_sessions": editable[:50]},
    )


@admin_required
def holiday_manage(request):
    """Administrator calendar holiday configuration."""
    form = HolidayForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Holiday saved. Excluded from attendance calculations.")
        return redirect("attendance:holiday_manage")
    holidays = Holiday.objects.order_by("date")
    return render(request, "attendance/holiday_manage.html", {"form": form, "holidays": holidays})


@admin_required
def holiday_delete(request, pk):
    holiday = get_object_or_404(Holiday, pk=pk)
    if request.method == "POST":
        holiday.delete()
        messages.success(request, "Holiday removed.")
    return redirect("attendance:holiday_manage")


# ---------------------------------------------------------------------------
# Medical Leave & Attendance Approval System
# ---------------------------------------------------------------------------

@student_required
def medical_leave_list(request):
    """Student view to track all submitted medical leave requests and upload certificates."""
    student = getattr(request.user, "student_profile", None)
    if student is None:
        return render(request, "dashboard/student_no_profile.html")

    services.expire_overdue_medical_leaves(student=student)
    requests_qs = (
        MedicalLeaveRequest.objects.filter(student=student)
        .select_related("subject", "attendance_record__session", "reviewed_by")
        .prefetch_related("audit_logs")
        .order_by("-created_at")
    )
    absent_records = (
        AttendanceRecord.objects.filter(student=student, status=AttendanceStatus.ABSENT)
        .select_related("session__subject", "session__teacher")
        .order_by("-session__date")[:20]
    )

    return render(
        request,
        "attendance/medical_leave_list.html",
        {
            "student": student,
            "leave_requests": requests_qs,
            "absent_records": absent_records,
            "policy": AttendancePolicy.get_solo(),
        },
    )


@student_required
def medical_leave_apply(request):
    """Student submits a medical leave request for a specific absent AttendanceRecord."""
    student = getattr(request.user, "student_profile", None)
    if student is None:
        return render(request, "dashboard/student_no_profile.html")

    services.expire_overdue_medical_leaves(student=student)
    policy = AttendancePolicy.get_solo()

    record_id = request.GET.get("record") or request.POST.get("record_id")
    date_filter = request.GET.get("date", "").strip()

    absent_qs = (
        AttendanceRecord.objects.filter(student=student, status=AttendanceStatus.ABSENT)
        .select_related("session__subject", "session__teacher", "session__section")
        .order_by("-session__date", "session__session_label")
    )
    if date_filter:
        absent_qs = absent_qs.filter(session__date=date_filter)

    selected_record = None
    if record_id and str(record_id).isdigit():
        selected_record = get_object_or_404(
            AttendanceRecord.objects.select_related("session__subject", "session__teacher"),
            pk=int(record_id),
            student=student,
        )

    form = MedicalLeaveApplyForm(request.POST or None, request.FILES or None)

    if request.method == "POST":
        if selected_record is None:
            messages.error(request, "Please select an absent class session.")
        elif selected_record.status != AttendanceStatus.ABSENT:
            messages.error(request, "Medical leave can only be requested for an Absent class session.")
        elif MedicalLeaveRequest.objects.filter(
            student=student,
            attendance_record=selected_record,
            status__in=[MedicalLeaveStatus.PENDING, MedicalLeaveStatus.UNDER_REVIEW, MedicalLeaveStatus.APPROVED],
        ).exists():
            messages.warning(request, "An active or approved medical leave request already exists for this class session.")
            return redirect("attendance:medical_leave_list")
        elif form.is_valid():
            cert = form.cleaned_data.get("certificate")
            now = timezone.now()
            deadline = now + timedelta(days=policy.certificate_deadline_days)
            is_exceptional = policy.route_exceptional_to_hod and selected_record.session.is_locked

            with transaction.atomic():
                leave_req = MedicalLeaveRequest.objects.create(
                    student=student,
                    attendance_record=selected_record,
                    subject=selected_record.session.subject,
                    leave_date=selected_record.session.date,
                    reason=form.cleaned_data["reason"].strip(),
                    certificate_deadline=deadline,
                    status=MedicalLeaveStatus.UNDER_REVIEW if cert else MedicalLeaveStatus.PENDING,
                    is_exceptional_hod=is_exceptional,
                )
                if cert:
                    leave_req.certificate = cert
                    leave_req.certificate_original_name = Path(cert.name).name[:255]
                    leave_req.certificate_uploaded_at = now
                    leave_req.save(update_fields=["certificate", "certificate_original_name", "certificate_uploaded_at"])

                services.log_medical_leave_audit(
                    leave_request=leave_req,
                    action=MedicalLeaveAuditAction.SUBMITTED,
                    previous_status="",
                    new_status=MedicalLeaveStatus.PENDING,
                    actor_user=request.user,
                    details=(
                        "Routed to HOD (session past 48h lock)"
                        if is_exceptional
                        else f"Certificate deadline: {deadline:%d %b %Y %H:%M}"
                    ),
                )
                if cert:
                    services.log_medical_leave_audit(
                        leave_request=leave_req,
                        action=MedicalLeaveAuditAction.CERTIFICATE_UPLOADED,
                        previous_status=MedicalLeaveStatus.PENDING,
                        new_status=MedicalLeaveStatus.UNDER_REVIEW,
                        actor_user=request.user,
                        details=f"Uploaded certificate: {leave_req.certificate_original_name}",
                    )

            messages.success(
                request,
                "Medical leave request submitted."
                + (" Certificate uploaded and status is Under Review." if cert else f" Upload certificate within {policy.certificate_deadline_days} day(s)."),
            )
            return redirect("attendance:medical_leave_detail", pk=leave_req.pk)

    return render(
        request,
        "attendance/medical_leave_apply.html",
        {
            "student": student,
            "absent_records": list(absent_qs[:40]),
            "selected_record": selected_record,
            "date_filter": date_filter,
            "form": form,
            "policy": policy,
        },
    )


@student_required
def medical_leave_upload_certificate(request, pk):
    """Student uploads or replaces a medical certificate before the deadline."""
    student = getattr(request.user, "student_profile", None)
    leave_req = get_object_or_404(MedicalLeaveRequest, pk=pk, student=student)

    if request.method != "POST":
        return redirect("attendance:medical_leave_detail", pk=leave_req.pk)

    services.expire_overdue_medical_leaves(student=student)
    leave_req.refresh_from_db()

    if not leave_req.can_upload_certificate:
        messages.error(
            request,
            f"Certificate upload is closed for this request (status: {leave_req.get_status_display()}).",
        )
        return redirect("attendance:medical_leave_detail", pk=leave_req.pk)

    form = MedicalLeaveCertificateForm(request.POST, request.FILES)
    if form.is_valid():
        cert = form.cleaned_data["certificate"]
        was_present = leave_req.has_certificate
        old_status = leave_req.status

        leave_req.certificate = cert
        leave_req.certificate_original_name = Path(cert.name).name[:255]
        leave_req.certificate_uploaded_at = timezone.now()
        leave_req.status = MedicalLeaveStatus.UNDER_REVIEW
        leave_req.save(
            update_fields=[
                "certificate",
                "certificate_original_name",
                "certificate_uploaded_at",
                "status",
                "updated_at",
            ]
        )

        services.log_medical_leave_audit(
            leave_request=leave_req,
            action=(
                MedicalLeaveAuditAction.CERTIFICATE_REPLACED
                if was_present
                else MedicalLeaveAuditAction.CERTIFICATE_UPLOADED
            ),
            previous_status=old_status,
            new_status=MedicalLeaveStatus.UNDER_REVIEW,
            actor_user=request.user,
            details=f"File: {leave_req.certificate_original_name}",
        )
        messages.success(request, "Medical certificate uploaded. Request is now Under Review.")
    else:
        for err in form.errors.get("certificate", []):
            messages.error(request, err)

    return redirect("attendance:medical_leave_detail", pk=leave_req.pk)


@login_required
def medical_leave_detail(request, pk):
    """View medical leave details, certificate link, and immutable audit log."""
    leave_req = get_object_or_404(
        MedicalLeaveRequest.objects.select_related(
            "student",
            "student__programme",
            "subject",
            "subject__department",
            "subject__department__hod",
            "attendance_record__session",
            "reviewed_by",
        ).prefetch_related("audit_logs"),
        pk=pk,
    )
    services.expire_overdue_medical_leaves(student=leave_req.student)
    leave_req.refresh_from_db()

    is_student_owner = request.user.is_student and getattr(request.user, "student_profile", None) == leave_req.student
    teacher = getattr(request.user, "teacher_profile", None)
    can_faculty_review = False
    is_authorized_viewer = request.user.is_admin_staff or is_student_owner

    if request.user.is_teacher and teacher is not None:
        if services.teacher_can_access_subject(
            teacher, leave_req.subject, leave_req.attendance_record.session.section
        ) or services.teacher_is_hod_for_leave(teacher, leave_req):
            is_authorized_viewer = True
        can_faculty_review = services.teacher_can_review_medical_leave(teacher, leave_req)

    if not is_authorized_viewer:
        raise PermissionDenied("You do not have permission to view this medical leave request.")

    can_decide = (request.user.is_admin_staff or can_faculty_review) and leave_req.status in (
        MedicalLeaveStatus.PENDING,
        MedicalLeaveStatus.UNDER_REVIEW,
    )

    return render(
        request,
        "attendance/medical_leave_detail.html",
        {
            "leave_req": leave_req,
            "is_student_owner": is_student_owner,
            "can_decide": can_decide,
            "cert_form": MedicalLeaveCertificateForm() if is_student_owner and leave_req.can_upload_certificate else None,
            "audit_logs": leave_req.audit_logs.all(),
        },
    )


@login_required
def medical_certificate_download(request, pk):
    """Securely stream a medical certificate only to authorized student, faculty/HOD, or admin."""
    leave_req = get_object_or_404(
        MedicalLeaveRequest.objects.select_related(
            "student", "subject", "subject__department", "attendance_record__session__section"
        ),
        pk=pk,
    )

    authorized = False
    if request.user.is_admin_staff:
        authorized = True
    elif request.user.is_student:
        student = getattr(request.user, "student_profile", None)
        authorized = bool(student and leave_req.student_id == student.id)
    elif request.user.is_teacher:
        teacher = getattr(request.user, "teacher_profile", None)
        if teacher:
            authorized = services.teacher_can_access_subject(
                teacher, leave_req.subject, leave_req.attendance_record.session.section
            ) or services.teacher_is_hod_for_leave(teacher, leave_req)

    if not authorized:
        raise PermissionDenied("You are not authorized to access this medical certificate.")

    if not leave_req.has_certificate:
        raise Http404("No medical certificate uploaded for this request.")

    try:
        file_handle = leave_req.certificate.open("rb")
    except FileNotFoundError as exc:
        raise Http404("Medical certificate file not found on server.") from exc

    filename = leave_req.certificate_original_name or Path(leave_req.certificate.name).name
    content_type, _ = mimetypes.guess_type(filename)
    response = FileResponse(file_handle, content_type=content_type or "application/octet-stream")
    response["Content-Disposition"] = f'inline; filename="{filename}"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


@teacher_or_admin_required
def medical_leave_manage(request):
    """Faculty / HOD / Admin review queue for Medical Leave Requests."""
    services.expire_overdue_medical_leaves()
    teacher = getattr(request.user, "teacher_profile", None)
    is_admin = request.user.is_admin_staff

    qs = MedicalLeaveRequest.objects.select_related(
        "student",
        "student__programme",
        "subject",
        "subject__department",
        "subject__department__hod",
        "attendance_record__session",
        "reviewed_by",
    ).order_by("-created_at")

    if not is_admin:
        if teacher is None:
            return render(request, "dashboard/teacher_no_profile.html")
        allowed_subjects = services.teacher_assigned_subjects(teacher)
        qs = qs.filter(Q(subject__in=allowed_subjects) | Q(subject__department__hod=teacher)).distinct()

    status_filter = request.GET.get("status", "").strip()
    if status_filter in {c[0] for c in MedicalLeaveStatus.choices}:
        qs = qs.filter(status=status_filter)

    rows = []
    for req in qs[:150]:
        can_decide = is_admin or services.teacher_can_review_medical_leave(teacher, req)
        rows.append({"req": req, "can_decide": can_decide})

    return render(
        request,
        "attendance/medical_leave_manage.html",
        {
            "rows": rows,
            "status_choices": MedicalLeaveStatus.choices,
            "selected_status": status_filter,
            "is_admin": is_admin,
            "policy": AttendancePolicy.get_solo(),
        },
    )


@teacher_or_admin_required
def medical_leave_decide(request, pk):
    """Approve or reject a medical leave request (enforcing subject/HOD & certificate rules)."""
    leave_req = get_object_or_404(
        MedicalLeaveRequest.objects.select_related(
            "student", "subject", "subject__department", "attendance_record__session"
        ),
        pk=pk,
    )
    if request.method != "POST":
        return redirect("attendance:medical_leave_detail", pk=leave_req.pk)

    services.expire_overdue_medical_leaves(student=leave_req.student)
    leave_req.refresh_from_db()

    teacher = getattr(request.user, "teacher_profile", None)
    decision = request.POST.get("decision", "").strip()
    rejection_reason = request.POST.get("rejection_reason", "").strip()

    try:
        if decision == "approve":
            services.approve_medical_leave(
                leave_request=leave_req, actor_user=request.user, actor_teacher=teacher
            )
            messages.success(
                request,
                f"Medical leave approved for {leave_req.student.usn} ({leave_req.subject.code}). Attendance updated to Medical Leave.",
            )
        elif decision == "reject":
            services.reject_medical_leave(
                leave_request=leave_req,
                rejection_reason=rejection_reason,
                actor_user=request.user,
                actor_teacher=teacher,
            )
            messages.warning(
                request,
                f"Medical leave rejected for {leave_req.student.usn}. Attendance remains Absent.",
            )
        else:
            messages.error(request, "Invalid decision action.")
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))

    next_url = request.POST.get("next") or ""
    if next_url == "queue":
        return redirect("attendance:medical_leave_manage")
    return redirect("attendance:medical_leave_detail", pk=leave_req.pk)


@admin_required
def attendance_policy_manage(request):
    """Administrator configuration of medical leave certificate deadlines and attendance rules."""
    policy = AttendancePolicy.get_solo()
    form = AttendancePolicyForm(request.POST or None, instance=policy)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Attendance & Medical Leave policy updated.")
        return redirect("attendance:policy_manage")
    return render(request, "attendance/policy_manage.html", {"form": form, "policy": policy})
