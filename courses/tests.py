"""Comprehensive tests for Course Payments, Sequential Module Assessments,
Automatic Course Completion, 7-Day Milestone, Branding, and Clean Student Dashboard (PS 14A)."""

import hashlib
import hmac
import io
import json
from datetime import timedelta

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from academics.models import Subject
from accounts.models import StudentProfile, User
from attendance.models import AttendanceRecord
from notifications.models import Notification

from .models import (
    Course,
    CourseCertificate,
    CourseCompletion,
    CourseEnrolment,
    CourseModule,
    CoursePayment,
    CoursePaymentMethod,
    CoursePaymentStatus,
    CourseRefundAuditLog,
    CourseRefundRequest,
    CourseRefundStatus,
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


class CourseSevenDayRefundTests(TestCase):
    """Test all 8 7-Day Course Refund scenarios, webhooks, security & audit trail."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_campusflow", stdout=io.StringIO())
        cls.admin = User.objects.get(username="admin")
        cls.student_user = User.objects.get(username="CF22CS01")
        cls.student = StudentProfile.objects.get(user=cls.student_user)
        cls.student2_user = User.objects.get(username="CF22CS02")
        cls.student2 = StudentProfile.objects.get(user=cls.student2_user)
        cls.course_ade = Course.objects.get(code="CF-ADE-102")  # Paid ₹499
        cls.course_os = Course.objects.get(code="CF-OS-201")    # Paid ₹1299

    def _pay_and_enrol(self, student_user, course):
        self.client.force_login(student_user)
        self.client.post(
            reverse("courses:checkout", args=[course.pk]),
            {"payment_method": CoursePaymentMethod.UPI, "action": "success", "simulated_reference": "demo@upi"},
        )
        student = StudentProfile.objects.get(user=student_user)
        return CourseEnrolment.objects.get(student=student, course=course)

    def _pass_first_module(self, course):
        mod1 = course.modules.filter(is_published=True).order_by("order").first()
        self.client.post(reverse("courses:complete_material", args=[course.pk, mod1.pk]))
        self.client.get(reverse("courses:module_test", args=[course.pk, mod1.pk]))
        attempt = ModuleTestAttempt.objects.filter(enrolment__course=course, module=mod1, submitted_at__isnull=True).latest("id")
        from .models import ModuleQuestion

        q_map = {q.id: q for q in ModuleQuestion.objects.filter(id__in=attempt.question_ids)}
        post_data = {"attempt_id": attempt.pk}
        for qid in attempt.question_ids:
            post_data[f"q_{qid}"] = q_map[qid].correct_option
        self.client.post(reverse("courses:module_test", args=[course.pk, mod1.pk]), post_data)
        return mod1

    def test_scenario_1_and_7_eligible_within_7_days_and_access_revoked_with_audit(self):
        """Scenarios 1 & 7: >=20% progress within 7 days -> eligible, gateway confirms -> Refunded & access revoked."""
        enrolment = self._pay_and_enrol(self.student2_user, self.course_ade)
        self._pass_first_module(self.course_ade)
        enrolment.refresh_from_db()
        self.assertGreaterEqual(enrolment.completion_percentage, 20)

        # My Courses shows Eligible for Refund + active Request Refund button
        my_resp = self.client.get(reverse("courses:my_courses"))
        self.assertContains(my_resp, "Eligible for Refund")
        refund_url = reverse("courses:request_refund", args=[self.course_ade.pk])
        self.assertContains(my_resp, refund_url)

        # Submit refund request (with simulated bank/progress spoofing attempt ignored on server)
        resp = self.client.post(
            refund_url,
            {"reason": "Schedule conflict", "confirm_revoke": "on", "simulate_outcome": "processed", "progress": "99"},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)

        refund_req = CourseRefundRequest.objects.get(enrolment=enrolment)
        self.assertEqual(refund_req.status, CourseRefundStatus.REFUNDED)
        self.assertEqual(refund_req.progress_at_request, enrolment.completion_percentage)
        self.assertTrue(refund_req.gateway_refund_id.startswith("RFND-MOCK-"))

        # Access is revoked & further progress tracking is blocked (403)
        enrolment.refresh_from_db()
        self.assertFalse(enrolment.is_active)
        self.assertIsNotNone(enrolment.revoked_at)
        self.assertEqual(self.client.get(reverse("courses:learn", args=[self.course_ade.pk])).status_code, 403)
        mod1 = self.course_ade.modules.order_by("order").first()
        self.assertEqual(
            self.client.post(reverse("courses:complete_material", args=[self.course_ade.pk, mod1.pk])).status_code,
            403,
        )

        # Historical progress, payment & audit log preserved; student notified
        self.assertTrue(CoursePayment.objects.filter(pk=refund_req.payment_id, status=CoursePaymentStatus.SUCCESS).exists())
        self.assertTrue(ModuleCompletion.objects.filter(enrolment=enrolment, passed=True).exists())
        actions = set(CourseRefundAuditLog.objects.filter(refund_request=refund_req).values_list("action", flat=True))
        self.assertTrue({"REQUEST_CREATED", "GATEWAY_CONFIRMED", "ACCESS_REVOKED"}.issubset(actions))
        self.assertTrue(Notification.objects.filter(target_user=self.student2_user, title__icontains="Refund Completed").exists())

        # My Courses displays Refund Completed
        my_after = self.client.get(reverse("courses:my_courses"))
        self.assertContains(my_after, "Refund Completed")

        # Admin Refund Management page displays request details & audit log
        self.client.force_login(self.admin)
        admin_resp = self.client.get(reverse("courses:admin_refunds"))
        self.assertContains(admin_resp, refund_req.refund_id)
        self.assertContains(admin_resp, refund_req.payment.transaction_id)

    def test_scenario_2_less_than_20_percent_not_eligible(self):
        """Scenario 2: <20% progress within 7 days -> Not Eligible & backend rejects POST even with spoofed progress."""
        enrolment = self._pay_and_enrol(self.student2_user, self.course_ade)
        mod1 = self.course_ade.modules.order_by("order").first()
        # Only view material (no test passed -> 0% verified progress)
        self.client.post(reverse("courses:complete_material", args=[self.course_ade.pk, mod1.pk]))
        self.assertEqual(enrolment.completion_percentage, 0)

        my_resp = self.client.get(reverse("courses:my_courses"))
        self.assertContains(my_resp, "Not Eligible – Minimum 20% progress not completed")
        refund_url = reverse("courses:request_refund", args=[self.course_ade.pk])
        self.assertNotContains(my_resp, refund_url)

        # Direct POST with spoofed progress=50 must be blocked
        self.client.post(refund_url, {"confirm_revoke": "on", "progress": "50"})
        self.assertFalse(CourseRefundRequest.objects.filter(enrolment=enrolment).exists())

    def test_scenario_3_and_4_after_7_days_not_eligible(self):
        """Scenarios 3 & 4: Reaching 20% after 7 days OR requesting after 7 days -> Not Eligible (expired)."""
        enrolment = self._pay_and_enrol(self.student2_user, self.course_ade)
        mod1 = self._pass_first_module(self.course_ade)
        mc = ModuleCompletion.objects.get(enrolment=enrolment, module=mod1)

        # Scenario 4: Completed within 7 days, but now 8 days after enrolment
        enrolment.enrolled_at = timezone.now() - timedelta(days=8)
        enrolment.save(update_fields=["enrolled_at"])
        mc.completed_at = enrolment.enrolled_at + timedelta(days=2)
        mc.save(update_fields=["completed_at"])

        my_resp = self.client.get(reverse("courses:my_courses"))
        self.assertContains(my_resp, "Not Eligible – 7-day refund period expired")
        self.client.post(reverse("courses:request_refund", args=[self.course_ade.pk]), {"confirm_revoke": "on"})
        self.assertFalse(CourseRefundRequest.objects.filter(enrolment=enrolment).exists())

        # Scenario 3: Also completed after 7 days (day 8)
        mc.completed_at = enrolment.enrolled_at + timedelta(days=8)
        mc.save(update_fields=["completed_at"])
        self.client.post(reverse("courses:request_refund", args=[self.course_ade.pk]), {"confirm_revoke": "on"})
        self.assertFalse(CourseRefundRequest.objects.filter(enrolment=enrolment).exists())

    def test_scenario_5_duplicate_refund_prevented_and_student_isolation(self):
        """Scenario 5: Second refund request prevented; another student cannot request refund (403)."""
        enrolment = self._pay_and_enrol(self.student2_user, self.course_ade)
        self._pass_first_module(self.course_ade)

        # First request: pending gateway confirmation
        refund_url = reverse("courses:request_refund", args=[self.course_ade.pk])
        self.client.post(refund_url, {"confirm_revoke": "on", "simulate_outcome": "pending"})
        self.assertEqual(CourseRefundRequest.objects.filter(enrolment=enrolment).count(), 1)

        # Second attempt by same student must NOT create a second refund
        self.client.post(refund_url, {"confirm_revoke": "on", "simulate_outcome": "processed"})
        self.assertEqual(CourseRefundRequest.objects.filter(enrolment=enrolment).count(), 1)

        # Different student (CF22CS01) cannot access CF22CS02's refund URL (403)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(refund_url).status_code, 403)

    def test_scenario_6_failed_or_cancelled_payment_refund_unavailable(self):
        """Scenario 6: Failed/cancelled payment without successful payment -> refund unavailable."""
        self.client.force_login(self.student2_user)
        self.client.post(
            reverse("courses:checkout", args=[self.course_ade.pk]),
            {"payment_method": CoursePaymentMethod.CARD, "action": "failure"},
        )
        failed_pay = CoursePayment.objects.get(
            student=self.student2, course=self.course_ade, status=CoursePaymentStatus.FAILED
        )
        # Even if an enrolment somehow referenced a failed payment, backend must reject refunds
        enrolment = CourseEnrolment.objects.create(student=self.student2, course=self.course_ade, payment=failed_pay)
        self._pass_first_module(self.course_ade)

        my_resp = self.client.get(reverse("courses:my_courses"))
        self.assertContains(my_resp, "Not Eligible – Successful Payment Required")
        self.client.post(reverse("courses:request_refund", args=[self.course_ade.pk]), {"confirm_revoke": "on"})
        self.assertFalse(CourseRefundRequest.objects.filter(enrolment=enrolment).exists())

    @override_settings(RAZORPAY_WEBHOOK_SECRET="test-secret-123")
    def test_scenario_8_and_webhook_failed_retains_access_and_webhook_confirms(self):
        """Scenario 8 + Webhook: Failed gateway keeps access active; retry / signed webhook confirms refund."""
        enrolment = self._pay_and_enrol(self.student2_user, self.course_ade)
        self._pass_first_module(self.course_ade)

        refund_url = reverse("courses:request_refund", args=[self.course_ade.pk])
        self.client.post(refund_url, {"confirm_revoke": "on", "simulate_outcome": "failed"})

        refund_req = CourseRefundRequest.objects.get(enrolment=enrolment)
        self.assertEqual(refund_req.status, CourseRefundStatus.FAILED)

        # Course access MUST remain active on failed refund
        enrolment.refresh_from_db()
        self.assertTrue(enrolment.is_active)
        self.assertEqual(self.client.get(reverse("courses:learn", args=[self.course_ade.pk])).status_code, 200)

        # Unsigned webhook must be rejected (403)
        payload = json.dumps({
            "event": "refund.processed",
            "payload": {"refund": {"entity": {"id": refund_req.gateway_refund_id, "status": "processed"}}},
        }).encode("utf-8")
        bad_wh = self.client.post(
            reverse("courses:refund_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE="invalid-sig",
        )
        self.assertEqual(bad_wh.status_code, 403)

        # Signed webhook confirms refund -> status REFUNDED & access revoked
        sig = hmac.new(b"test-secret-123", payload, hashlib.sha256).hexdigest()
        good_wh = self.client.post(
            reverse("courses:refund_webhook"),
            data=payload,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=sig,
        )
        self.assertEqual(good_wh.status_code, 200)
        refund_req.refresh_from_db()
        enrolment.refresh_from_db()
        self.assertEqual(refund_req.status, CourseRefundStatus.REFUNDED)
        self.assertFalse(enrolment.is_active)
