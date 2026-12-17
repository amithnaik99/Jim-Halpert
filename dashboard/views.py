"""Integrated role-based dashboards for CampusFlow (Students, Faculty, Administrators)."""

import json
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum
from django.shortcuts import redirect, render
from django.utils import timezone

from academics.models import Department, Programme, Subject
from accounts.decorators import admin_required, student_required, teacher_required
from accounts.models import StudentProfile, TeacherProfile
from assessments.models import PracticeTest, TestSubmission
from attendance.models import AttendanceAuditLog, AttendanceRecord, AttendanceSession, AttendanceStatus
from attendance.services import (
    get_shortage_report_rows,
    get_student_attendance_summary,
    get_student_today_schedule,
    get_teacher_today_schedule,
    teacher_assigned_classes,
    teacher_assigned_subjects,
)
from courses.models import (
    Course,
    CourseCompletion,
    CourseEnrolment,
    CoursePayment,
    CoursePaymentStatus,
    CourseRefundRequest,
    CourseRefundStatus,
    LearningMilestone,
)
from courses.services import get_module_access_map, get_seven_day_status
from documents.models import DocumentStatus, DocumentSubmission
from fees.models import FeeRecord, PaymentStatus, PaymentTransaction
from hostel.models import HostelBuilding, HostelComplaint, HostelRoom
from materials.models import StudyMaterial


@login_required
def home(request):
    """Send each role to its own dashboard."""
    user = request.user
    if user.is_superuser or user.is_admin_staff:
        return redirect("dashboard:admin")
    if user.is_teacher:
        return redirect("dashboard:teacher")
    return redirect("dashboard:student")


@student_required
def student_dashboard(request):
    """Clean, minimal Student Dashboard focused on today's classes, attendance, courses, and assessments."""
    student = getattr(request.user, "student_profile", None)
    if student is None:
        return render(request, "dashboard/student_no_profile.html")

    today = timezone.localdate()
    subjects = student.subjects.all()
    attendance_summary = get_student_attendance_summary(student)
    today_schedule = get_student_today_schedule(student, today)

    enrolments = list(
        CourseEnrolment.objects.filter(student=student, is_active=True)
        .select_related("course", "course__instructor", "course_completion", "learning_milestone")
        .prefetch_related("course__modules", "completions")
    )
    enrolled_courses = []
    pending_module_tests = []
    for enr in enrolments:
        milestone = get_seven_day_status(enr)
        enrolled_courses.append(
            {
                "enrolment": enr,
                "course": enr.course,
                "completed_count": enr.completed_modules_count,
                "total_count": enr.total_modules_count,
                "percentage": enr.completion_percentage,
                "is_completed": enr.is_completed,
                "completed_at": enr.completed_at,
                "milestone": milestone,
            }
        )
        # Collect unlocked module assessments not yet passed
        for row in get_module_access_map(enr):
            if row["is_unlocked"] and not row["is_passed"]:
                pending_module_tests.append(
                    {
                        "course": enr.course,
                        "module": row["module"],
                        "material_completed": row["material_completed"],
                        "attempts_remaining": row["attempts_remaining"],
                    }
                )

    upcoming_tests = PracticeTest.objects.filter(subject__in=subjects, is_published=True)[:4]
    submitted_test_ids = set(TestSubmission.objects.filter(student=student).values_list("practice_test_id", flat=True))

    return render(
        request,
        "dashboard/student.html",
        {
            "student": student,
            "today": today,
            "today_schedule": today_schedule,
            "attendance_summary": attendance_summary,
            "enrolled_courses": enrolled_courses,
            "pending_module_tests": pending_module_tests[:5],
            "upcoming_tests": upcoming_tests,
            "submitted_test_ids": submitted_test_ids,
        },
    )


