"""Comprehensive tests for Timetable, Attendance, 48-Hour Lock, Audit Log & Student Calendar (PS 19A)."""

import io
from datetime import date, time, timedelta

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from academics.models import Programme, Section, Semester, Subject
from accounts.models import StudentProfile, TeacherProfile, User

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
from .services import (
    calculate_attendance_metrics,
    expire_overdue_medical_leaves,
    get_student_attendance_summary,
    get_student_monthly_calendar,
)


class AttendanceAndTimetableTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_campusflow", stdout=io.StringIO())
        cls.admin = User.objects.get(username="admin")
        cls.t1_user = User.objects.get(username="T1001")
        cls.t2_user = User.objects.get(username="T1002")
        cls.t3_user = User.objects.get(username="T1003")
        cls.t1 = TeacherProfile.objects.get(user=cls.t1_user)
        cls.t2 = TeacherProfile.objects.get(user=cls.t2_user)
        cls.t3 = TeacherProfile.objects.get(user=cls.t3_user)
        cls.student_user = User.objects.get(username="CF22CS01")
        cls.student = StudentProfile.objects.get(user=cls.student_user)

        cls.cse = Programme.objects.get(code="CSE")
        cls.cse_sem3 = Semester.objects.get(programme=cls.cse, number=3)
        cls.cse_sec_a = Section.objects.get(programme=cls.cse, semester=cls.cse_sem3, name="A")
        cls.cse_sec_b = Section.objects.get(programme=cls.cse, semester=cls.cse_sem3, name="B")
        cls.subj_cs31 = Subject.objects.get(code="22CS31", programme=cls.cse)
        cls.subj_ai31 = Subject.objects.get(code="22AI31", programme__code="AIML")

    def test_75_percent_calculation_and_recoverability(self):
        m = calculate_attendance_metrics(present_count=5, on_duty_count=1, absent_count=4, planned_classes=40)
        self.assertEqual(m["attended"], 6)
        self.assertEqual(m["total"], 10)
        self.assertEqual(m["percentage"], 60.0)
        self.assertTrue(m["is_below_threshold"])
        self.assertEqual(m["classes_needed"], 6)
        self.assertTrue(m["is_recoverable"])

        crit = calculate_attendance_metrics(present_count=10, on_duty_count=0, absent_count=28, planned_classes=40)
        self.assertTrue(crit["is_below_threshold"])
        self.assertFalse(crit["is_recoverable"])
        self.assertEqual(crit["status_key"], "critical")

        safe = calculate_attendance_metrics(present_count=8, on_duty_count=1, absent_count=1, planned_classes=40)
        self.assertFalse(safe["is_below_threshold"])
        self.assertEqual(safe["safe_margin"], 2)

    def test_timetable_conflict_prevention(self):
        faculty_clash = TimetableSlot(
            programme=self.cse,
            semester=self.cse_sem3,
            section=self.cse_sec_b,
            subject=self.subj_cs31,
            teacher=self.t1,
            classroom="Block C - 105",
            day_of_week=DayOfWeek.MONDAY,
            start_time=time(9, 30),
            end_time=time(10, 30),
        )
        with self.assertRaises(ValidationError) as ctx:
            faculty_clash.full_clean()
        self.assertIn("Faculty conflict", str(ctx.exception))

        room_clash = TimetableSlot(
            programme=self.cse,
            semester=self.cse_sem3,
            section=self.cse_sec_b,
            subject=self.subj_cs31,
            teacher=self.t3,
            classroom="block a - 301",
            day_of_week=DayOfWeek.MONDAY,
            start_time=time(9, 0),
            end_time=time(10, 0),
        )
        with self.assertRaises(ValidationError) as ctx:
            room_clash.full_clean()
        self.assertIn("Classroom conflict", str(ctx.exception))

        section_clash = TimetableSlot(
            programme=self.cse,
            semester=self.cse_sem3,
            section=self.cse_sec_a,
            subject=self.subj_cs31,
            teacher=self.t3,
            classroom="Block Z - 999",
            day_of_week=DayOfWeek.MONDAY,
            start_time=time(9, 0),
            end_time=time(9, 45),
        )
        with self.assertRaises(ValidationError) as ctx:
            section_clash.full_clean()
        self.assertIn("Section conflict", str(ctx.exception))

    def test_faculty_restricted_to_assigned_subjects(self):
        self.client.force_login(self.t1_user)
        aiml_sec_a = Section.objects.get(programme__code="AIML", semester__number=3, name="A")
        response = self.client.get(
            reverse("attendance:mark_attendance"),
            {"subject": self.subj_ai31.pk, "section": aiml_sec_a.pk},
        )
        self.assertEqual(response.status_code, 403)

    def test_attendance_editable_within_48h_and_audit_logged(self):
        """Scenarios 7 & 9: Attendance can be edited within 48 hours and every change is logged immutably."""
        self.client.force_login(self.t1_user)
        today = timezone.localdate()
        # Use a unique date/label within 48 hours (yesterday)
        recent_date = today - timedelta(days=1)
        if Holiday.objects.filter(date=recent_date, is_active=True).exists():
            recent_date = today

        session_label = "EditWindow-10:00"
        payload = {
            "subject_id": self.subj_cs31.pk,
            "section_id": self.cse_sec_a.pk,
            "date": recent_date.isoformat(),
            "session_label": session_label,
            "topic_covered": "Graphs",
            f"status_{self.student.id}": AttendanceStatus.ABSENT,
        }
        resp = self.client.post(reverse("attendance:mark_attendance"), payload)
        self.assertEqual(resp.status_code, 302)

        session = AttendanceSession.objects.get(
            subject=self.subj_cs31, section=self.cse_sec_a, date=recent_date, session_label=session_label
        )
        self.assertFalse(session.is_locked)
        rec = AttendanceRecord.objects.get(session=session, student=self.student)
        self.assertEqual(rec.status, AttendanceStatus.ABSENT)

        # Initial marking created 1 audit log
        initial_logs = AttendanceAuditLog.objects.filter(session=session, student=self.student)
        self.assertEqual(initial_logs.count(), 1)
        self.assertEqual(initial_logs.first().previous_status, "not_marked")
        self.assertEqual(initial_logs.first().new_status, AttendanceStatus.ABSENT)

        # Modify within 48 hours (requires reason)
        edit_payload = {
            "topic_covered": "Graphs & BFS",
            "modification_reason": "Student submitted medical certificate",
            f"status_{rec.id}": AttendanceStatus.ON_DUTY,
            f"remarks_{rec.id}": "Medical OD",
        }
        edit_resp = self.client.post(reverse("attendance:session_detail", args=[session.pk]), edit_payload)
        self.assertRedirects(edit_resp, reverse("attendance:session_detail", args=[session.pk]))

        rec.refresh_from_db()
        self.assertEqual(rec.status, AttendanceStatus.ON_DUTY)

        # Audit log now has 2 immutable entries (previous entry preserved!)
        all_logs = list(AttendanceAuditLog.objects.filter(session=session, student=self.student).order_by("id"))
        self.assertEqual(len(all_logs), 2)
        self.assertEqual(all_logs[0].previous_status, "not_marked")
        self.assertEqual(all_logs[1].previous_status, AttendanceStatus.ABSENT)
        self.assertEqual(all_logs[1].new_status, AttendanceStatus.ON_DUTY)
        self.assertEqual(all_logs[1].reason, "Student submitted medical certificate")

    def test_attendance_locked_after_48_hours_for_faculty_and_admin(self):
        """Scenario 8: Attendance cannot be edited after 48 hours by faculty OR administrators."""
        old_date = timezone.localdate() - timedelta(days=4)
        session = AttendanceSession.objects.create(
            subject=self.subj_cs31,
            section=self.cse_sec_a,
            teacher=self.t1,
            date=old_date,
            session_label="OldSession-09:00",
        )
        rec = AttendanceRecord.objects.create(session=session, student=self.student, status=AttendanceStatus.ABSENT)
        self.assertTrue(session.is_locked)

        edit_payload = {
            "topic_covered": "Bypass attempt",
            "modification_reason": "Trying to edit old session",
            f"status_{rec.id}": AttendanceStatus.PRESENT,
        }

        # Faculty blocked (403)
        self.client.force_login(self.t1_user)
        fac_resp = self.client.post(reverse("attendance:session_detail", args=[session.pk]), edit_payload)
        self.assertEqual(fac_resp.status_code, 403)

        # Admin ALSO blocked (403) — cannot bypass 48-hour rule through ordinary editing
        self.client.force_login(self.admin)
        adm_resp = self.client.post(reverse("attendance:session_detail", args=[session.pk]), edit_payload)
        self.assertEqual(adm_resp.status_code, 403)

        rec.refresh_from_db()
        self.assertEqual(rec.status, AttendanceStatus.ABSENT)

    def test_student_calendar_colors_and_holiday_excluded_from_calculations(self):
        """Scenarios 10 & 11: Calendar shows Green/Red/Yellow and holidays are excluded from attendance totals."""
        # Pick a clean future/unused month (e.g. next year Jan) for deterministic calendar check
        target_year, target_month = 2027, 1
        d_present = date(target_year, target_month, 6)
        d_absent = date(target_year, target_month, 7)
        d_holiday = date(target_year, target_month, 8)

        Holiday.objects.create(date=d_holiday, title="Test Holiday", is_active=True)

        s1 = AttendanceSession.objects.create(
            subject=self.subj_cs31, section=self.cse_sec_a, teacher=self.t1, date=d_present, session_label="Cal-1"
        )
        AttendanceRecord.objects.create(session=s1, student=self.student, status=AttendanceStatus.PRESENT)

        s2 = AttendanceSession.objects.create(
            subject=self.subj_cs31, section=self.cse_sec_a, teacher=self.t1, date=d_absent, session_label="Cal-2"
        )
        AttendanceRecord.objects.create(session=s2, student=self.student, status=AttendanceStatus.ABSENT)

        # Even if a session record exists on a holiday date, holidays must NOT count as conducted classes
        before_summary = get_student_attendance_summary(self.student)
        before_total = before_summary["overall"]["total"]

        s_hol = AttendanceSession.objects.create(
            subject=self.subj_cs31, section=self.cse_sec_a, teacher=self.t1, date=d_holiday, session_label="Cal-Hol"
        )
        AttendanceRecord.objects.create(session=s_hol, student=self.student, status=AttendanceStatus.ABSENT)

        after_summary = get_student_attendance_summary(self.student)
        self.assertEqual(before_total, after_summary["overall"]["total"])

        cal = get_student_monthly_calendar(self.student, target_year, target_month)
        cells = {c["iso"]: c for w in cal["weeks"] for c in w if c.get("in_month")}
        self.assertEqual(cells[d_present.isoformat()]["color"], "green")
        self.assertEqual(cells[d_absent.isoformat()]["color"], "red")
        self.assertEqual(cells[d_holiday.isoformat()]["color"], "yellow")
        self.assertEqual(cells[date(target_year, target_month, 12).isoformat()]["color"], "neutral")

        # Verify student calendar page renders 200 OK
        self.client.force_login(self.student_user)
        resp = self.client.get(reverse("attendance:my_attendance"), {"year": target_year, "month": target_month})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "January 2027")

    def test_admin_audit_and_locked_views(self):
        self.client.force_login(self.admin)
        for name in [
            "attendance:audit_log",
            "attendance:locked_sessions",
            "attendance:holiday_manage",
            "attendance:admin_reports",
            "attendance:medical_leave_manage",
            "attendance:policy_manage",
        ]:
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 200, name)

    def test_medical_leave_lifecycle_security_and_calendar_colors(self):
        """Full workflow: submit -> black calendar -> upload cert -> secure download -> approve -> green calendar + separate ML count."""
        target_year, target_month = 2027, 2
        d_abs = date(target_year, target_month, 10)
        # Keep session within 48h? No, future date is within 48h; let's use yesterday for 48h-valid faculty approval
        recent_date = timezone.localdate() - timedelta(days=1)
        if Holiday.objects.filter(date=recent_date, is_active=True).exists():
            recent_date = timezone.localdate()

        sess = AttendanceSession.objects.create(
            subject=self.subj_cs31,
            section=self.cse_sec_a,
            teacher=self.t1,
            date=recent_date,
            session_label="ML-Test-Slot",
        )
        rec = AttendanceRecord.objects.create(session=sess, student=self.student, status=AttendanceStatus.ABSENT)

        # Remove any pre-existing sessions on d_abs if any, we test calendar on recent_date's month or d_abs
        self.client.force_login(self.student_user)

        # 1. Submit medical leave WITHOUT certificate -> Pending
        apply_resp = self.client.post(
            reverse("attendance:medical_leave_apply"),
            {"record_id": rec.pk, "reason": "High fever"},
        )
        leave_req = MedicalLeaveRequest.objects.get(attendance_record=rec)
        self.assertRedirects(apply_resp, reverse("attendance:medical_leave_detail", args=[leave_req.pk]))
        self.assertEqual(leave_req.status, MedicalLeaveStatus.PENDING)
        self.assertFalse(leave_req.has_certificate)

        # Calendar color on recent_date should now be BLACK (pending)
        cal_pending = get_student_monthly_calendar(self.student, recent_date.year, recent_date.month)
        cells_p = {c["iso"]: c for w in cal_pending["weeks"] for c in w if c.get("in_month")}
        self.assertEqual(cells_p[recent_date.isoformat()]["color"], "black")

        # 2. Faculty CANNOT approve without a certificate
        self.client.force_login(self.t1_user)
        self.client.post(reverse("attendance:medical_leave_decide", args=[leave_req.pk]), {"decision": "approve"})
        leave_req.refresh_from_db()
        self.assertEqual(leave_req.status, MedicalLeaveStatus.PENDING)

        # 3. Student attempts invalid executable upload -> rejected; valid PDF upload -> Under Review
        self.client.force_login(self.student_user)
        bad_file = SimpleUploadedFile("bad.exe", b"MZ-not-a-pdf", content_type="application/octet-stream")
        self.client.post(
            reverse("attendance:medical_leave_upload_certificate", args=[leave_req.pk]),
            {"certificate": bad_file},
        )
        leave_req.refresh_from_db()
        self.assertFalse(leave_req.has_certificate)

        good_pdf = SimpleUploadedFile("doctor_note.pdf", b"%PDF-1.4\nValid Medical Note\n", content_type="application/pdf")
        self.client.post(
            reverse("attendance:medical_leave_upload_certificate", args=[leave_req.pk]),
            {"certificate": good_pdf},
        )
        leave_req.refresh_from_db()
        self.assertTrue(leave_req.has_certificate)
        self.assertEqual(leave_req.status, MedicalLeaveStatus.UNDER_REVIEW)

        # 4. Security check: unrelated student & unassigned faculty get 403 on certificate download; student cannot decide
        other_student = User.objects.get(username="CF22CS02")
        self.client.force_login(other_student)
        self.assertEqual(
            self.client.get(reverse("attendance:medical_certificate_download", args=[leave_req.pk])).status_code,
            403,
        )
        self.client.force_login(self.t2_user)  # T1002 does NOT teach 22CS31 and is not CSE HOD
        self.assertEqual(
            self.client.get(reverse("attendance:medical_certificate_download", args=[leave_req.pk])).status_code,
            403,
        )
        self.client.force_login(self.student_user)
        self.assertEqual(
            self.client.post(
                reverse("attendance:medical_leave_decide", args=[leave_req.pk]), {"decision": "approve"}
            ).status_code,
            403,
        )

        # 5. Measure attended count before approval (default policy: medical leave does NOT count as physically attended)
        before_summary = get_student_attendance_summary(self.student)
        before_attended = before_summary["overall"]["attended"]

        # Authorized faculty T1001 downloads cert (200) and approves
        self.client.force_login(self.t1_user)
        cert_resp = self.client.get(reverse("attendance:medical_certificate_download", args=[leave_req.pk]))
        self.assertEqual(cert_resp.status_code, 200)
        cert_resp.close()

        self.client.post(reverse("attendance:medical_leave_decide", args=[leave_req.pk]), {"decision": "approve"})
        leave_req.refresh_from_db()
        rec.refresh_from_db()
        self.assertEqual(leave_req.status, MedicalLeaveStatus.APPROVED)
        self.assertEqual(rec.status, AttendanceStatus.MEDICAL_LEAVE)

        # Verify physically attended count did NOT automatically increase under default policy
        after_summary = get_student_attendance_summary(self.student)
        self.assertEqual(before_attended, after_summary["overall"]["attended"])
        self.assertGreaterEqual(after_summary["overall"]["medical_leave"], 1)

        # Verify configurable policy: when admin enables count_approved_medical_leave_as_attended=True, attended increases
        policy = AttendancePolicy.get_solo()
        policy.count_approved_medical_leave_as_attended = True
        policy.save()
        policy_summary = get_student_attendance_summary(self.student)
        self.assertGreater(policy_summary["overall"]["attended"], before_attended)
        policy.count_approved_medical_leave_as_attended = False
        policy.save()

        # Verify audit logs captured submit, upload, approval, and attendance update
        actions = set(MedicalLeaveAuditLog.objects.filter(leave_request=leave_req).values_list("action", flat=True))
        self.assertTrue(
            {
                MedicalLeaveAuditAction.SUBMITTED,
                MedicalLeaveAuditAction.CERTIFICATE_UPLOADED,
                MedicalLeaveAuditAction.APPROVED,
                MedicalLeaveAuditAction.ATTENDANCE_UPDATED,
            }.issubset(actions)
        )

    def test_medical_leave_deadline_expiry_rejection_and_hod_routing(self):
        """Test automatic certificate expiry, faculty rejection (RED), and post-48h HOD routing."""
        # Post-48h session on 22CS32 (taught by T1003 in CSE dept whose HOD is T1001)
        subj_cs32 = Subject.objects.get(code="22CS32", programme=self.cse)
        old_date = timezone.localdate() - timedelta(days=5)
        old_sess = AttendanceSession.objects.create(
            subject=subj_cs32, section=self.cse_sec_a, teacher=self.t3, date=old_date, session_label="HOD-Test"
        )
        old_rec = AttendanceRecord.objects.create(session=old_sess, student=self.student, status=AttendanceStatus.ABSENT)
        self.assertTrue(old_sess.is_locked)

        # Student submits medical leave with certificate -> routed to HOD because >48h
        self.client.force_login(self.student_user)
        cert = SimpleUploadedFile("cert.png", b"\x89PNG\r\n\x1a\nFakePNG", content_type="image/png")
        self.client.post(
            reverse("attendance:medical_leave_apply"),
            {"record_id": old_rec.pk, "reason": "Hospitalization", "certificate": cert},
        )
        hod_req = MedicalLeaveRequest.objects.get(attendance_record=old_rec)
        self.assertTrue(hod_req.is_exceptional_hod)

        # Ordinary subject teacher T1003 CANNOT approve post-48h exceptional request (403)
        self.client.force_login(self.t3_user)
        self.assertEqual(
            self.client.post(
                reverse("attendance:medical_leave_decide", args=[hod_req.pk]), {"decision": "approve"}
            ).status_code,
            403,
        )

        # Department HOD (T1001) CAN reject with reason
        self.client.force_login(self.t1_user)
        self.client.post(
            reverse("attendance:medical_leave_decide", args=[hod_req.pk]),
            {"decision": "reject", "rejection_reason": "Incomplete hospital stamp"},
        )
        hod_req.refresh_from_db()
        old_rec.refresh_from_db()
        self.assertEqual(hod_req.status, MedicalLeaveStatus.REJECTED)
        self.assertEqual(old_rec.status, AttendanceStatus.ABSENT)

        # Expiry test: overdue Pending request without certificate expires automatically
        exp_sess = AttendanceSession.objects.create(
            subject=self.subj_cs31, section=self.cse_sec_a, teacher=self.t1, date=date(2027, 3, 4), session_label="Exp-1"
        )
        exp_rec = AttendanceRecord.objects.create(session=exp_sess, student=self.student, status=AttendanceStatus.ABSENT)
        exp_req = MedicalLeaveRequest.objects.create(
            student=self.student,
            attendance_record=exp_rec,
            subject=self.subj_cs31,
            leave_date=date(2027, 3, 4),
            reason="Headache",
            certificate_deadline=timezone.now() - timedelta(hours=2),
            status=MedicalLeaveStatus.PENDING,
        )
        expire_overdue_medical_leaves(student=self.student)
        exp_req.refresh_from_db()
        self.assertEqual(exp_req.status, MedicalLeaveStatus.EXPIRED)
        self.assertEqual(exp_rec.status, AttendanceStatus.ABSENT)

        # Calendar color on 2027-03-04 (expired / absent) must be RED
        cal = get_student_monthly_calendar(self.student, 2027, 3)
        cells = {c["iso"]: c for w in cal["weeks"] for c in w if c.get("in_month")}
        self.assertEqual(cells["2027-03-04"]["color"], "red")
