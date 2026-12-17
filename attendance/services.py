"""Domain services for timetable lookup, faculty authorization, 48h audit logging,
calendar generation, and 75% attendance analytics."""

import calendar
from collections import defaultdict
from datetime import date, timedelta

from django.db.models import Count, Q
from django.utils import timezone

from academics.models import Section, Subject, TeachingAssignment

from .models import (
    AttendanceAuditLog,
    AttendancePolicy,
    AttendanceRecord,
    AttendanceSession,
    AttendanceStatus,
    DayOfWeek,
    Holiday,
    MedicalLeaveAuditAction,
    MedicalLeaveAuditLog,
    MedicalLeaveRequest,
    MedicalLeaveStatus,
    TimetableSlot,
)

ATTENDANCE_THRESHOLD = 75


def teacher_assigned_subjects(teacher):
    """Return queryset of active Subjects assigned to the given TeacherProfile."""
    if teacher is None:
        return Subject.objects.none()
    return (
        Subject.objects.filter(
            is_active=True,
        )
        .filter(
            Q(assigned_teacher=teacher)
            | Q(assignments__teacher=teacher, assignments__is_active=True)
            | Q(timetable_slots__teacher=teacher, timetable_slots__is_active=True)
        )
        .select_related("programme", "department", "semester")
        .distinct()
        .order_by("programme__code", "semester__number", "code")
    )


def teacher_can_access_subject(teacher, subject, section=None):
    """Backend authorization check: verify faculty is assigned to subject (and optionally section)."""
    if teacher is None or subject is None:
        return False

    if subject.assigned_teacher_id == teacher.id:
        return True

    assign_qs = TeachingAssignment.objects.filter(teacher=teacher, subject=subject, is_active=True)
    if section is not None:
        if assign_qs.filter(Q(section=section) | Q(section__isnull=True)).exists():
            return True
    elif assign_qs.exists():
        return True

    slot_qs = TimetableSlot.objects.filter(teacher=teacher, subject=subject, is_active=True)
    if section is not None:
        return slot_qs.filter(section=section).exists()
    return slot_qs.exists()


def teacher_assigned_classes(teacher):
    """Return list of (subject, section) pairs the teacher handles."""
    if teacher is None:
        return []

    pairs = {}
    # From timetable slots
    slots = TimetableSlot.objects.filter(teacher=teacher, is_active=True).select_related(
        "subject", "section", "section__programme", "section__semester"
    )
    for slot in slots:
        pairs[(slot.subject_id, slot.section_id)] = (slot.subject, slot.section)

    # From explicit teaching assignments
    for ta in TeachingAssignment.objects.filter(teacher=teacher, is_active=True).select_related(
        "subject", "section", "subject__programme", "subject__semester"
    ):
        if ta.section is not None:
            pairs[(ta.subject_id, ta.section_id)] = (ta.subject, ta.section)
        else:
            for sec in Section.objects.filter(programme=ta.subject.programme, semester=ta.subject.semester):
                pairs.setdefault((ta.subject_id, sec.id), (ta.subject, sec))

    # From Subject.assigned_teacher
    for subj in Subject.objects.filter(assigned_teacher=teacher, is_active=True).select_related("programme", "semester"):
        for sec in Section.objects.filter(programme=subj.programme, semester=subj.semester):
            pairs.setdefault((subj.id, sec.id), (subj, sec))

    return sorted(pairs.values(), key=lambda pair: (pair[0].code, pair[1].name))