@teacher_required
def teacher_dashboard(request):
    teacher = getattr(request.user, "teacher_profile", None)
    if teacher is None:
        return render(request, "dashboard/teacher_no_profile.html")

    today = timezone.localdate()
    subjects = list(teacher_assigned_subjects(teacher))
    assigned_classes = teacher_assigned_classes(teacher)
    today_schedule = get_teacher_today_schedule(teacher, today)

    class_summaries = []
    for subj, sec in assigned_classes[:8]:
        sess_count = AttendanceSession.objects.filter(subject=subj, section=sec).count()
        rec_qs = AttendanceRecord.objects.filter(session__subject=subj, session__section=sec)
        tot_rec = rec_qs.count()
        att_rec = rec_qs.filter(status__in=[AttendanceStatus.PRESENT, AttendanceStatus.ON_DUTY]).count()
        avg_rate = round((att_rec / tot_rec) * 100, 1) if tot_rec else None
        class_summaries.append(
            {
                "subject": subj,
                "section": sec,
                "sessions_count": sess_count,
                "avg_rate": avg_rate,
            }
        )

    managed_courses = list(
        Course.objects.filter(instructor=teacher)
        .select_related("subject")
        .annotate(
            module_count=Count("modules", distinct=True),
            enrolment_count=Count("enrolments", distinct=True),
        )
    )
    student_progress_rows = []
    for enr in (
        CourseEnrolment.objects.filter(course__instructor=teacher)
        .select_related("student", "course", "course_completion", "learning_milestone")
        .prefetch_related("course__modules", "completions")[:6]
    ):
        student_progress_rows.append(
            {
                "student": enr.student,
                "course": enr.course,
                "percentage": enr.completion_percentage,
                "completed": enr.completed_modules_count,
                "total": enr.total_modules_count,
                "is_completed": enr.is_completed,
                "has_milestone": bool(enr.fast_starter_milestone),
            }
        )

    recent_audit_logs = AttendanceAuditLog.objects.filter(changed_by_teacher=teacher).select_related("subject")[:5]
    submissions_to_review = TestSubmission.objects.filter(
        practice_test__published_by=teacher
    ).select_related("student", "practice_test")[:5]
    materials_count = StudyMaterial.objects.filter(uploaded_by=teacher).count()

    return render(
        request,
        "dashboard/teacher.html",
        {
            "teacher": teacher,
            "today": today,
            "subjects": subjects,
            "assigned_classes": assigned_classes,
            "today_schedule": today_schedule,
            "class_summaries": class_summaries,
            "managed_courses": managed_courses,
            "student_progress_rows": student_progress_rows,
            "recent_audit_logs": recent_audit_logs,
            "submissions_to_review": submissions_to_review,
            "materials_count": materials_count,
            "sessions_conducted": AttendanceSession.objects.filter(teacher=teacher).count(),
        },
    )


