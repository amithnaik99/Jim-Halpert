"""End-to-end workflow tests for the NHCE Digital Campus application.

These tests exercise the primary flow described in the specification:

    seed NHCE data -> admin login -> student CSV import -> student account
    creation -> first login -> mandatory password change -> student dashboard.

Run with:  python manage.py test core
"""

import io

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from academics.models import Programme, Subject
from accounts.models import StudentProfile, User

CSV_HEADER = (
    "USN,Full Name,Email,Phone Number,Programme,Programme Code,Department,Branch,"
    "Academic Scheme,Admission Batch,Academic Year,Semester,Section,Subject Codes,"
    "Total Fees,Paid Fees,Pending Fees,Guardian Name,Guardian Contact\n"
)
VALID_ROW = (
    "1XY22CS777,Test Student,test.student@xyzce.edu.in,9999999999,"
    "Computer Science & Engineering,CSE,Computer Science & Engineering,CSE,"
    "2022 Scheme,2022-2026,2025-26,3,A,22CS31;22CS32;22CSL33,"
    "200000,50000,150000,Test Guardian,8888888888\n"
)
INVALID_ROW = (
    "1XY22CS778,Bad Student,bad.student@xyzce.edu.in,9999999998,"
    "Computer Science & Engineering,CSE,Computer Science & Engineering,CSE,"
    "2022 Scheme,2022-2026,2025-26,3,A,99XX99,"
    "200000,50000,150000,Test Guardian,8888888888\n"
)


def _seed():
    call_command("seed_nhce", "--no-demo-students", stdout=io.StringIO())


class NHCEWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _seed()
        cls.admin = User.objects.get(username="admin")
        cls.teacher = User.objects.get(username="T1001")

    # -- catalogue --------------------------------------------------------
    def test_programme_catalogue(self):
        self.assertEqual(Programme.objects.filter(level="UG").count(), 9)
        self.assertEqual(Programme.objects.filter(level="PG").count(), 3)
        for code in ["CSE", "AIML", "CSD", "CE", "ISE", "ECE", "EEE", "ME", "CV", "MCA", "MBA", "MTECH-CSE"]:
            self.assertTrue(Programme.objects.filter(code=code).exists(), code)

    def test_subjects_are_scheme_scoped(self):
        # Illustrative CSE semester-3 subjects exist for the 2022 scheme.
        self.assertTrue(Subject.objects.filter(code="22CS31", programme__code="CSE").exists())
        # Subjects must never be attached to a different programme.
        self.assertFalse(Subject.objects.filter(code="22CS31", programme__code="AIML").exists())

    # -- public pages -----------------------------------------------------
    def test_public_pages_render(self):
        for name in ["core:landing", "core:explore_campus", "core:get_help"]:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200, name)

    # -- dashboards -------------------------------------------------------
    def test_admin_dashboard_and_management_pages(self):
        self.client.force_login(self.admin)
        # dashboard:home is a role router and redirects to the admin dashboard.
        response = self.client.get(reverse("dashboard:home"))
        self.assertRedirects(response, reverse("dashboard:admin"))
        for name in [
            "dashboard:admin",
            "students:manage",
            "students:add",
            "students:import",
            "academics:manage",
            "campus:manage",
            "fees:manage",
            "hostel:manage",
            "notifications:manage",
            "documents:review_queue",
            "core:institution_settings",
            "core:get_help_manage",
        ]:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200, name)

    def test_teacher_dashboard(self):
        self.assertTrue(self.client.login(username="T1001", password="CampusFlow@123"))
        response = self.client.get(reverse("dashboard:teacher"))
        self.assertEqual(response.status_code, 200)

    # -- role enforcement -------------------------------------------------
    def test_student_cannot_reach_admin_pages(self):
        user = User.objects.create_user(username="tempstu", password="Xy9!pass", role="student")
        self.client.force_login(user)
        response = self.client.get(reverse("students:manage"))
        # Non-admins are denied (403 or redirect), never served the admin page.
        self.assertIn(response.status_code, (302, 403))

    # -- CSV import & first login ----------------------------------------
    def test_sample_template_download(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("students:sample_template"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("USN", response.content.decode())

    def test_student_import_validation_and_first_login(self):
        self.client.force_login(self.admin)
        upload = io.BytesIO((CSV_HEADER + VALID_ROW + INVALID_ROW).encode("utf-8"))
        upload.name = "students.csv"

        # Step 1: upload + validate (one valid, one invalid row).
        response = self.client.post(reverse("students:import"), {"action": "preview", "csv_file": upload})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["valid_count"], 1)
        self.assertEqual(response.context["invalid_count"], 1)
        # The invalid row must be reported, not silently accepted.
        invalid_reasons = " ".join(
            " ".join(r["errors"]) for r in response.context["results"] if not r["valid"]
        )
        self.assertIn("99XX99", invalid_reasons)

        # Step 2: confirm import.
        response = self.client.post(reverse("students:import"), {"action": "confirm"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["created"], 1)

        self.assertTrue(StudentProfile.objects.filter(usn="1XY22CS777").exists())
        self.assertFalse(StudentProfile.objects.filter(usn="1XY22CS778").exists())

        user = User.objects.get(username="1XY22CS777")
        self.assertTrue(user.must_change_password)
        profile = user.student_profile
        self.assertEqual(profile.programme.code, "CSE")
        self.assertEqual(profile.subjects.count(), 3)
        self.assertEqual(profile.fee_record.pending_fees, 150000)

        # First login with the default password.
        self.client.logout()
        self.assertTrue(self.client.login(username="1XY22CS777", password="12345"))

        # The dashboard must redirect to the mandatory password change.
        response = self.client.get(reverse("dashboard:student"))
        self.assertRedirects(response, reverse("accounts:force_password_change"))

        # The password-change screen itself must be reachable (no redirect loop).
        response = self.client.get(reverse("accounts:force_password_change"))
        self.assertEqual(response.status_code, 200)

        # Changing the password releases the restriction and signs the user out.
        response = self.client.post(
            reverse("accounts:force_password_change"),
            {"new_password1": "Str0ng@Pass1", "new_password2": "Str0ng@Pass1"},
        )
        self.assertRedirects(response, reverse("accounts:login"))
        user.refresh_from_db()
        self.assertFalse(user.must_change_password)

        # The student can now sign in with the new password and use the dashboard.
        self.assertTrue(self.client.login(username="1XY22CS777", password="Str0ng@Pass1"))
        response = self.client.get(reverse("dashboard:student"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["student"].usn, "1XY22CS777")

    def test_manual_add_student(self):
        """An administrator can create a student by hand (no CSV upload)."""
        self.client.force_login(self.admin)
        programme = Programme.objects.get(code="CSE")
        semester = programme.semesters.get(number=1)

        response = self.client.post(
            reverse("students:add"),
            {
                "usn": "1xy22cs900",
                "full_name": "Manual Student",
                "email": "manual@xyzce.edu.in",
                "phone": "9000000000",
                "programme": programme.pk,
                "semester": semester.pk,
                "academic_year": "2025-26",
                "total_fees": "100000",
                "paid_fees": "40000",
            },
        )

        profile = StudentProfile.objects.get(usn="1XY22CS900")
        # Redirects to the newly created student's detail page.
        self.assertRedirects(response, reverse("students:detail", args=[profile.pk]))
        self.assertTrue(profile.user.must_change_password)
        self.assertEqual(profile.programme.code, "CSE")
        self.assertEqual(profile.fee_record.pending_fees, 60000)

    def test_manual_add_student_rejects_duplicate_usn(self):
        self.client.force_login(self.admin)
        programme = Programme.objects.get(code="CSE")
        semester = programme.semesters.get(number=1)
        payload = {
            "usn": "1XY22CS901",
            "full_name": "First Student",
            "programme": programme.pk,
            "semester": semester.pk,
        }
        response = self.client.post(reverse("students:add"), payload)
        self.assertEqual(response.status_code, 302)
        # Posting the same USN again must not create a second account.
        payload["full_name"] = "Duplicate Student"
        response = self.client.post(reverse("students:add"), payload)
        self.assertEqual(response.status_code, 200)
        self.assertIn("usn", response.context["form"].errors)
        self.assertEqual(StudentProfile.objects.filter(usn="1XY22CS901").count(), 1)
