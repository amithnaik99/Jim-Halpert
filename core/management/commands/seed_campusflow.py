"""Seed CampusFlow with integrated XYZ College Of Engineering academic, attendance,
calendar, payment, sequential module test, and milestone demo data.

Idempotent: safe to run repeatedly.
"""

import json
import uuid
from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from academics.models import (
    AcademicScheme,
    AdmissionBatch,
    Department,
    Programme,
    Section,
    Semester,
    Subject,
    SubjectType,
    TeachingAssignment,
)
from accounts.constants import Role
from accounts.models import StudentProfile, TeacherProfile
from attendance.models import (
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
from attendance.services import log_medical_leave_audit
from core.models import InstitutionConfig
from courses.models import (
    Course,
    CourseCategory,
    CourseCompletion,
    CourseEnrolment,
    CourseModule,
    CoursePayment,
    CoursePaymentMethod,
    CoursePaymentStatus,
    DifficultyLevel,
    LearningMilestone,
    ModuleCompletion,
    ModuleQuestion,
    ModuleResource,
    ModuleTestAttempt,
    ResourceType,
)
from courses.services import (
    evaluate_automatic_course_completion,
    evaluate_seven_day_milestone,
    get_or_create_certificate,
)
from fees.models import FeeRecord
from hostel.models import HostelBuilding
from notifications.models import Notification, NotificationAudience, NotificationCategory

User = get_user_model()


class Command(BaseCommand):
    help = "Seed CampusFlow for XYZ College Of Engineering."

    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write(self.style.MIGRATE_HEADING("Seeding CampusFlow (XYZ College Of Engineering)..."))

        self._cleanup_legacy_branding()
        call_command("seed_nhce", stdout=self.stdout)

        departments = {d.code: d for d in Department.objects.all()}
        programmes = {p.code: p for p in Programme.objects.all()}
        scheme = AcademicScheme.objects.get(name="2022 Scheme")
        batch = AdmissionBatch.objects.get(name="2022-2026")

        faculty = self._seed_faculty(departments)
        subjects = self._seed_extra_subjects(programmes, departments, scheme, faculty)
        students = self._seed_demo_students(programmes, scheme, batch)
        self._seed_holidays()
        slots = self._seed_timetables(programmes, subjects, faculty)
        self._seed_attendance_sessions(slots, students)
        self._seed_medical_leaves(departments, students)
        self._seed_courses(programmes, subjects, faculty, students)
        self._seed_campusflow_notifications()

        self.stdout.write(self.style.SUCCESS("CampusFlow demo dataset ready!"))
        self.stdout.write("")
        self.stdout.write("Demo Accounts:")
        self.stdout.write("  Admin   : admin / CampusFlow@123")
        self.stdout.write("  Faculty : T1001 / CampusFlow@123  |  T1002 / CampusFlow@123  |  T1003 / CampusFlow@123")
        self.stdout.write("  Student : CF22CS01 / CampusFlow@123  |  CF22CS02 / CampusFlow@123  |  CF22AI01 / CampusFlow@123")

    def _cleanup_legacy_branding(self):
        config = InstitutionConfig.get_solo()
        config.name = "XYZ College Of Engineering"
        config.short_name = "XYZCE"
        config.app_name = "CampusFlow"
        config.tagline = "Smart Academic & Learning Management Platform"
        config.address = "Bengaluru, Karnataka, India"
        config.save()

        # Replace any leftover legacy hostel/notification strings in existing DB
        for old_name, new_name in [("NHCE Boys Hostel", "XYZ Boys Hostel"), ("NHCE Girls Hostel", "XYZ Girls Hostel")]:
            if not HostelBuilding.objects.filter(name=new_name).exists():
                HostelBuilding.objects.filter(name=old_name).update(name=new_name)
            else:
                HostelBuilding.objects.filter(name=old_name).delete()
        Notification.objects.filter(title="Welcome to NHCE Digital Campus").update(
            title="Welcome to CampusFlow — XYZ College Of Engineering"
        )

        # Ensure admin & T1001 accept CampusFlow@123 cleanly
        for uname in ("admin", "T1001"):
            u = User.objects.filter(username=uname).first()
            if u:
                u.set_password("CampusFlow@123")
                u.save(update_fields=["password"])

    def _seed_faculty(self, departments):
        t1 = TeacherProfile.objects.get(employee_id="T1001")
        t1.full_name = "Dr. Kavitha Rao"
        t1.designation = "Associate Professor"
        t1.email = "kavitha.r@xyzce.edu.in"
        t1.save(update_fields=["full_name", "designation", "email"])

        specs = [
            ("T1002", "Prof. Arvind Kulkarni", "Assistant Professor", "AIML", "arvind.k@xyzce.edu.in"),
            ("T1003", "Dr. Meenakshi Iyer", "Professor & Head", "ECE", "meenakshi.i@xyzce.edu.in"),
        ]
        result = {"T1001": t1}
        for emp_id, full_name, desig, dept_code, email in specs:
            user, created = User.objects.get_or_create(
                username=emp_id,
                defaults={
                    "role": Role.TEACHER,
                    "first_name": full_name.split()[0],
                    "last_name": " ".join(full_name.split()[1:]),
                    "email": email,
                },
            )
            if created:
                user.set_password("CampusFlow@123")
                user.save()
            prof, _ = TeacherProfile.objects.get_or_create(
                employee_id=emp_id,
                defaults={
                    "user": user,
                    "full_name": full_name,
                    "designation": desig,
                    "department": departments.get(dept_code),
                    "email": email,
                },
            )
            result[emp_id] = prof

        # Assign HODs for exceptional medical leave routing
        for dept_code, emp_id in [("CSE", "T1001"), ("AIML", "T1002"), ("ECE", "T1003")]:
            dept = departments.get(dept_code)
            if dept and dept.hod_id != result[emp_id].id:
                dept.hod = result[emp_id]
                dept.save(update_fields=["hod"])

        return result

    def _seed_extra_subjects(self, programmes, departments, scheme, faculty):
        cse = programmes["CSE"]
        aiml = programmes["AIML"]
        cse_sem3 = Semester.objects.get(programme=cse, number=3)
        aiml_sem3 = Semester.objects.get(programme=aiml, number=3)

        extra = [
            ("22CS34", "Operating Systems", cse, departments["CSE"], cse_sem3, 4, SubjectType.THEORY, faculty["T1001"], 40),
            ("22CS35", "Discrete Mathematics & Graph Theory", cse, departments["CSE"], cse_sem3, 3, SubjectType.THEORY, faculty["T1002"], 40),
            ("22AI34", "Python for Data Science", aiml, departments["AIML"], aiml_sem3, 3, SubjectType.THEORY, faculty["T1002"], 40),
        ]
        for code, name, prog, dept, sem, credits, stype, teacher, planned in extra:
            subj, _ = Subject.objects.get_or_create(
                code=code,
                programme=prog,
                scheme=scheme,
                batch=None,
                defaults={
                    "name": name,
                    "department": dept,
                    "semester": sem,
                    "credits": credits,
                    "planned_classes": planned,
                    "subject_type": stype,
                    "assigned_teacher": teacher,
                },
            )
            TeachingAssignment.objects.get_or_create(
                teacher=teacher, subject=subj, section=None, academic_year="2025-26"
            )

        s_ade = Subject.objects.get(code="22CS32", programme=cse, scheme=scheme)
        s_ade.assigned_teacher = faculty["T1003"]
        s_ade.planned_classes = 36
        s_ade.save(update_fields=["assigned_teacher", "planned_classes"])
        TeachingAssignment.objects.filter(subject=s_ade).exclude(teacher=faculty["T1003"]).delete()
        TeachingAssignment.objects.get_or_create(teacher=faculty["T1003"], subject=s_ade, section=None, academic_year="2025-26")

        for code in ("22AI31", "22AI32", "22AIL33"):
            s = Subject.objects.get(code=code, programme=aiml, scheme=scheme)
            s.assigned_teacher = faculty["T1002"]
            s.planned_classes = 40
            s.save(update_fields=["assigned_teacher", "planned_classes"])
            TeachingAssignment.objects.filter(subject=s).exclude(teacher=faculty["T1002"]).delete()
            TeachingAssignment.objects.get_or_create(teacher=faculty["T1002"], subject=s, section=None, academic_year="2025-26")

        return {
            "22CS31": Subject.objects.get(code="22CS31", programme=cse, scheme=scheme),
            "22CS32": s_ade,
            "22CSL33": Subject.objects.get(code="22CSL33", programme=cse, scheme=scheme),
            "22CS34": Subject.objects.get(code="22CS34", programme=cse, scheme=scheme),
            "22CS35": Subject.objects.get(code="22CS35", programme=cse, scheme=scheme),
            "22AI31": Subject.objects.get(code="22AI31", programme=aiml, scheme=scheme),
            "22AI32": Subject.objects.get(code="22AI32", programme=aiml, scheme=scheme),
            "22AIL33": Subject.objects.get(code="22AIL33", programme=aiml, scheme=scheme),
            "22AI34": Subject.objects.get(code="22AI34", programme=aiml, scheme=scheme),
        }

    def _seed_demo_students(self, programmes, scheme, batch):
        cse_subj_codes = ["22CS31", "22CS32", "22CSL33", "22CS34", "22CS35"]
        aiml_subj_codes = ["22AI31", "22AI32", "22AIL33", "22AI34"]

        demo_specs = [
            ("CF22CS01", "Rohan Verma", "CSE", "CSE", 3, "A", cse_subj_codes, Decimal("185000"), Decimal("145000")),
            ("CF22CS02", "Ananya Reddy", "CSE", "CSE", 3, "A", cse_subj_codes, Decimal("185000"), Decimal("185000")),
            ("CF22AI01", "Kabir Menon", "AIML", "AI & ML", 3, "A", aiml_subj_codes, Decimal("195000"), Decimal("120000")),
        ]

        students = {}
        for usn, name, prog_code, branch, sem_num, sec_name, codes, total_fee, paid_fee in demo_specs:
            prog = programmes[prog_code]
            sem = Semester.objects.get(programme=prog, number=sem_num)
            sec = Section.objects.get(programme=prog, semester=sem, name=sec_name)
            user, created = User.objects.get_or_create(
                username=usn,
                defaults={
                    "role": Role.STUDENT,
                    "must_change_password": False,
                    "first_name": name.split()[0],
                    "last_name": " ".join(name.split()[1:]),
                    "email": f"{usn.lower()}@xyzce.edu.in",
                },
            )
            if created:
                user.set_password("CampusFlow@123")
                user.save()
            profile, _ = StudentProfile.objects.get_or_create(
                usn=usn,
                defaults={
                    "user": user,
                    "full_name": name,
                    "email": f"{usn.lower()}@xyzce.edu.in",
                    "programme": prog,
                    "department": prog.department,
                    "branch": branch,
                    "academic_scheme": scheme,
                    "admission_batch": batch,
                    "academic_year": "2025-26",
                    "semester": sem,
                    "section": sec,
                },
            )
            subj_qs = Subject.objects.filter(code__in=codes, programme=prog, scheme=scheme)
            profile.subjects.set(subj_qs)
            FeeRecord.objects.get_or_create(
                student=profile,
                defaults={"total_fees": total_fee, "paid_fees": paid_fee, "academic_year": "2025-26"},
            )
            students[usn] = profile

        for usn in ("1XY22CS900", "1NH22CS900"):
            stu = StudentProfile.objects.filter(usn=usn).first()
            if stu:
                stu.subjects.set(Subject.objects.filter(code__in=cse_subj_codes, programme=programmes["CSE"], scheme=scheme))
                students[usn] = stu
        for usn in ("1XY22AI901", "1NH22AI901"):
            stu = StudentProfile.objects.filter(usn=usn).first()
            if stu:
                stu.subjects.set(Subject.objects.filter(code__in=aiml_subj_codes, programme=programmes["AIML"], scheme=scheme))
                students[usn] = stu

        return students

    def _seed_holidays(self):
        today = timezone.localdate()
        # Ensure two realistic holidays in the current month (not today) for calendar visual
        for day_num, title, desc in [
            (5, "Academic Foundation Day", "XYZ College Of Engineering foundation day holiday."),
            (25, "Institute Holiday", "Scheduled campus holiday — no classes conducted."),
        ]:
            h_date = date(today.year, today.month, day_num)
            if h_date == today:
                h_date = date(today.year, today.month, day_num - 1 if day_num > 1 else 2)
            Holiday.objects.get_or_create(
                date=h_date,
                defaults={"title": title, "description": desc, "is_active": True},
            )

    def _seed_timetables(self, programmes, subjects, faculty):
        cse = programmes["CSE"]
        aiml = programmes["AIML"]
        cse_sem3 = Semester.objects.get(programme=cse, number=3)
        cse_sec_a = Section.objects.get(programme=cse, semester=cse_sem3, name="A")
        aiml_sem3 = Semester.objects.get(programme=aiml, number=3)
        aiml_sec_a = Section.objects.get(programme=aiml, semester=aiml_sem3, name="A")

        schedule = [
            (cse, cse_sem3, cse_sec_a, subjects["22CS31"], faculty["T1001"], "Block A - 301", DayOfWeek.MONDAY, time(9, 0), time(10, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS32"], faculty["T1003"], "Block A - 301", DayOfWeek.MONDAY, time(10, 0), time(11, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS34"], faculty["T1001"], "Block A - 301", DayOfWeek.MONDAY, time(11, 15), time(12, 15)),
            (aiml, aiml_sem3, aiml_sec_a, subjects["22AI31"], faculty["T1002"], "Block B - 204", DayOfWeek.MONDAY, time(9, 0), time(10, 0)),
            (aiml, aiml_sem3, aiml_sec_a, subjects["22AI32"], faculty["T1002"], "Block B - 204", DayOfWeek.MONDAY, time(10, 0), time(11, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS35"], faculty["T1002"], "Block A - 301", DayOfWeek.TUESDAY, time(9, 0), time(10, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS31"], faculty["T1001"], "Block A - 301", DayOfWeek.TUESDAY, time(10, 0), time(11, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CSL33"], faculty["T1001"], "CS Lab 1", DayOfWeek.TUESDAY, time(14, 0), time(16, 0)),
            (aiml, aiml_sem3, aiml_sec_a, subjects["22AI34"], faculty["T1002"], "Block B - 204", DayOfWeek.TUESDAY, time(11, 15), time(12, 15)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS32"], faculty["T1003"], "Block A - 301", DayOfWeek.WEDNESDAY, time(9, 0), time(10, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS34"], faculty["T1001"], "Block A - 301", DayOfWeek.WEDNESDAY, time(10, 0), time(11, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS35"], faculty["T1002"], "Block A - 301", DayOfWeek.WEDNESDAY, time(11, 15), time(12, 15)),
            (aiml, aiml_sem3, aiml_sec_a, subjects["22AIL33"], faculty["T1002"], "AI Lab 2", DayOfWeek.WEDNESDAY, time(14, 0), time(16, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS31"], faculty["T1001"], "Block A - 301", DayOfWeek.THURSDAY, time(9, 0), time(10, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS32"], faculty["T1003"], "Block A - 301", DayOfWeek.THURSDAY, time(10, 0), time(11, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS34"], faculty["T1001"], "Block A - 301", DayOfWeek.THURSDAY, time(11, 15), time(12, 15)),
            (aiml, aiml_sem3, aiml_sec_a, subjects["22AI31"], faculty["T1002"], "Block B - 204", DayOfWeek.THURSDAY, time(14, 0), time(15, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS35"], faculty["T1002"], "Block A - 301", DayOfWeek.FRIDAY, time(9, 0), time(10, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS31"], faculty["T1001"], "Block A - 301", DayOfWeek.FRIDAY, time(10, 0), time(11, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS32"], faculty["T1003"], "Block A - 301", DayOfWeek.FRIDAY, time(11, 15), time(12, 15)),
            (aiml, aiml_sem3, aiml_sec_a, subjects["22AI32"], faculty["T1002"], "Block B - 204", DayOfWeek.FRIDAY, time(14, 0), time(15, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS34"], faculty["T1001"], "Block A - 301", DayOfWeek.SATURDAY, time(9, 0), time(10, 0)),
            (cse, cse_sem3, cse_sec_a, subjects["22CS35"], faculty["T1002"], "Block A - 301", DayOfWeek.SATURDAY, time(10, 0), time(11, 0)),
            (aiml, aiml_sem3, aiml_sec_a, subjects["22AI34"], faculty["T1002"], "Block B - 204", DayOfWeek.SATURDAY, time(11, 15), time(12, 15)),
        ]

        created_slots = []
        for prog, sem, sec, subj, teacher, room, day, st, et in schedule:
            slot, _ = TimetableSlot.objects.get_or_create(
                section=sec,
                day_of_week=day,
                start_time=st,
                end_time=et,
                defaults={
                    "programme": prog,
                    "semester": sem,
                    "subject": subj,
                    "teacher": teacher,
                    "classroom": room,
                    "academic_year": "2025-26",
                },
            )
            created_slots.append(slot)
        return created_slots

    def _seed_attendance_sessions(self, slots, students):
        holiday_dates = set(Holiday.objects.filter(is_active=True).values_list("date", flat=True))
        today = timezone.localdate()

        if not AttendanceSession.objects.exists():
            cse_students = [students[u] for u in ("CF22CS01", "CF22CS02", "1XY22CS900", "1NH22CS900") if u in students]
            aiml_students = [students[u] for u in ("CF22AI01", "1XY22AI901", "1NH22AI901") if u in students]

            session_counter = 0
            for days_ago in range(21, 0, -1):
                d = today - timedelta(days=days_ago)
                if d.weekday() > DayOfWeek.SATURDAY or d in holiday_dates:
                    continue
                day_slots = [s for s in slots if s.day_of_week == d.weekday()]
                for slot in day_slots:
                    session_counter += 1
                    sess = AttendanceSession.objects.create(
                        subject=slot.subject,
                        section=slot.section,
                        timetable_slot=slot,
                        teacher=slot.teacher,
                        date=d,
                        session_label=slot.session_label_default,
                        topic_covered=f"{slot.subject.name} — Unit {(session_counter % 4) + 1}",
                    )
                    roster = cse_students if slot.programme.code == "CSE" else aiml_students
                    for stu in roster:
                        if stu.usn == "CF22CS01":
                            if slot.subject.code == "22CS32":
                                status = AttendanceStatus.PRESENT if (session_counter % 3 == 0) else AttendanceStatus.ABSENT
                            elif slot.subject.code == "22CS34":
                                status = AttendanceStatus.ON_DUTY if (session_counter % 5 == 0) else (
                                    AttendanceStatus.PRESENT if (session_counter % 2 == 0) else AttendanceStatus.ABSENT
                                )
                            else:
                                status = AttendanceStatus.ABSENT if (session_counter % 9 == 0) else AttendanceStatus.PRESENT
                        elif stu.usn == "CF22AI01" and slot.subject.code == "22AI32":
                            status = AttendanceStatus.PRESENT if (session_counter % 3 != 0) else AttendanceStatus.ABSENT
                        else:
                            status = AttendanceStatus.ON_DUTY if (session_counter % 11 == 0) else (
                                AttendanceStatus.ABSENT if (session_counter % 8 == 0) else AttendanceStatus.PRESENT
                            )
                        AttendanceRecord.objects.create(session=sess, student=stu, status=status)

            today_slots = [s for s in slots if s.day_of_week == today.weekday()]
            if today_slots and today not in holiday_dates:
                first = today_slots[0]
                sess = AttendanceSession.objects.create(
                    subject=first.subject,
                    section=first.section,
                    timetable_slot=first,
                    teacher=first.teacher,
                    date=today,
                    session_label=first.session_label_default,
                    topic_covered=f"{first.subject.name} — Live Session Review",
                )
                roster = cse_students if first.programme.code == "CSE" else aiml_students
                for stu in roster:
                    AttendanceRecord.objects.create(session=sess, student=stu, status=AttendanceStatus.PRESENT)

        # Ensure audit logs exist for recent sessions
        if not AttendanceAuditLog.objects.exists():
            recent_sessions = AttendanceSession.objects.select_related("subject", "teacher", "teacher__user").order_by("-date")[:5]
            for idx, sess in enumerate(recent_sessions):
                for rec in sess.records.select_related("student").all():
                    AttendanceAuditLog.objects.create(
                        session=sess,
                        student=rec.student,
                        subject=sess.subject,
                        session_date=sess.date,
                        student_name=rec.student.full_name,
                        student_usn=rec.student.usn,
                        previous_status="not_marked",
                        new_status=rec.status,
                        changed_by_teacher=sess.teacher,
                        changed_by_user=sess.teacher.user if sess.teacher else None,
                        changed_by_name=sess.teacher.full_name if sess.teacher else "Faculty",
                        changed_by_id_code=sess.teacher.employee_id if sess.teacher else "FAC",
                        reason="Initial attendance marking",
                    )
                    if idx == 0 and rec.student.usn == "CF22CS01":
                        # Add one illustrative modification entry within 48 hours
                        AttendanceAuditLog.objects.create(
                            session=sess,
                            student=rec.student,
                            subject=sess.subject,
                            session_date=sess.date,
                            student_name=rec.student.full_name,
                            student_usn=rec.student.usn,
                            previous_status=AttendanceStatus.ABSENT,
                            new_status=rec.status,
                            changed_by_teacher=sess.teacher,
                            changed_by_user=sess.teacher.user if sess.teacher else None,
                            changed_by_name=sess.teacher.full_name if sess.teacher else "Faculty",
                            changed_by_id_code=sess.teacher.employee_id if sess.teacher else "FAC",
                            reason="Verified hackathon duty letter",
                        )

    def _seed_medical_leaves(self, departments, students):
        AttendancePolicy.get_solo()
        stu = students.get("CF22CS01")
        if not stu or MedicalLeaveRequest.objects.filter(student=stu).exists():
            return

        absent_recs = list(
            AttendanceRecord.objects.filter(student=stu, status=AttendanceStatus.ABSENT)
            .select_related("session__subject", "session__teacher")
            .order_by("-session__date")[:2]
        )
        now = timezone.now()
        if absent_recs:
            # 1. Under Review medical leave with a sample private PDF certificate (shows BLACK on calendar)
            rec1 = absent_recs[0]
            req1 = MedicalLeaveRequest.objects.create(
                student=stu,
                attendance_record=rec1,
                subject=rec1.session.subject,
                leave_date=rec1.session.date,
                reason="Viral fever and doctor advised 1 day bed rest.",
                certificate_deadline=now + timedelta(days=4),
                status=MedicalLeaveStatus.UNDER_REVIEW,
                is_exceptional_hod=rec1.session.is_locked,
            )
            req1.certificate.save("medical_cert_demo.pdf", ContentFile(b"%PDF-1.4\n%CampusFlow Demo Medical Certificate\n"), save=False)
            req1.certificate_original_name = "medical_cert_demo.pdf"
            req1.certificate_uploaded_at = now
            req1.save()
            log_medical_leave_audit(
                leave_request=req1,
                action=MedicalLeaveAuditAction.SUBMITTED,
                previous_status="",
                new_status=MedicalLeaveStatus.PENDING,
                actor_user=stu.user,
                details="Initial medical leave submission",
            )
            log_medical_leave_audit(
                leave_request=req1,
                action=MedicalLeaveAuditAction.CERTIFICATE_UPLOADED,
                previous_status=MedicalLeaveStatus.PENDING,
                new_status=MedicalLeaveStatus.UNDER_REVIEW,
                actor_user=stu.user,
                details="Uploaded certificate: medical_cert_demo.pdf",
            )

        if len(absent_recs) > 1:
            # 2. Pending request without certificate yet
            rec2 = absent_recs[1]
            req2 = MedicalLeaveRequest.objects.create(
                student=stu,
                attendance_record=rec2,
                subject=rec2.session.subject,
                leave_date=rec2.session.date,
                reason="Dental procedure appointment.",
                certificate_deadline=now + timedelta(days=3),
                status=MedicalLeaveStatus.PENDING,
                is_exceptional_hod=rec2.session.is_locked,
            )
            log_medical_leave_audit(
                leave_request=req2,
                action=MedicalLeaveAuditAction.SUBMITTED,
                previous_status="",
                new_status=MedicalLeaveStatus.PENDING,
                actor_user=stu.user,
                details="Awaiting medical certificate upload",
            )

    def _seed_courses(self, programmes, subjects, faculty, students):
        cse = programmes["CSE"]
        aiml = programmes["AIML"]

        course_specs = [
            {
                "code": "CF-DSA-101",
                "title": "Mastering Data Structures & Algorithms",
                "short_description": "Visual problem solving for stacks, queues, trees, graphs, and complexity analysis.",
                "description": "Structured companion course aligned with Data Structures and Applications (22CS31).",
                "learning_objectives": (
                    "Analyze time and space complexity using Big-O notation\n"
                    "Implement stacks, queues, linked lists, and binary search trees\n"
                    "Apply graph traversal algorithms (BFS/DFS) to real problems"
                ),
                "category": CourseCategory.CORE_ACADEMIC,
                "level": DifficultyLevel.INTERMEDIATE,
                "price": Decimal("999.00"),
                "instructor": faculty["T1001"],
                "subject": subjects["22CS31"],
                "programme": cse,
                "semester_number": 3,
                "duration_hours": 18,
                "max_seats": 120,
                "modules": [
                    (
                        "Asymptotic Complexity & Arrays",
                        "Big-O, Omega, Theta, and contiguous array memory layouts.",
                        "Time complexity measures how runtime grows with input size n. Big-O gives the asymptotic upper bound, Omega gives the lower bound, and Theta gives a tight bound. Contiguous arrays support O(1) random access by index offset, while dynamic resizing takes O(1) amortized time.",
                        45,
                        [("Complexity Cheat Sheet", ResourceType.LINK, "https://www.bigocheatsheet.com/")],
                        [
                            ("Which asymptotic notation represents a tight upper and lower bound?", "Big-O", "Big-Omega", "Big-Theta", "Little-o", "C", "Theta bounds growth from both above and below."),
                            ("What is the worst-case time complexity of accessing an element by index in an array?", "O(1)", "O(log n)", "O(n)", "O(n log n)", "A", "Arrays allow constant-time direct offset indexing."),
                            ("What is the time complexity of binary search on a sorted array of size n?", "O(n)", "O(log n)", "O(1)", "O(n^2)", "B", "Binary search halves the search interval each step."),
                            ("Which growth rate grows the fastest for large n?", "O(n log n)", "O(n^2)", "O(2^n)", "O(n)", "C", "Exponential growth dominates polynomial growth."),
                        ],
                    ),
                    (
                        "Stacks, Queues & Linked Lists",
                        "LIFO/FIFO structures, postfix evaluation, and pointer chains.",
                        "A Stack follows Last-In-First-Out (LIFO) with push/pop in O(1). A Queue follows First-In-First-Out (FIFO) with enqueue/dequeue in O(1). Linked lists store nodes dynamically with O(1) insertion at head.",
                        60,
                        [("Visualgo List & Stack Lab", ResourceType.LAB, "https://visualgo.net/en/list")],
                        [
                            ("Which data structure follows the LIFO principle?", "Queue", "Stack", "Binary Heap", "Hash Table", "B", "Stacks pop the most recently pushed item."),
                            ("Which data structure is best suited for Breadth-First Search (BFS)?", "Stack", "Queue", "Trie", "Disjoint Set", "B", "BFS explores vertices level by level using a FIFO queue."),
                            ("Inserting a new node at the beginning of a singly linked list takes:", "O(1)", "O(log n)", "O(n)", "O(n^2)", "A", "Updating the head pointer takes constant time."),
                            ("Converting infix expressions to postfix is commonly implemented using a:", "Queue", "Stack", "Graph", "AVL Tree", "B", "Operator precedence is tracked with a stack."),
                        ],
                    ),
                    (
                        "Trees, Heaps & BST Operations",
                        "Tree traversals, Binary Search Trees, and balanced AVL trees.",
                        "In a Binary Search Tree (BST), left subtree keys are smaller and right subtree keys are larger. Inorder traversal of a BST yields keys in sorted ascending order.",
                        65,
                        [("BST Visualizer", ResourceType.LAB, "https://visualgo.net/en/bst")],
                        [
                            ("Which traversal of a Binary Search Tree produces keys in sorted ascending order?", "Preorder", "Inorder", "Postorder", "Level-order", "B", "Inorder visits Left, Root, Right."),
                            ("What is the height of a balanced binary tree with n nodes?", "O(n)", "O(log n)", "O(1)", "O(n^2)", "B", "Balanced trees maintain logarithmic height."),
                            ("In a max-heap, the largest element is always located at the:", "Leaf node", "Root", "Middle index", "Rightmost leaf", "B", "Max-heap invariant keeps the maximum at the root."),
                            ("What is the maximum balance factor magnitude allowed in an AVL tree node?", "0", "1", "2", "3", "B", "AVL trees allow balance factors of -1, 0, or +1."),
                        ],
                    ),
                    (
                        "Graph Algorithms & Shortest Paths",
                        "BFS, DFS, adjacency lists, and Dijkstra's shortest path.",
                        "Graphs represent vertices and edges. Adjacency lists use O(V + E) space. Dijkstra's algorithm computes shortest paths in graphs with non-negative edge weights.",
                        60,
                        [("Graph Traversal Visualizer", ResourceType.SLIDES, "https://visualgo.net/en/dfsbfs")],
                        [
                            ("What is the space complexity of an adjacency list for V vertices and E edges?", "O(V^2)", "O(V + E)", "O(E^2)", "O(1)", "B", "Each vertex and edge is stored proportionally."),
                            ("Dijkstra's algorithm requires edge weights to be:", "Negative", "Non-negative", "Equal to 1", "Prime numbers", "B", "Negative edges break Dijkstra's greedy relaxation."),
                            ("Which traversal uses recursion or an explicit stack?", "BFS", "DFS", "Prim's", "Counting Sort", "B", "Depth-First Search explores as deep as possible via a stack."),
                            ("A connected undirected graph with V vertices and no cycles has how many edges?", "V", "V - 1", "V + 1", "2V", "B", "A tree on V vertices always has V - 1 edges."),
                        ],
                    ),
                ],
            },
            {
                "code": "CF-ADE-102",
                "title": "Digital Logic & Circuit Simulation Lab",
                "short_description": "Combinational and sequential logic design with Karnaugh maps.",
                "description": "Reinforces Analog and Digital Electronics (22CS32) using Boolean simplification and flip-flops.",
                "learning_objectives": (
                    "Simplify Boolean expressions using Karnaugh maps\n"
                    "Design adders, multiplexers, and decoders\n"
                    "Build sequential flip-flop state circuits"
                ),
                "category": CourseCategory.CORE_ACADEMIC,
                "level": DifficultyLevel.BEGINNER,
                "price": Decimal("499.00"),
                "instructor": faculty["T1003"],
                "subject": subjects["22CS32"],
                "programme": cse,
                "semester_number": 3,
                "duration_hours": 12,
                "max_seats": 90,
                "modules": [
                    (
                        "Boolean Algebra & Universal Gates",
                        "Logic identities, De Morgan's theorem, NAND and NOR gates.",
                        "NAND and NOR are universal gates because any Boolean function can be implemented using only NAND gates or only NOR gates. De Morgan's theorems state (A+B)' = A'B' and (AB)' = A' + B'.",
                        40,
                        [("CircuitVerse Simulator", ResourceType.LAB, "https://circuitverse.org/simulator")],
                        [
                            ("Which two gates are known as universal gates?", "AND and OR", "NAND and NOR", "XOR and XNOR", "NOT and AND", "B", "NAND and NOR can implement all other logic gates."),
                            ("According to De Morgan's theorem, (A · B)' equals:", "A' · B'", "A' + B'", "A + B", "A ⊕ B", "B", "Complement of a product is the sum of complements."),
                            ("An XOR gate outputs 1 when its two inputs are:", "Both 0", "Both 1", "Different", "Equal", "C", "XOR detects inequality between two bits."),
                            ("What is A + A' in Boolean algebra?", "0", "1", "A", "A'", "B", "Complement law: A OR NOT A is always 1."),
                        ],
                    ),
                    (
                        "K-Maps & Combinational Circuits",
                        "4-variable K-maps, half/full adders, and multiplexers.",
                        "Karnaugh maps group adjacent minterms in powers of two (1, 2, 4, 8) to minimize logic gates. A 4:1 multiplexer uses 2 select lines.",
                        50,
                        [("Combinational Logic Reference", ResourceType.LINK, "https://www.electronics-tutorials.ws/")],
                        [
                            ("How many select lines does an 8:1 multiplexer require?", "2", "3", "4", "8", "B", "2^3 = 8 inputs require 3 select lines."),
                            ("A half adder produces which two outputs?", "Sum and Borrow", "Sum and Carry", "Difference and Carry", "Product and Sum", "B", "Half adder adds two bits producing Sum and Carry."),
                            ("K-map groups must contain a number of cells equal to:", "Any even number", "A power of 2", "Multiples of 3", "Prime numbers", "B", "Valid groups are 1, 2, 4, 8, 16."),
                            ("A full adder adds how many single-bit inputs?", "1", "2", "3", "4", "C", "Full adder adds A, B, and Carry-in."),
                        ],
                    ),
                    (
                        "Flip-Flops & Sequential Counters",
                        "SR, JK, D flip-flops, and synchronous binary counters.",
                        "Sequential circuits depend on both current inputs and stored state. D flip-flops capture D on the active clock edge. JK flip-flops toggle when J=1 and K=1.",
                        55,
                        [("Sequential Workbook", ResourceType.PDF, "https://circuitverse.org/")],
                        [
                            ("In a JK flip-flop, when J=1 and K=1 on a clock edge, the output:", "Resets to 0", "Sets to 1", "Toggles", "Holds unchanged", "C", "J=K=1 toggles the previous state Q."),
                            ("How many flip-flops are required to build a MOD-16 counter?", "2", "3", "4", "16", "C", "2^4 = 16 distinct states require 4 flip-flops."),
                            ("A D flip-flop is primarily used as a:", "1-bit memory / delay element", "Inverter", "Multiplexer", "Comparator", "A", "Q_next equals D after the clock edge."),
                            ("Sequential circuits differ from combinational circuits because they contain:", "Only AND gates", "Memory / storage elements", "No clock", "No inputs", "B", "State feedback/memory defines sequential logic."),
                        ],
                    ),
                ],
            },
            {
                "code": "CF-OS-201",
                "title": "Operating Systems & Linux Internals",
                "short_description": "Processes, CPU scheduling, deadlocks, and virtual memory.",
                "description": "Deepen Operating Systems (22CS34) mastery with scheduling & concurrency drills.",
                "learning_objectives": (
                    "Compare FCFS, SJF, Priority, and Round-Robin scheduling\n"
                    "Identify deadlock conditions and Banker's algorithm\n"
                    "Trace virtual memory paging and TLB lookups"
                ),
                "category": CourseCategory.SYSTEMS,
                "level": DifficultyLevel.INTERMEDIATE,
                "price": Decimal("1299.00"),
                "instructor": faculty["T1001"],
                "subject": subjects["22CS34"],
                "programme": cse,
                "semester_number": 3,
                "duration_hours": 16,
                "max_seats": 80,
                "modules": [
                    (
                        "Process Lifecycle & CPU Scheduling",
                        "Process states, PCB, and scheduling policies.",
                        "A process transitions through New, Ready, Running, Waiting, and Terminated states. Round-Robin uses a time quantum to ensure fair time-sharing.",
                        45,
                        [("OSTEP Process Scheduling", ResourceType.PDF, "https://pages.cs.wisc.edu/~remzi/OSTEP/")],
                        [
                            ("Which scheduling algorithm assigns a fixed time quantum to each ready process?", "FCFS", "SJF", "Round-Robin", "LIFO", "C", "Round-Robin cycles through processes using a quantum."),
                            ("Where does the OS store a process's state, registers, and PID?", "TLB", "Process Control Block (PCB)", "FAT table", "BIOS", "B", "The PCB holds all per-process metadata."),
                            ("Shortest Job First (SJF) scheduling is optimal for minimizing:", "Context switches", "Average waiting time", "Memory usage", "Disk seeks", "B", "SJF minimizes average waiting time for a given set of jobs."),
                            ("What triggers a context switch?", "CPU moving from one process to another", "Adding RAM", "Compiling C code", "Formatting disk", "A", "The scheduler saves current state and loads the next PCB."),
                        ],
                    ),
                    (
                        "Synchronization & Deadlock Prevention",
                        "Mutexes, semaphores, and the 4 Coffman deadlock conditions.",
                        "Deadlock requires four simultaneous conditions: Mutual Exclusion, Hold and Wait, No Preemption, and Circular Wait. Banker's algorithm checks safe states.",
                        55,
                        [("OSTEP Concurrency", ResourceType.LINK, "https://pages.cs.wisc.edu/~remzi/OSTEP/")],
                        [
                            ("Which of the following is NOT one of the four Coffman conditions for deadlock?", "Mutual Exclusion", "Hold and Wait", "Circular Wait", "Virtual Paging", "D", "The fourth condition is No Preemption."),
                            ("Banker's algorithm is used for:", "Deadlock avoidance", "CPU scheduling", "Page replacement", "Disk partitioning", "A", "Banker's checks whether resource allocation leaves a safe state."),
                            ("A binary semaphore initialized to 1 is commonly used to enforce:", "Mutual exclusion", "Paging", "Swapping", "Interrupts", "A", "Only one thread can enter the critical section at a time."),
                            ("Breaking 'Circular Wait' can be achieved by:", "Imposing a total ordering on resource locks", "Using larger pages", "Disabling interrupts forever", "Removing the PCB", "A", "Acquiring locks in a fixed order prevents cycles."),
                        ],
                    ),
                    (
                        "Virtual Memory & Page Replacement",
                        "Paging, TLB, page faults, and LRU replacement.",
                        "Virtual memory maps virtual pages to physical frames via page tables. The TLB caches recent translations. LRU evicts the least recently used page on a page fault.",
                        50,
                        [("Virtual Memory Guide", ResourceType.SLIDES, "https://pages.cs.wisc.edu/~remzi/OSTEP/")],
                        [
                            ("What hardware cache speeds up virtual-to-physical address translation?", "ALU", "TLB (Translation Lookaside Buffer)", "DMA", "MBR", "B", "The TLB caches page table entries."),
                            ("When a referenced page is not in physical memory, the CPU raises a:", "Deadlock", "Page fault", "Stack overflow", "Bus error", "B", "The OS handles the page fault by loading the page."),
                            ("Which page replacement policy evicts the page unused for the longest time?", "FIFO", "LRU", "Optimal", "Random", "B", "Least Recently Used tracks recency of access."),
                            ("Excessive paging activity causing very low CPU utilization is called:", "Thrashing", "Spooling", "Pipelining", "Fragmentation", "A", "Thrashing occurs when the working set exceeds RAM."),
                        ],
                    ),
                ],
            },
            {
                "code": "CF-AI-101",
                "title": "Applied Artificial Intelligence & Search",
                "short_description": "Intelligent agents, A* search, and minimax game trees.",
                "description": "Companion course for Introduction to Artificial Intelligence (22AI31).",
                "learning_objectives": (
                    "Formulate state-space search problems\n"
                    "Apply A* search with admissible heuristics\n"
                    "Implement Minimax with Alpha-Beta pruning"
                ),
                "category": CourseCategory.AI_ML,
                "level": DifficultyLevel.BEGINNER,
                "price": Decimal("1499.00"),
                "instructor": faculty["T1002"],
                "subject": subjects["22AI31"],
                "programme": aiml,
                "semester_number": 3,
                "duration_hours": 14,
                "max_seats": 100,
                "modules": [
                    (
                        "Intelligent Agents & Uninformed Search",
                        "PEAS formulation, BFS, DFS, and Uniform Cost Search.",
                        "An intelligent agent perceives via sensors and acts via actuators. Uniform Cost Search expands the node with the lowest cumulative path cost g(n).",
                        45,
                        [("AIMA Search Guide", ResourceType.LINK, "https://aima.cs.berkeley.edu/")],
                        [
                            ("In PEAS agent specification, what does 'P' stand for?", "Programming", "Performance measure", "Probability", "Prediction", "B", "PEAS = Performance, Environment, Actuators, Sensors."),
                            ("Which uninformed search algorithm is guaranteed to find the shortest-cost path for positive step costs?", "DFS", "Uniform Cost Search", "Greedy Search", "Hill Climbing", "B", "UCS expands lowest path cost g(n) first."),
                            ("Breadth-First Search is optimal when all step costs are:", "Negative", "Uniform / equal", "Random", "Zero", "B", "BFS finds shallowest goal first."),
                            ("DFS uses memory proportional to:", "b^d", "b * m (linear in depth)", "d^2", "2^b", "B", "DFS only stores the current path and siblings."),
                        ],
                    ),
                    (
                        "Heuristic Search & A* Optimization",
                        "Evaluation function f(n) = g(n) + h(n) and admissibility.",
                        "A* evaluates f(n) = g(n) + h(n). An admissible heuristic never overestimates the true cost to reach the goal, guaranteeing A* optimality in tree search.",
                        50,
                        [("Pathfinding Visualizer", ResourceType.LAB, "https://qiao.github.io/PathFinding.js/visual/")],
                        [
                            ("In A* search, f(n) is defined as:", "g(n) - h(n)", "g(n) + h(n)", "h(n) / g(n)", "g(n) * h(n)", "B", "A* sums path cost g(n) and heuristic estimate h(n)."),
                            ("A heuristic h(n) is admissible if it:", "Never overestimates the true cost to the goal", "Always returns 0", "Exceeds g(n)", "Uses randomness", "A", "Admissibility ensures h(n) <= h*(n)."),
                            ("Greedy Best-First Search orders nodes solely by:", "g(n)", "h(n)", "g(n) + h(n)", "Depth", "B", "Greedy search uses only the heuristic estimate h(n)."),
                            ("On a 2D grid without diagonal moves, which heuristic is admissible?", "Manhattan distance", "2 * Euclidean distance", "Squared distance", "Random integer", "A", "Manhattan distance never exceeds grid steps."),
                        ],
                    ),
                    (
                        "Adversarial Search & Game Trees",
                        "Minimax values and Alpha-Beta pruning.",
                        "Minimax assumes an optimal opponent minimizing MAX's score. Alpha-Beta pruning skips branches that cannot influence the final decision without changing the Minimax result.",
                        50,
                        [("AIMA Adversarial Search", ResourceType.SLIDES, "https://aima.cs.berkeley.edu/")],
                        [
                            ("Alpha-Beta pruning produces:", "An approximate move", "The exact same result as Minimax", "A random move", "Higher branching", "B", "Alpha-Beta only prunes provably irrelevant branches."),
                            ("In Alpha-Beta pruning, 'alpha' represents the:", "Best value MAX can guarantee so far", "Worst value for MIN", "Search depth", "Heuristic error", "A", "Alpha tracks MAX's lower bound."),
                            ("Pruning happens in Alpha-Beta search whenever:", "alpha >= beta", "alpha < 0", "depth == 0", "beta == infinity", "A", "When alpha >= beta, the current branch won't be chosen."),
                            ("Minimax is designed for games that are:", "Two-player zero-sum deterministic", "Single-player puzzles", "Continuous physics", "Unsupervised clustering", "A", "Classic Minimax models zero-sum adversarial turns."),
                        ],
                    ),
                ],
            },
            {
                "code": "CF-PY-100",
                "title": "Python for Engineering & Problem Solving",
                "short_description": "Clean Pythonic coding, OOP design, and problem solving (Free Track).",
                "description": "Foundational Python programming track open to all engineering students free of cost.",
                "learning_objectives": (
                    "Write clean Python functions, comprehensions, and modules\n"
                    "Model systems using object-oriented programming\n"
                    "Apply hashing and two-pointer interview patterns"
                ),
                "category": CourseCategory.PROGRAMMING,
                "level": DifficultyLevel.BEGINNER,
                "price": Decimal("0.00"),
                "instructor": faculty["T1002"],
                "subject": None,
                "programme": cse,
                "semester_number": 3,
                "duration_hours": 10,
                "max_seats": None,
                "modules": [
                    (
                        "Python Foundations & Data Structures",
                        "Lists, dicts, sets, and comprehensions.",
                        "Python lists are mutable sequences, tuples are immutable, sets store unique hashable items with O(1) average membership checks, and dicts map keys to values.",
                        40,
                        [("Official Python Tutorial", ResourceType.LINK, "https://docs.python.org/3/tutorial/")],
                        [
                            ("Which built-in Python collection is immutable?", "list", "dict", "tuple", "set", "C", "Tuples cannot be modified after creation."),
                            ("What is the average time complexity of checking 'x in my_set' in Python?", "O(1)", "O(n)", "O(log n)", "O(n^2)", "A", "Python sets are hash-table backed."),
                            ("What does [x*2 for x in range(3)] evaluate to?", "[0, 2, 4]", "[2, 4, 6]", "[0, 1, 2]", "(0, 2, 4)", "A", "range(3) yields 0, 1, 2."),
                            ("Which keyword defines a function in Python?", "func", "function", "def", "lambda", "C", "'def' defines named Python functions."),
                        ],
                    ),
                    (
                        "Object-Oriented Python",
                        "Classes, __init__, inheritance, and error handling.",
                        "Classes encapsulate data and behavior. __init__ initializes new instances, self refers to the current object, and try/except handles runtime exceptions cleanly.",
                        45,
                        [("Real Python OOP", ResourceType.LINK, "https://realpython.com/python3-object-oriented-programming/")],
                        [
                            ("Which method acts as the initializer for a new Python class instance?", "__start__", "__init__", "__create__", "__main__", "B", "__init__ initializes instance attributes."),
                            ("The first parameter of a standard Python instance method is conventionally named:", "this", "self", "cls", "obj", "B", "'self' refers to the instance."),
                            ("Which block always executes whether an exception occurred or not?", "except", "else", "finally", "raise", "C", "finally runs unconditionally."),
                            ("Inheritance allows a subclass to:", "Reuse and extend parent methods", "Delete parent code", "Bypass syntax checks", "Avoid creating objects", "A", "Subclasses inherit attributes and methods."),
                        ],
                    ),
                    (
                        "Algorithmic Problem Patterns",
                        "Two pointers, sliding window, and frequency maps.",
                        "Frequency counting with dict/Counter solves anagram and duplicate checks in O(n). Two pointers solve sorted-pair sums in O(n) time and O(1) space.",
                        50,
                        [("LeetCode Explore", ResourceType.LAB, "https://leetcode.com/explore/")],
                        [
                            ("Using a dictionary to count character frequencies solves anagram checking in:", "O(n^2)", "O(n)", "O(2^n)", "O(n log n)", "B", "Single linear pass with O(1) hash updates."),
                            ("The two-pointer technique on a sorted array typically runs in:", "O(n)", "O(n^2)", "O(n^3)", "O(2^n)", "A", "Pointers move inward at most n steps total."),
                            ("Which module in Python's standard library provides Counter and defaultdict?", "itertools", "collections", "functools", "math", "B", "collections houses Counter and defaultdict."),
                            ("Sliding window is most useful for problems involving:", "Contiguous subarrays/substrings", "Graph coloring", "Matrix inversion", "XML parsing", "A", "Sliding windows maintain a contiguous range."),
                        ],
                    ),
                ],
            },
            {
                "code": "CF-CLD-301",
                "title": "Cloud Native Microservices & Docker",
                "short_description": "Containerization, REST APIs, and 12-factor cloud deployment.",
                "description": "Industry track covering Dockerfiles, Compose orchestration, and cloud observability.",
                "learning_objectives": (
                    "Build minimal container images with Dockerfiles\n"
                    "Orchestrate multi-container stacks using Docker Compose\n"
                    "Apply 12-factor configuration and health probes"
                ),
                "category": CourseCategory.CERTIFICATION,
                "level": DifficultyLevel.ADVANCED,
                "price": Decimal("1999.00"),
                "instructor": faculty["T1003"],
                "subject": None,
                "programme": None,
                "semester_number": None,
                "duration_hours": 20,
                "max_seats": 30,
                "modules": [
                    (
                        "Containers & Dockerfile Best Practices",
                        "Images, layered caching, and multi-stage builds.",
                        "Docker images are read-only layered templates; containers are runnable instances. Multi-stage builds exclude build toolchains from final runtime images.",
                        50,
                        [("Docker Docs", ResourceType.LINK, "https://docs.docker.com/get-started/")],
                        [
                            ("Which file defines instructions to build a Docker image?", "compose.yml", "Dockerfile", "package.json", "Makefile", "B", "Dockerfile specifies base image and build steps."),
                            ("Multi-stage Docker builds are primarily used to:", "Reduce final image size and attack surface", "Increase RAM usage", "Disable networking", "Run Windows GUI apps", "A", "Only runtime artifacts are copied to the final stage."),
                            ("Which command lists currently running containers?", "docker images", "docker ps", "docker build", "docker pull", "B", "docker ps lists active containers."),
                            ("Docker volumes are used to:", "Persist data beyond container lifecycle", "Compile Python", "Encrypt DNS", "Replace HTTP", "A", "Volumes persist outside ephemeral container layers."),
                        ],
                    ),
                    (
                        "12-Factor Configuration & Secrets",
                        "Environment-driven config and backing services.",
                        "The 12-factor methodology stores configuration in environment variables rather than hardcoding secrets into source repositories.",
                        55,
                        [("12-Factor App", ResourceType.LINK, "https://12factor.net/")],
                        [
                            ("According to the 12-factor app methodology, configuration should be stored in:", "Hardcoded constants", "Environment variables", "HTML templates", "CSS files", "B", "Config varies between deployments and belongs in env vars."),
                            ("Backing services like databases should be treated as:", "Attached resources", "Static assets", "Local scripts", "Browser cookies", "A", "Backing services are swapped via connection config."),
                            ("Processes in a 12-factor app should be:", "Stateless and share-nothing", "Dependent on local temp files", "Single-threaded only", "Manual only", "A", "Stateless processes scale horizontally."),
                            ("Dev/prod parity encourages:", "Keeping development and production environments similar", "Using different languages in dev", "Skipping migrations", "Hardcoding passwords", "A", "Minimizing gaps prevents deployment surprises."),
                        ],
                    ),
                ],
            },
        ]

        courses = {}
        for spec in course_specs:
            modules_spec = spec.pop("modules")
            course, _ = Course.objects.update_or_create(code=spec["code"], defaults=spec)
            courses[course.code] = course
            for idx, (m_title, m_desc, m_content, mins, res_list, q_list) in enumerate(modules_spec, start=1):
                mod, _ = CourseModule.objects.update_or_create(
                    course=course,
                    order=idx,
                    defaults={
                        "title": m_title,
                        "description": m_desc,
                        "material_content": m_content,
                        "estimated_minutes": mins,
                        "passing_percentage": 80,
                        "time_limit_minutes": 15,
                        "max_attempts": 3,
                        "questions_per_attempt": min(4, len(q_list)),
                    },
                )
                if not mod.resources.exists():
                    for r_title, r_type, r_url in res_list:
                        ModuleResource.objects.create(module=mod, title=r_title, resource_type=r_type, url=r_url)
                if not mod.questions.exists():
                    for q_txt, oa, ob, oc, od, corr, exp in q_list:
                        ModuleQuestion.objects.create(
                            module=mod,
                            question_text=q_txt,
                            option_a=oa,
                            option_b=ob,
                            option_c=oc,
                            option_d=od,
                            correct_option=corr,
                            explanation=exp,
                        )

        # Seed realistic paid + free enrolments, passed module attempts, completions, and Fast Starter badges
        enrolment_plans = [
            ("CF22CS01", "CF-DSA-101", [1, 2]),   # 50% passed -> earned Fast Starter badge
            ("CF22CS01", "CF-PY-100", [1, 2, 3]), # 100% passed -> auto CourseCompletion + Fast Starter
            ("CF22CS02", "CF-DSA-101", [1]),      # 25% passed -> Fast Starter
            ("CF22AI01", "CF-AI-101", [1]),       # 33% passed -> Fast Starter
            ("CF22AI01", "CF-PY-100", [1, 2]),    # 67% passed
        ]
        now = timezone.now()
        for usn, c_code, passed_orders in enrolment_plans:
            stu = students.get(usn)
            course = courses.get(c_code)
            if not stu or not course:
                continue

            payment = None
            if course.is_paid:
                payment = CoursePayment.objects.filter(
                    student=stu, course=course, status=CoursePaymentStatus.SUCCESS
                ).first()
                if payment is None:
                    payment = CoursePayment.objects.create(
                        student=stu,
                        course=course,
                        amount=course.price,
                        payment_method=CoursePaymentMethod.UPI,
                        status=CoursePaymentStatus.SUCCESS,
                        transaction_id=f"CFPAY-{uuid.uuid4().hex[:10].upper()}",
                        payment_note="Seeded demo payment",
                        paid_at=now - timedelta(days=2),
                    )

            enr, created = CourseEnrolment.objects.get_or_create(
                student=stu,
                course=course,
                defaults={"payment": payment, "enrolled_at": now - timedelta(days=2)},
            )
            if not created and payment and enr.payment_id is None:
                enr.payment = payment
                enr.save(update_fields=["payment"])

            for mod in course.modules.filter(order__in=passed_orders).order_by("order"):
                mc, _ = ModuleCompletion.objects.get_or_create(enrolment=enr, module=mod)
                if not mc.passed:
                    mc.material_completed = True
                    mc.material_completed_at = now - timedelta(days=1)
                    mc.passed = True
                    mc.best_score = Decimal("100.0")
                    mc.completed_at = now - timedelta(days=1)
                    mc.save()
                if not ModuleTestAttempt.objects.filter(enrolment=enr, module=mod).exists():
                    q_ids = list(mod.questions.values_list("id", flat=True)[: mod.questions_per_attempt])
                    ModuleTestAttempt.objects.create(
                        enrolment=enr,
                        module=mod,
                        attempt_number=1,
                        question_ids_json=json.dumps(q_ids),
                        answers_json=json.dumps({}),
                        started_at=now - timedelta(days=1, minutes=5),
                        submitted_at=now - timedelta(days=1),
                        score_percentage=Decimal("100.0"),
                        correct_count=len(q_ids),
                        total_questions=len(q_ids),
                        passed=True,
                    )

            # Unlock material readiness on the next module for realism
            comp = evaluate_automatic_course_completion(enr)
            if comp:
                get_or_create_certificate(comp)
            evaluate_seven_day_milestone(enr)

    def _seed_campusflow_notifications(self):
        admin = User.objects.filter(username="admin").first()
        Notification.objects.get_or_create(
            title="CampusFlow Attendance Policy Reminder (75% Minimum)",
            defaults={
                "message": (
                    "XYZ College Of Engineering students must maintain at least 75% official attendance. "
                    "Use your monthly Attendance Calendar to track daily status."
                ),
                "category": NotificationCategory.COLLEGE,
                "audience": NotificationAudience.STUDENTS,
                "created_by": admin,
            },
        )
        Notification.objects.get_or_create(
            title="New Sequential Courses & Fast Starter Milestone Live",
            defaults={
                "message": (
                    "Explore our updated Course Catalogue. Reach 20% assessment-verified progress within 7 days "
                    "of enrolment to earn your Fast Starter badge."
                ),
                "category": NotificationCategory.EVENT,
                "audience": NotificationAudience.ALL,
                "created_by": admin,
            },
        )