@admin_required
def admin_dashboard(request):
    total_students = StudentProfile.objects.count()
    total_teachers = TeacherProfile.objects.count()
    total_subjects = Subject.objects.filter(is_active=True).count()
    total_courses = Course.objects.filter(is_published=True).count()
    total_enrolments = CourseEnrolment.objects.filter(is_active=True).count()

    all_sessions = list(AttendanceSession.objects.all())
    total_sessions = len(all_sessions)
    locked_sessions_count = sum(1 for s in all_sessions if s.is_locked)
    audit_edits_count = AttendanceAuditLog.objects.exclude(previous_status="not_marked").count()

    total_att_records = AttendanceRecord.objects.count()
    present_att_records = AttendanceRecord.objects.filter(
        status__in=[AttendanceStatus.PRESENT, AttendanceStatus.ON_DUTY]
    ).count()
    overall_attendance_rate = round((present_att_records / total_att_records) * 100, 1) if total_att_records else 0.0

    shortage_rows = get_shortage_report_rows()
    shortage_student_count = len({r["student"].id for r in shortage_rows})

    all_enrolments = list(
        CourseEnrolment.objects.filter(is_active=True)
        .select_related("course_completion", "learning_milestone")
        .prefetch_related("course__modules", "completions")
    )
    completed_courses_count = CourseCompletion.objects.count()
    fast_starters_count = LearningMilestone.objects.count()
    avg_course_completion = (
        round(sum(e.completion_percentage for e in all_enrolments) / len(all_enrolments), 1)
        if all_enrolments
        else 0.0
    )

    course_revenue = CoursePayment.objects.filter(status=CoursePaymentStatus.SUCCESS).aggregate(s=Sum("amount"))[
        "s"
    ] or Decimal("0.00")
    course_payments_count = CoursePayment.objects.filter(status=CoursePaymentStatus.SUCCESS).count()

    att_prog_labels = []
    att_prog_rates = []
    for prog in Programme.objects.filter(is_active=True):
        recs = AttendanceRecord.objects.filter(session__subject__programme=prog)
        tot = recs.count()
        if tot > 0:
            att = recs.filter(status__in=[AttendanceStatus.PRESENT, AttendanceStatus.ON_DUTY]).count()
            att_prog_labels.append(prog.code)
            att_prog_rates.append(round((att / tot) * 100, 1))

    course_labels = []
    course_counts = []
    for c in Course.objects.filter(is_published=True).annotate(cnt=Count("enrolments")).order_by("-cnt")[:6]:
        course_labels.append(c.code)
        course_counts.append(c.cnt)

    fee_agg = FeeRecord.objects.aggregate(total=Sum("total_fees"), paid=Sum("paid_fees"))
    total_fee = fee_agg["total"] or Decimal("0.00")
    total_paid = fee_agg["paid"] or Decimal("0.00")
    pending_fee = total_fee - total_paid
    pending_docs = DocumentSubmission.objects.exclude(status=DocumentStatus.APPROVED).count()
    rooms = HostelRoom.objects.aggregate(beds=Sum("total_beds"), occupied=Sum("occupied_beds"))
    total_beds = rooms["beds"] or 0
    occupied = rooms["occupied"] or 0
    occupancy = round((occupied / total_beds) * 100) if total_beds else 0
    payments = PaymentTransaction.objects.filter(status=PaymentStatus.SUCCESS).select_related("student")[:5]

    programme_labels = []
    programme_paid = []
    programme_pending = []
    for prog in Programme.objects.filter(is_active=True):
        recs = FeeRecord.objects.filter(student__programme=prog).aggregate(t=Sum("total_fees"), p=Sum("paid_fees"))
        t = recs["t"] or 0
        p = recs["p"] or 0
        if t > 0 or p > 0:
            programme_labels.append(prog.code)
            programme_paid.append(float(p))
            programme_pending.append(float(t - p))

    return render(
        request,
        "dashboard/admin.html",
        {
            "total_students": total_students,
            "total_teachers": total_teachers,
            "total_subjects": total_subjects,
            "total_courses": total_courses,
            "total_enrolments": total_enrolments,
            "completed_courses_count": completed_courses_count,
            "fast_starters_count": fast_starters_count,
            "avg_course_completion": avg_course_completion,
            "course_revenue": course_revenue,
            "course_payments_count": course_payments_count,
            "total_sessions": total_sessions,
            "locked_sessions_count": locked_sessions_count,
            "audit_edits_count": audit_edits_count,
            "overall_attendance_rate": overall_attendance_rate,
            "shortage_rows": shortage_rows[:6],
            "shortage_total_alerts": len(shortage_rows),
            "shortage_student_count": shortage_student_count,
            "total_departments": Department.objects.filter(is_active=True).count(),
            "total_fee": total_fee,
            "total_paid": total_paid,
            "pending_fee": pending_fee,
            "pending_docs": pending_docs,
            "total_beds": total_beds,
            "occupied_beds": occupied,
            "occupancy": occupancy,
            "payments": payments,
            "open_complaints": HostelComplaint.objects.exclude(status="resolved").count(),
            "att_prog_labels_json": json.dumps(att_prog_labels),
            "att_prog_rates_json": json.dumps(att_prog_rates),
            "course_labels_json": json.dumps(course_labels),
            "course_counts_json": json.dumps(course_counts),
            "chart_labels": json.dumps(programme_labels),
            "chart_paid": json.dumps(programme_paid),
            "chart_pending": json.dumps(programme_pending),
            "buildings": HostelBuilding.objects.count(),
            "recent_students": StudentProfile.objects.order_by("-created_at")[:5],
        },
    )
