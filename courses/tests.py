"""Comprehensive tests for Course Payments, Sequential Module Assessments,
Automatic Course Completion, 7-Day Milestone, Branding, and Clean Student Dashboard (PS 14A)."""

import io
from datetime import timedelta

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from academics.models import Subject
from accounts.models import StudentProfile, User
from attendance.models import AttendanceRecord

from .models import (
    Course,
    CourseCertificate,
    CourseCompletion,
    CourseEnrolment,
    CourseModule,
    CoursePayment,
    CoursePaymentMethod,
    CoursePaymentStatus,
    LearningMilestone,
    ModuleCompletion,
    ModuleTestAttempt,
)


class CourseWorkflowAndModificationsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_campusflow", stdout=io.StringIO())
        cls.admin = User.objects.get(username="admin")
        cls.t1_user = User.objects.get(username="T1001")
        cls.t2_user = User.objects.get(username="T1002")
        cls.student_user = User.objects.get(username="CF22CS01")
        cls.student = StudentProfile.objects.get(user=cls.student_user)
        cls.student2_user = User.objects.get(username="CF22CS02")
        cls.student2 = StudentProfile.objects.get(user=cls.student2_user)

        cls.course_os = Course.objects.get(code="CF-OS-201")    # Paid ₹1299
        cls.course_ade = Course.objects.get(code="CF-ADE-102")  # Paid ₹499
        cls.course_py = Course.objects.get(code="CF-PY-100")    # Free ₹0
        cls.course_dsa = Course.objects.get(code="CF-DSA-101")
        cls.subj_cs34 = Subject.objects.get(code="22CS34", programme__code="CSE")

    def test_old_branding_removed_everywhere_in_ui(self):
        """Scenario 3: Old NHCE / New Horizon branding is replaced with XYZ College Of Engineering."""
        for url in [reverse("core:landing"), reverse("accounts:login")]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            body = resp.content.decode()
            self.assertNotIn("New Horizon", body)
            self.assertNotIn("NHCE", body)

        self.client.force_login(self.student_user)
        for url in [reverse("dashboard:student"), reverse("notifications:list")]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            body = resp.content.decode()
            self.assertIn("XYZ College Of Engineering", body)
            self.assertNotIn("New Horizon", body)
            self.assertNotIn("NHCE", body)

    def test_simplified_student_dashboard_uncluttered(self):
        """Scenario 4: Student dashboard shows essential sections without cluttered ERP cards."""
        self.client.force_login(self.student_user)
        resp = self.client.get(reverse("dashboard:student"))
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn("Today's Timetable", body)
        self.assertIn("Overall Attendance", body)
        self.assertIn("My Courses", body)
        self.assertIn("Upcoming Tests", body)
        # Clutter removed from student dashboard
        self.assertNotIn("Anonymous Complaint", body)
        self.assertNotIn("Hostel", body)

    def test_simulated_payment_success_and_failure(self):
        """Scenarios 5 & 6: Successful simulated payment enrols student; failed payment does not."""
        self.client.force_login(self.student_user)

        # Clicking enrol on a paid course redirects to checkout
        enrol_resp = self.client.post(reverse("courses:enrol", args=[self.course_ade.pk]))
        self.assertRedirects(enrol_resp, reverse("courses:checkout", args=[self.course_ade.pk]))
        self.assertFalse(CourseEnrolment.objects.filter(student=self.student, course=self.course_ade).exists())

        # Failed payment must NOT create enrolment
        fail_resp = self.client.post(
            reverse("courses:checkout", args=[self.course_ade.pk]),
            {"payment_method": CoursePaymentMethod.CARD, "action": "failure"},
        )
        self.assertEqual(fail_resp.status_code, 200)
        self.assertFalse(CourseEnrolment.objects.filter(student=self.student, course=self.course_ade).exists())
        self.assertTrue(
            CoursePayment.objects.filter(
                student=self.student, course=self.course_ade, status=CoursePaymentStatus.FAILED
            ).exists()
        )

        # Successful payment creates CoursePayment + receipt + CourseEnrolment
        ok_resp = self.client.post(
            reverse("courses:checkout", args=[self.course_ade.pk]),
            {"payment_method": CoursePaymentMethod.UPI, "action": "success", "simulated_reference": "demo@upi"},
        )
        payment = CoursePayment.objects.get(
            student=self.student, course=self.course_ade, status=CoursePaymentStatus.SUCCESS
        )
        self.assertRedirects(ok_resp, reverse("courses:payment_receipt", args=[payment.pk]))
        self.assertTrue(CourseEnrolment.objects.filter(student=self.student, course=self.course_ade).exists())

    def test_manual_course_completion_removed_and_sequential_test_unlocking(self):
        """Scenarios 1, 2, 12, 13, 14, 15: No manual completion, sequential URL lock, test auto-completion, 7-day badge."""
        self.client.force_login(self.student2_user)
        before_att = AttendanceRecord.objects.filter(student=self.student2).count()

        # Enrol CF22CS02 in free course CF-PY-100
        self.client.post(reverse("courses:enrol", args=[self.course_py.pk]))
        enrolment = CourseEnrolment.objects.get(student=self.student2, course=self.course_py)
        modules = list(self.course_py.modules.filter(is_published=True).order_by("order"))
        self.assertEqual(len(modules), 3)

        # Scenario 13: Direct URL access to locked Module 2 & its test must return 403 Forbidden
        self.assertEqual(
            self.client.get(reverse("courses:module_detail", args=[self.course_py.pk, modules[1].pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("courses:complete_material", args=[self.course_py.pk, modules[1].pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse("courses:module_test", args=[self.course_py.pk, modules[1].pk])).status_code,
            403,
        )

        # Scenario 1: Old manual toggle URL no longer exists; completing material alone does NOT pass module
        self.client.post(reverse("courses:complete_material", args=[self.course_py.pk, modules[0].pk]))
        self.assertEqual(enrolment.completion_percentage, 0)
        self.assertFalse(enrolment.is_completed)
        # Module 2 is STILL locked because Module 1's test has not been passed!
        self.assertEqual(
            self.client.get(reverse("courses:module_detail", args=[self.course_py.pk, modules[1].pk])).status_code,
            403,
        )

        # Pass all 3 modules sequentially by answering ModuleQuestions correctly
        for idx, mod in enumerate(modules):
            # Complete material first
            self.client.post(reverse("courses:complete_material", args=[self.course_py.pk, mod.pk]))
            # Open test page (never contains correct answers before submission)
            test_url = reverse("courses:module_test", args=[self.course_py.pk, mod.pk])
            test_get = self.client.get(test_url)
            self.assertEqual(test_get.status_code, 200)
            attempt = ModuleTestAttempt.objects.filter(
                enrolment=enrolment, module=mod, submitted_at__isnull=True
            ).latest("started_at")

            # Submit all correct answers
            post_data = {"attempt_id": attempt.pk}
            for q in mod.questions.filter(id__in=attempt.question_ids):
                post_data[f"q_{q.id}"] = q.correct_option
            self.client.post(test_url, post_data)

            attempt.refresh_from_db()
            self.assertTrue(attempt.passed)

            # Check 7-day Fast Starter badge awarded automatically once >= 20% (after Module 1 = 33%)
            if idx == 0:
                self.assertTrue(LearningMilestone.objects.filter(enrolment=enrolment, badge_name="Fast Starter").exists())
                # Module 2 is now unlocked!
                self.assertEqual(
                    self.client.get(reverse("courses:module_detail", args=[self.course_py.pk, modules[1].pk])).status_code,
                    200,
                )

        # Scenario 2: All modules & tests passed -> Course automatically marked COMPLETED with date
        enrolment.refresh_from_db()
        self.assertEqual(enrolment.completion_percentage, 100)
        self.assertTrue(enrolment.is_completed)
        self.assertTrue(CourseCompletion.objects.filter(enrolment=enrolment).exists())
        self.assertIsNotNone(enrolment.completed_at)

        # Official classroom attendance remains completely untouched
        self.assertEqual(before_att, AttendanceRecord.objects.filter(student=self.student2).count())

    def test_seven_day_milestone_not_awarded_after_seven_days(self):
        """Scenario 15 negative case: Progress achieved after 7 days does NOT earn Fast Starter badge."""
        self.client.force_login(self.student2_user)
        # Enrol CF22CS02 in CF-ADE-102 via simulated checkout, then backdate enrolled_at by 10 days
        self.client.post(
            reverse("courses:checkout", args=[self.course_ade.pk]),
            {"payment_method": CoursePaymentMethod.UPI, "action": "success"},
        )
        enrolment = CourseEnrolment.objects.get(student=self.student2, course=self.course_ade)
        CourseEnrolment.objects.filter(pk=enrolment.pk).update(enrolled_at=timezone.now() - timedelta(days=10))
        enrolment.refresh_from_db()

        mod1 = self.course_ade.modules.order_by("order").first()
        self.client.post(reverse("courses:complete_material", args=[self.course_ade.pk, mod1.pk]))
        test_url = reverse("courses:module_test", args=[self.course_ade.pk, mod1.pk])
        self.client.get(test_url)
        attempt = ModuleTestAttempt.objects.filter(enrolment=enrolment, module=mod1, submitted_at__isnull=True).latest("started_at")
        post_data = {"attempt_id": attempt.pk}
        for q in mod1.questions.filter(id__in=attempt.question_ids):
            post_data[f"q_{q.id}"] = q.correct_option
        self.client.post(test_url, post_data)

        self.assertFalse(LearningMilestone.objects.filter(enrolment=enrolment).exists())

    def test_admin_and_faculty_course_and_payment_views(self):
        self.client.force_login(self.admin)
        for url in [
            reverse("dashboard:admin"),
            reverse("courses:admin_payments"),
            reverse("courses:admin_certificates"),
            reverse("courses:progress_overview"),
            reverse("courses:manage_questions", args=[self.course_dsa.pk, self.course_dsa.modules.first().pk]),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, url)

    def test_course_completion_certificate_download_and_security(self):
        """Verify all 5 Course Completion Certificate requirements."""
        self.client.force_login(self.student_user)

        # 1. Student CANNOT download certificate before completing CF-DSA-101 (50% done)
        incomplete_url = reverse("courses:download_certificate", args=[self.course_dsa.pk])
        self.assertEqual(self.client.get(incomplete_url).status_code, 403)
        # Button should NOT appear on learn page for incomplete course
        learn_incomplete = self.client.get(reverse("courses:learn", args=[self.course_dsa.pk]))
        self.assertNotContains(learn_incomplete, "Download Certificate")

        # 2. Completed course (CF-PY-100) shows Download Certificate on My Courses & Learn page
        my_courses_resp = self.client.get(reverse("courses:my_courses"))
        self.assertContains(my_courses_resp, "Download Certificate")
        learn_complete = self.client.get(reverse("courses:learn", args=[self.course_py.pk]))
        self.assertContains(learn_complete, "Download Certificate")

        # 3. Download PDF & verify required content + actual completion date
        dl_url = reverse("courses:download_certificate", args=[self.course_py.pk])
        pdf_resp = self.client.get(dl_url)
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp["Content-Type"], "application/pdf")
        pdf_bytes = pdf_resp.content
        self.assertTrue(pdf_bytes.startswith(b"%PDF-1.4"))

        cert = CourseCertificate.objects.get(student=self.student, course=self.course_py)
        expected_date = timezone.localtime(cert.completion.completed_at).strftime("%d %B %Y")
        for expected_text in [
            b"XYZ COLLEGE OF ENGINEERING",
            b"CERTIFICATE OF COMPLETION",
            self.student.full_name.encode("latin-1"),
            self.student.usn.encode("latin-1"),
            self.course_py.title.encode("latin-1"),
            expected_date.encode("latin-1"),
            cert.certificate_id.encode("latin-1"),
            b"Course Coordinator",
            b"Dummy Signature",
        ]:
            self.assertIn(expected_text, pdf_bytes)

        # 4. Repeated downloads do NOT create duplicate certificates
        self.client.get(dl_url)
        self.assertEqual(CourseCertificate.objects.filter(student=self.student, course=self.course_py).count(), 1)

        # 5. Another student CANNOT download CF22CS01's certificate (403)
        self.client.force_login(self.student2_user)
        other_resp = self.client.get(reverse("courses:download_certificate_by_id", args=[cert.pk]))
        self.assertEqual(other_resp.status_code, 403)

        # Admin CAN view and download completed-course certificates
        self.client.force_login(self.admin)
        admin_list = self.client.get(reverse("courses:admin_certificates"))
        self.assertEqual(admin_list.status_code, 200)
        self.assertContains(admin_list, cert.certificate_id)
        admin_dl = self.client.get(reverse("courses:download_certificate_by_id", args=[cert.pk]))
        self.assertEqual(admin_dl.status_code, 200)
        self.assertEqual(admin_dl["Content-Type"], "application/pdf")