def calculate_attendance_metrics(
    present_count,
    on_duty_count,
    absent_count,
    planned_classes=45,
    medical_leave_count=0,
    count_medical_as_attended=False,
):
    """Compute attendance percentage and 75% recovery/shortage diagnostics.

    Both Present and On Duty count toward official attended classes.
    Medical leave is stored separately: by default (``count_medical_as_attended=False``),
    approved medical leave is NOT counted as physically attended classes unless
    configured otherwise in ``AttendancePolicy``.
    """
    attended = present_count + on_duty_count + (medical_leave_count if count_medical_as_attended else 0)
    total = present_count + on_duty_count + absent_count + medical_leave_count
    if total == 0:
        return {
            "present": 0,
            "on_duty": 0,
            "absent": 0,
            "medical_leave": 0,
            "attended": 0,
            "missed": 0,
            "total": 0,
            "percentage": None,
            "percentage_display": "—",
            "is_below_threshold": False,
            "classes_needed": 0,
            "safe_margin": 0,
            "planned_classes": planned_classes or 0,
            "remaining_planned": planned_classes or 0,
            "is_recoverable": True,
            "max_achievable_pct": None,
            "status_key": "none",
            "status_label": "No classes yet",
        }

    pct = round((attended / total) * 100, 1)
    is_below = (attended * 100) < (ATTENDANCE_THRESHOLD * total)  # exact integer check for < 75%

    classes_needed = 0
    safe_margin = 0
    remaining_planned = max(0, (planned_classes or 0) - total) if planned_classes else None
    is_recoverable = True
    max_achievable_pct = None

    if is_below:
        # Solve (attended + x) / (total + x) >= 0.75 => x >= 3*total - 4*attended
        classes_needed = max(1, 3 * total - 4 * attended)
        if remaining_planned is not None:
            is_recoverable = classes_needed <= remaining_planned
            denom = total + remaining_planned
            max_achievable_pct = round(((attended + remaining_planned) / denom) * 100, 1) if denom else 0.0
        status_key = "critical" if not is_recoverable or pct < 65 else "warning"
        status_label = "Critical Shortage" if status_key == "critical" else "Below 75%"
    else:
        # Solve (attended) / (total + m) >= 0.75 => m <= (4*attended - 3*total) // 3
        safe_margin = max(0, (4 * attended - 3 * total) // 3)
        status_key = "safe"
        status_label = "On Track"

    return {
        "present": present_count,
        "on_duty": on_duty_count,
        "absent": absent_count,
        "medical_leave": medical_leave_count,
        "attended": attended,
        "missed": absent_count,
        "total": total,
        "percentage": pct,
        "percentage_display": f"{pct:.1f}%",
        "is_below_threshold": is_below,
        "classes_needed": classes_needed,
        "safe_margin": safe_margin,
        "planned_classes": planned_classes or 0,
        "remaining_planned": remaining_planned,
        "is_recoverable": is_recoverable,
        "max_achievable_pct": max_achievable_pct,
        "status_key": status_key,
        "status_label": status_label,
    }


def get_student_attendance_summary(student):
    """Return subject-wise breakdown, overall stats, and active shortage alerts for a student.

    Note: Holiday dates are strictly excluded so holidays never count as conducted classes.
    Approved medical leave is tracked separately according to ``AttendancePolicy``.
    """
    expire_overdue_medical_leaves(student=student)
    policy = AttendancePolicy.get_solo()

    subjects = list(student.subjects.select_related("assigned_teacher", "semester", "department").order_by("code"))
    holiday_dates = set(Holiday.objects.filter(is_active=True).values_list("date", flat=True))

    # Aggregate attendance counts per subject for this student, excluding holidays
    agg_rows = (
        AttendanceRecord.objects.filter(student=student, session__subject__in=subjects)
        .exclude(session__date__in=holiday_dates)
        .values("session__subject_id", "status")
        .annotate(count=Count("id"))
    )
    counts_by_subject = defaultdict(
        lambda: {
            AttendanceStatus.PRESENT: 0,
            AttendanceStatus.ON_DUTY: 0,
            AttendanceStatus.ABSENT: 0,
            AttendanceStatus.MEDICAL_LEAVE: 0,
        }
    )
    for row in agg_rows:
        counts_by_subject[row["session__subject_id"]][row["status"]] = row["count"]

    subject_rows = []
    alerts = []
    overall_present = 0
    overall_on_duty = 0
    overall_absent = 0
    overall_ml = 0

    for subj in subjects:
        c = counts_by_subject[subj.id]
        p = c[AttendanceStatus.PRESENT]
        od = c[AttendanceStatus.ON_DUTY]
        ab = c[AttendanceStatus.ABSENT]
        ml = c[AttendanceStatus.MEDICAL_LEAVE]
        overall_present += p
        overall_on_duty += od
        overall_absent += ab
        overall_ml += ml

        metrics = calculate_attendance_metrics(
            p,
            od,
            ab,
            planned_classes=getattr(subj, "planned_classes", 45),
            medical_leave_count=ml,
            count_medical_as_attended=policy.count_approved_medical_leave_as_attended,
        )
        entry = {"subject": subj, **metrics}
        subject_rows.append(entry)
        if metrics["is_below_threshold"]:
            alerts.append(entry)

    overall = calculate_attendance_metrics(
        overall_present,
        overall_on_duty,
        overall_absent,
        planned_classes=0,
        medical_leave_count=overall_ml,
        count_medical_as_attended=policy.count_approved_medical_leave_as_attended,
    )
    return {
        "subjects": subject_rows,
        "alerts": alerts,
        "overall": overall,
        "policy": policy,
    }


def get_student_today_schedule(student, target_date=None):
    """Return today's timetable slots for the student enriched with today's attendance status."""
    if target_date is None:
        target_date = timezone.localdate()

    weekday = target_date.weekday()
    if student.section_id is None:
        return []

    slots = list(
        TimetableSlot.objects.filter(
            section_id=student.section_id,
            day_of_week=weekday,
            is_active=True,
        )
        .filter(Q(effective_date__isnull=True) | Q(effective_date=target_date))
        .select_related("subject", "teacher")
        .order_by("start_time")
    )
    if not slots:
        return []

    today_records = AttendanceRecord.objects.filter(
        student=student,
        session__date=target_date,
    ).select_related("session")

    by_slot_id = {}
    by_subject_id = {}
    for rec in today_records:
        if rec.session.timetable_slot_id:
            by_slot_id[rec.session.timetable_slot_id] = rec
        by_subject_id.setdefault(rec.session.subject_id, rec)

    schedule = []
    for slot in slots:
        rec = by_slot_id.get(slot.id) or by_subject_id.get(slot.subject_id)
        schedule.append(
            {
                "slot": slot,
                "record": rec,
                "status": rec.status if rec else "pending",
                "status_label": rec.get_status_display() if rec else "Not Marked Yet",
            }
        )
    return schedule


def get_student_upcoming_classes(student, start_date=None):
    """Return upcoming scheduled classes for the student (remaining today or tomorrow's classes)."""
    if start_date is None:
        start_date = timezone.localdate()
    if student.section_id is None:
        return []

    now_time = timezone.localtime().time()
    upcoming = []
    for offset in range(0, 3):
        day_date = start_date + timedelta(days=offset)
        weekday = day_date.weekday()
        if weekday > DayOfWeek.SATURDAY:
            continue
        qs = (
            TimetableSlot.objects.filter(section_id=student.section_id, day_of_week=weekday, is_active=True)
            .filter(Q(effective_date__isnull=True) | Q(effective_date=day_date))
            .select_related("subject", "teacher")
            .order_by("start_time")
        )
        if offset == 0:
            qs = qs.filter(end_time__gte=now_time)
        for slot in qs:
            upcoming.append({"date": day_date, "is_today": offset == 0, "slot": slot})
            if len(upcoming) >= 5:
                return upcoming
    return upcoming


def get_teacher_today_schedule(teacher, target_date=None):
    """Return today's teaching timetable for a faculty member with attendance-marked status."""
    if teacher is None:
        return []
    if target_date is None:
        target_date = timezone.localdate()

    weekday = target_date.weekday()
    slots = list(
        TimetableSlot.objects.filter(
            teacher=teacher,
            day_of_week=weekday,
            is_active=True,
        )
        .filter(Q(effective_date__isnull=True) | Q(effective_date=target_date))
        .select_related("subject", "section", "programme", "semester")
        .order_by("start_time")
    )
    if not slots:
        return []

    today_sessions = AttendanceSession.objects.filter(
        date=target_date,
        subject_id__in=[s.subject_id for s in slots],
    ).annotate(record_count=Count("records"))

    by_slot = {}
    by_subj_sec = {}
    for sess in today_sessions:
        if sess.timetable_slot_id:
            by_slot[sess.timetable_slot_id] = sess
        by_subj_sec[(sess.subject_id, sess.section_id)] = sess

    schedule = []
    for slot in slots:
        sess = by_slot.get(slot.id) or by_subj_sec.get((slot.subject_id, slot.section_id))
        schedule.append({"slot": slot, "session": sess, "is_marked": sess is not None})
    return schedule


def get_shortage_report_rows(programme_id=None, semester_id=None, subject_id=None):
    """Compute <75% attendance shortage rows across students for admin/analytics views."""
    from accounts.models import StudentProfile

    students = StudentProfile.objects.select_related("programme", "semester", "section").prefetch_related("subjects")
    if programme_id:
        students = students.filter(programme_id=programme_id)
    if semester_id:
        students = students.filter(semester_id=semester_id)

    holiday_dates = set(Holiday.objects.filter(is_active=True).values_list("date", flat=True))
    agg = (
        AttendanceRecord.objects.exclude(session__date__in=holiday_dates)
        .values("student_id", "session__subject_id", "status")
        .annotate(count=Count("id"))
    )
    if subject_id:
        agg = agg.filter(session__subject_id=subject_id)

    policy = AttendancePolicy.get_solo()
    counts = defaultdict(
        lambda: {
            AttendanceStatus.PRESENT: 0,
            AttendanceStatus.ON_DUTY: 0,
            AttendanceStatus.ABSENT: 0,
            AttendanceStatus.MEDICAL_LEAVE: 0,
        }
    )
    for row in agg:
        counts[(row["student_id"], row["session__subject_id"])][row["status"]] = row["count"]

    shortage_rows = []
    for stu in students:
        for subj in stu.subjects.all():
            if subject_id and subj.id != int(subject_id):
                continue
            c = counts[(stu.id, subj.id)]
            metrics = calculate_attendance_metrics(
                c[AttendanceStatus.PRESENT],
                c[AttendanceStatus.ON_DUTY],
                c[AttendanceStatus.ABSENT],
                planned_classes=getattr(subj, "planned_classes", 45),
                medical_leave_count=c[AttendanceStatus.MEDICAL_LEAVE],
                count_medical_as_attended=policy.count_approved_medical_leave_as_attended,
            )
            if metrics["total"] > 0 and metrics["is_below_threshold"]:
                shortage_rows.append({"student": stu, "subject": subj, **metrics})

    shortage_rows.sort(key=lambda r: (r["percentage"] if r["percentage"] is not None else 100.0, r["student"].usn))
    return shortage_rows


def create_audit_log_entry(
    *,
    session,
    student,
    previous_status,
    new_status,
    actor_user,
    actor_teacher=None,
    reason="",
):
    """Append an immutable AttendanceAuditLog entry without overwriting history."""
    actor_name = actor_teacher.full_name if actor_teacher else (actor_user.display_name if actor_user else "System")
    actor_code = (
        actor_teacher.employee_id if actor_teacher else (actor_user.username if actor_user else "SYSTEM")
    )
    return AttendanceAuditLog.objects.create(
        session=session,
        student=student,
        subject=session.subject,
        session_date=session.date,
        student_name=student.full_name,
        student_usn=student.usn,
        previous_status=previous_status,
        new_status=new_status,
        changed_by_teacher=actor_teacher,
        changed_by_user=actor_user,
        changed_by_name=actor_name,
        changed_by_id_code=actor_code,
        reason=(reason or "Attendance recorded").strip()[:255],
    )


def get_student_monthly_calendar(student, year, month):
    """Build monthly attendance calendar cells and click-to-inspect daily details from DB records.

    Colour rules:
    - GREEN: Present, On Duty, or Approved Medical Leave
    - RED: Absent or Rejected/Expired Medical Leave
    - BLACK: Pending Medical Leave request or Certificate Under Review
    - YELLOW: Holiday
    - NEUTRAL: No scheduled classes
    """
    expire_overdue_medical_leaves(student=student)

    first_day = date(year, month, 1)
    _, num_days = calendar.monthrange(year, month)
    last_day = date(year, month, num_days)

    holidays_map = {
        h.date: h
        for h in Holiday.objects.filter(is_active=True, date__gte=first_day, date__lte=last_day)
    }

    records = (
        AttendanceRecord.objects.filter(
            student=student,
            session__date__gte=first_day,
            session__date__lte=last_day,
        )
        .select_related("session__subject", "session__teacher", "session")
        .order_by("session__date", "session__session_label", "session__subject__code")
    )

    leave_requests = (
        MedicalLeaveRequest.objects.filter(
            student=student,
            leave_date__gte=first_day,
            leave_date__lte=last_day,
        )
        .order_by("created_at")
    )
    leave_by_record = {}
    for req in leave_requests:
        leave_by_record[req.attendance_record_id] = req

    records_by_date = defaultdict(list)
    for rec in records:
        records_by_date[rec.session.date].append(rec)

    cal = calendar.Calendar(firstweekday=6)  # Sunday first
    weeks = []
    day_details = {}
    today = timezone.localdate()

    for week in cal.monthdatescalendar(year, month):
        week_cells = []
        for d in week:
            in_month = d.month == month
            if not in_month:
                week_cells.append({"in_month": False, "date": d})
                continue

            iso = d.isoformat()
            holiday = holidays_map.get(d)
            day_recs = records_by_date.get(d, [])

            if holiday is not None:
                color = "yellow"
                badge_label = "Holiday"
                day_details[iso] = {
                    "date_display": d.strftime("%A, %d %B %Y"),
                    "type": "holiday",
                    "holiday_title": holiday.title,
                    "holiday_description": holiday.description,
                    "entries": [],
                }
            elif day_recs:
                entries = []
                has_green = False
                has_red = False
                has_black = False

                for r in day_recs:
                    req = leave_by_record.get(r.id)
                    req_info = None
                    if req:
                        req_info = {
                            "id": req.id,
                            "status": req.status,
                            "status_label": req.get_status_display(),
                            "has_certificate": req.has_certificate,
                            "can_upload_certificate": req.can_upload_certificate,
                            "rejection_reason": req.rejection_reason,
                        }

                    if req and req.status in (MedicalLeaveStatus.PENDING, MedicalLeaveStatus.UNDER_REVIEW):
                        has_black = True
                    elif r.status in (AttendanceStatus.PRESENT, AttendanceStatus.ON_DUTY, AttendanceStatus.MEDICAL_LEAVE) or (
                        req and req.status == MedicalLeaveStatus.APPROVED
                    ):
                        has_green = True
                    else:
                        has_red = True

                    has_active_leave = bool(
                        req and req.status in (MedicalLeaveStatus.PENDING, MedicalLeaveStatus.UNDER_REVIEW, MedicalLeaveStatus.APPROVED)
                    )
                    entries.append(
                        {
                            "record_id": r.id,
                            "subject_code": r.session.subject.code,
                            "subject_name": r.session.subject.name,
                            "session_label": r.session.session_label,
                            "status": r.status,
                            "status_label": r.get_status_display(),
                            "teacher": r.session.teacher.full_name if r.session.teacher else "—",
                            "topic": r.session.topic_covered or "—",
                            "can_apply_leave": r.status == AttendanceStatus.ABSENT and not has_active_leave,
                            "leave_request": req_info,
                        }
                    )

                if has_black:
                    color = "black"
                    badge_label = "Leave Pending"
                elif has_green and has_red:
                    color = "mixed"
                    badge_label = "Mixed"
                elif has_green:
                    color = "green"
                    badge_label = "Present / Approved"
                else:
                    color = "red"
                    badge_label = "Absent"

                day_details[iso] = {
                    "date_display": d.strftime("%A, %d %B %Y"),
                    "type": "classes",
                    "entries": entries,
                }
            else:
                color = "neutral"
                badge_label = ""
                day_details[iso] = {
                    "date_display": d.strftime("%A, %d %B %Y"),
                    "type": "neutral",
                    "entries": [],
                }

            week_cells.append(
                {
                    "in_month": True,
                    "date": d,
                    "iso": iso,
                    "day_num": d.day,
                    "is_today": d == today,
                    "color": color,
                    "badge_label": badge_label,
                    "record_count": len(day_recs),
                }
            )
        weeks.append(week_cells)

    prev_month_date = first_day - timedelta(days=1)
    next_month_date = last_day + timedelta(days=1)

    return {
        "year": year,
        "month": month,
        "month_label": first_day.strftime("%B %Y"),
        "prev_year": prev_month_date.year,
        "prev_month": prev_month_date.month,
        "next_year": next_month_date.year,
        "next_month": next_month_date.month,
        "weeks": weeks,
        "day_details": day_details,
    }


# ---------------------------------------------------------------------------
# Medical Leave Services (Security, Deadlines, Approvals & Audit)
# ---------------------------------------------------------------------------

def log_medical_leave_audit(
    *,
    leave_request,
    action,
    previous_status="",
    new_status="",
    actor_user=None,
    actor_name="",
    actor_role="",
    details="",
):
    """Append an immutable MedicalLeaveAuditLog entry."""
    if not actor_name:
        actor_name = actor_user.display_name if actor_user else "System"
    if not actor_role:
        actor_role = actor_user.get_role_display() if actor_user else "System"
    return MedicalLeaveAuditLog.objects.create(
        leave_request=leave_request,
        action=action,
        previous_status=previous_status,
        new_status=new_status,
        actor_user=actor_user,
        actor_name=actor_name[:150],
        actor_role=actor_role[:40],
        details=(details or "")[:255],
    )


def validate_certificate_file(uploaded_file, max_size_mb=5):
    """Validate uploaded medical certificate extension, file size, and magic-byte signature."""
    from pathlib import Path

    from django.core.exceptions import ValidationError

    if uploaded_file is None:
        return

    ext = Path(uploaded_file.name).suffix.lower()
    if ext not in {".pdf", ".jpg", ".jpeg", ".png"}:
        raise ValidationError("Only PDF, JPG, or PNG medical certificates are allowed.")

    max_bytes = max_size_mb * 1024 * 1024
    if uploaded_file.size > max_bytes:
        raise ValidationError(f"Certificate file size must not exceed {max_size_mb} MB.")

    pos = uploaded_file.tell()
    uploaded_file.seek(0)
    header = uploaded_file.read(16)
    uploaded_file.seek(pos)

    if ext == ".pdf" and not header.startswith(b"%PDF"):
        raise ValidationError("Invalid PDF file signature.")
    elif ext in {".jpg", ".jpeg"} and not header.startswith(b"\xff\xd8\xff"):
        raise ValidationError("Invalid JPEG image file signature.")
    elif ext == ".png" and not header.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValidationError("Invalid PNG image file signature.")


def expire_overdue_medical_leaves(student=None):
    """Automatically mark pending medical leave requests without a certificate as EXPIRED once past deadline."""
    from django.db import transaction

    now = timezone.now()
    qs = MedicalLeaveRequest.objects.filter(
        status=MedicalLeaveStatus.PENDING,
        certificate_deadline__lt=now,
    ).select_related("attendance_record", "attendance_record__session", "student")

    if student is not None:
        qs = qs.filter(student=student)

    expired_count = 0
    for req in qs:
        if req.has_certificate:
            continue
        with transaction.atomic():
            old_status = req.status
            req.status = MedicalLeaveStatus.EXPIRED
            req.save(update_fields=["status", "updated_at"])

            rec = req.attendance_record
            if rec.status != AttendanceStatus.ABSENT:
                old_rec_status = rec.status
                rec.status = AttendanceStatus.ABSENT
                rec.save(update_fields=["status"])
                create_audit_log_entry(
                    session=rec.session,
                    student=req.student,
                    previous_status=old_rec_status,
                    new_status=AttendanceStatus.ABSENT,
                    actor_user=None,
                    actor_teacher=None,
                    reason=f"Medical leave #{req.pk} expired without certificate",
                )

            log_medical_leave_audit(
                leave_request=req,
                action=MedicalLeaveAuditAction.EXPIRED,
                previous_status=old_status,
                new_status=MedicalLeaveStatus.EXPIRED,
                actor_user=None,
                actor_name="System Scheduler",
                actor_role="System",
                details="Certificate deadline expired; attendance remains Absent.",
            )
            expired_count += 1
    return expired_count


def teacher_is_hod_for_leave(teacher, leave_request):
    """Return True if teacher is the HOD of the subject's department."""
    if teacher is None or leave_request is None:
        return False
    dept = leave_request.subject.department
    return bool(dept and dept.hod_id == teacher.id)


def teacher_can_review_medical_leave(teacher, leave_request):
    """Backend authorization check for faculty/HOD reviewing a MedicalLeaveRequest."""
    if teacher is None or leave_request is None:
        return False

    if teacher_is_hod_for_leave(teacher, leave_request):
        return True

    # Exceptional / post-48h requests require HOD (or admin) approval
    policy = AttendancePolicy.get_solo()
    if policy.route_exceptional_to_hod and leave_request.requires_hod_approval:
        return False

    return teacher_can_access_subject(
        teacher, leave_request.subject, leave_request.attendance_record.session.section
    )


def approve_medical_leave(*, leave_request, actor_user, actor_teacher=None):
    """Approve a verified medical leave request and update attendance to Medical Leave."""
    from django.core.exceptions import PermissionDenied, ValidationError
    from django.db import transaction

    if not leave_request.has_certificate:
        raise ValidationError("Cannot approve a medical leave request without an uploaded certificate.")

    if leave_request.status not in (MedicalLeaveStatus.PENDING, MedicalLeaveStatus.UNDER_REVIEW):
        raise ValidationError(f"Only Pending or Under Review requests can be approved (current: {leave_request.get_status_display()}).")

    policy = AttendancePolicy.get_solo()
    if not actor_user.is_admin_staff:
        if actor_teacher is None or not teacher_can_review_medical_leave(actor_teacher, leave_request):
            raise PermissionDenied(
                "You are not authorized to approve this medical leave request (subject/HOD restriction)."
            )
    elif policy.route_exceptional_to_hod and leave_request.requires_hod_approval and leave_request.subject.department.hod_id:
        # Admin can oversee, or HOD approves exceptional requests
        pass

    now = timezone.now()
    with transaction.atomic():
        old_leave_status = leave_request.status
        leave_request.status = MedicalLeaveStatus.APPROVED
        leave_request.reviewed_by = actor_teacher
        leave_request.reviewed_by_user = actor_user
        leave_request.reviewed_at = now
        leave_request.rejection_reason = ""
        leave_request.save(
            update_fields=["status", "reviewed_by", "reviewed_by_user", "reviewed_at", "rejection_reason", "updated_at"]
        )

        rec = leave_request.attendance_record
        old_att_status = rec.status
        if old_att_status != AttendanceStatus.MEDICAL_LEAVE:
            rec.status = AttendanceStatus.MEDICAL_LEAVE
            rec.remarks = f"Approved Medical Leave #{leave_request.pk}"
            rec.save(update_fields=["status", "remarks"])

            create_audit_log_entry(
                session=rec.session,
                student=leave_request.student,
                previous_status=old_att_status,
                new_status=AttendanceStatus.MEDICAL_LEAVE,
                actor_user=actor_user,
                actor_teacher=actor_teacher,
                reason=f"Approved Medical Leave Request #{leave_request.pk}",
            )

        log_medical_leave_audit(
            leave_request=leave_request,
            action=MedicalLeaveAuditAction.APPROVED,
            previous_status=old_leave_status,
            new_status=MedicalLeaveStatus.APPROVED,
            actor_user=actor_user,
            details="Medical leave verified and approved.",
        )
        log_medical_leave_audit(
            leave_request=leave_request,
            action=MedicalLeaveAuditAction.ATTENDANCE_UPDATED,
            previous_status=old_att_status,
            new_status=AttendanceStatus.MEDICAL_LEAVE,
            actor_user=actor_user,
            details=f"Session {rec.session.date} attendance updated to Medical Leave.",
        )


def reject_medical_leave(*, leave_request, rejection_reason, actor_user, actor_teacher=None):
    """Reject a medical leave request with an explicit reason and ensure attendance stays Absent."""
    from django.core.exceptions import PermissionDenied, ValidationError
    from django.db import transaction

    reason = (rejection_reason or "").strip()
    if not reason:
        raise ValidationError("A rejection reason is required.")

    if leave_request.status not in (MedicalLeaveStatus.PENDING, MedicalLeaveStatus.UNDER_REVIEW):
        raise ValidationError(f"Only Pending or Under Review requests can be rejected (current: {leave_request.get_status_display()}).")

    if not actor_user.is_admin_staff:
        if actor_teacher is None or not teacher_can_review_medical_leave(actor_teacher, leave_request):
            raise PermissionDenied("You are not authorized to reject this medical leave request.")

    now = timezone.now()
    with transaction.atomic():
        old_leave_status = leave_request.status
        leave_request.status = MedicalLeaveStatus.REJECTED
        leave_request.rejection_reason = reason
        leave_request.reviewed_by = actor_teacher
        leave_request.reviewed_by_user = actor_user
        leave_request.reviewed_at = now
        leave_request.save(
            update_fields=["status", "rejection_reason", "reviewed_by", "reviewed_by_user", "reviewed_at", "updated_at"]
        )

        rec = leave_request.attendance_record
        if rec.status != AttendanceStatus.ABSENT:
            old_att_status = rec.status
            rec.status = AttendanceStatus.ABSENT
            rec.save(update_fields=["status"])
            create_audit_log_entry(
                session=rec.session,
                student=leave_request.student,
                previous_status=old_att_status,
                new_status=AttendanceStatus.ABSENT,
                actor_user=actor_user,
                actor_teacher=actor_teacher,
                reason=f"Rejected Medical Leave Request #{leave_request.pk}",
            )

        log_medical_leave_audit(
            leave_request=leave_request,
            action=MedicalLeaveAuditAction.REJECTED,
            previous_status=old_leave_status,
            new_status=MedicalLeaveStatus.REJECTED,
            actor_user=actor_user,
            details=f"Rejected: {reason}",
        )
