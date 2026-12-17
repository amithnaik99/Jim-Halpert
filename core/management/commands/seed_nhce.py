"""Seed NHCE Digital Campus with New Horizon College of Engineering data.

This command preconfigures the application around NHCE's academic structure:

* Departments and the programme catalogue (9 UG + 3 PG programmes).
* Academic schemes, admission batches, semesters and sections.
* An illustrative first-year foundation + branch subject set so the app is
  runnable out of the box.
* The configurable campus directory, hostel buildings/rooms and notifications.
* NHCE branding (InstitutionConfig) and the Get-Help office details.
* A demo administrator, demo teacher and demo students.

Idempotent: safe to run repeatedly. It never deletes existing data.

IMPORTANT
---------
The subjects created here are clearly-labelled illustrative placeholders that
match the downloadable CSV template. Administrators must replace them with the
verified NHCE curriculum for each scheme and admission batch using the
curriculum CSV import or the academics module. Nothing here is generated
randomly.

Usage:
    python manage.py seed_nhce
    python manage.py seed_nhce --no-demo-students
"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from academics.models import (
    AcademicScheme,
    AdmissionBatch,
    Department,
    Programme,
    ProgrammeLevel,
    Section,
    Semester,
    Subject,
    SubjectType,
    TeachingAssignment,
)
from accounts.models import StudentProfile, TeacherProfile
from campus.models import CampusLocation, LocationCategory
from core.models import GeneralInquiry, InstitutionConfig
from fees.models import FeeRecord
from hostel.models import HostelBuilding, HostelRoom, HostelType, RoomType
from notifications.models import (
    Notification,
    NotificationAudience,
    NotificationCategory,
)

User = get_user_model()

# Demo credentials.
DEMO_ADMIN_USERNAME = "admin"
DEMO_ADMIN_PASSWORD = "CampusFlow@123"
DEMO_TEACHER_USERNAME = "T1001"
DEMO_TEACHER_PASSWORD = "CampusFlow@123"
DEMO_STUDENT_PASSWORD = "12345"

# (department name, department code)
DEPARTMENTS = [
    ("Computer Science & Engineering", "CSE"),
    ("Artificial Intelligence & Machine Learning", "AIML"),
    ("Computer Science & Engineering (Data Science)", "CSD"),
    ("Computer Engineering", "CE"),
    ("Information Science & Engineering", "ISE"),
    ("Electronics & Communication Engineering", "ECE"),
    ("Electrical & Electronics Engineering", "EEE"),
    ("Mechanical Engineering", "ME"),
    ("Civil Engineering", "CV"),
    ("Master of Computer Applications", "MCA"),
    ("Master of Business Administration", "MBA"),
    ("Computer Science & Engineering (M.Tech)", "MTECH-CSE"),
]

# (programme name, programme code, department code, level, duration_years, total_semesters)
PROGRAMMES = [
    ("Computer Science & Engineering", "CSE", "CSE", ProgrammeLevel.UG, 4, 8),
    ("Artificial Intelligence & Machine Learning", "AIML", "AIML", ProgrammeLevel.UG, 4, 8),
    ("Computer Science & Engineering (Data Science)", "CSD", "CSD", ProgrammeLevel.UG, 4, 8),
    ("Computer Engineering", "CE", "CE", ProgrammeLevel.UG, 4, 8),
    ("Information Science & Engineering", "ISE", "ISE", ProgrammeLevel.UG, 4, 8),
    ("Electronics & Communication Engineering", "ECE", "ECE", ProgrammeLevel.UG, 4, 8),
    ("Electrical & Electronics Engineering", "EEE", "EEE", ProgrammeLevel.UG, 4, 8),
    ("Mechanical Engineering", "ME", "ME", ProgrammeLevel.UG, 4, 8),
    ("Civil Engineering", "CV", "CV", ProgrammeLevel.UG, 4, 8),
    ("Master of Computer Applications", "MCA", "MCA", ProgrammeLevel.PG, 2, 4),
    ("Master of Business Administration", "MBA", "MBA", ProgrammeLevel.PG, 2, 4),
    ("Master of Technology (Computer Science & Engineering)", "MTECH-CSE", "MTECH-CSE", ProgrammeLevel.PG, 2, 4),
]

# (scheme name, regulation code, effective from year)
SCHEMES = [
    ("2022 Scheme", "VTU-2022", 2022),
    ("2021 Scheme", "VTU-2021", 2021),
]

# (batch name, admission year, scheme name)
BATCHES = [
    ("2022-2026", 2022, "2022 Scheme"),
    ("2023-2027", 2023, "2022 Scheme"),
    ("2021-2025", 2021, "2021 Scheme"),
]

# Illustrative first-year foundation subjects (sem 1 & 2), applied to all UG
# programmes. Codes are shared across branches; the Subject uniqueness scope
# includes the programme, so the same code may be reused per programme.
FOUNDATION_SUBJECTS = [
    (1, "22MATS11", "Mathematics for Engineers - I", 4, SubjectType.FOUNDATION),
    (1, "22PHYS12", "Physics for Engineers", 4, SubjectType.FOUNDATION),
    (1, "22CPS13", "Programming Fundamentals (C)", 3, SubjectType.THEORY),
    (1, "22ENG14", "Communications Skills", 2, SubjectType.FOUNDATION),
    (2, "22MATS21", "Mathematics for Engineers - II", 4, SubjectType.FOUNDATION),
    (2, "22CHEM22", "Chemistry for Engineers", 4, SubjectType.FOUNDATION),
    (2, "22BEE23", "Basic Electrical Engineering", 3, SubjectType.THEORY),
    (2, "22KSK24", "Engineering, Society and Constitution", 1, SubjectType.MANDATORY),
]

# Branch-specific illustrative subjects for semester 3, matching the
# downloadable student CSV template so the import demo works end to end.
BRANCH_SUBJECTS = {
    "CSE": [
        ("22CS31", "Data Structures and Applications", 3, SubjectType.THEORY),
        ("22CS32", "Analog and Digital Electronics", 3, SubjectType.THEORY),
        ("22CSL33", "Data Structures Laboratory", 2, SubjectType.LAB),
    ],
    "AIML": [
        ("22AI31", "Introduction to Artificial Intelligence", 3, SubjectType.THEORY),
        ("22AI32", "Discrete Mathematical Structures", 3, SubjectType.THEORY),
        ("22AIL33", "Artificial Intelligence and Machine Learning Laboratory", 2, SubjectType.LAB),
    ],
}

CAMPUS_LOCATIONS = [
    ("Main Entrance", LocationCategory.MAIN_ENTRANCE, "Primary campus entry point."),
    ("Administrative Block", LocationCategory.ADMIN_BLOCK, "Admissions, accounts and general administration."),
    ("Principal's Office", LocationCategory.PRINCIPAL_OFFICE, "Office of the Principal."),
    ("General Inquiry", LocationCategory.GENERAL_INQUIRY, "Information and student support desk."),
    ("Academic Block", LocationCategory.ACADEMIC_BLOCK, "Houses departments and lecture halls."),
    ("Classrooms", LocationCategory.CLASSROOM, "General classrooms across the academic blocks."),
    ("Computer Laboratories", LocationCategory.COMPUTER_LAB, "Computing and project laboratories."),
    ("Library", LocationCategory.LIBRARY, "Central library and reading rooms."),
    ("Seminar Halls", LocationCategory.SEMINAR_HALL, "Seminar and conference halls."),
    ("Staff Rooms", LocationCategory.STAFF_ROOM, "Faculty and staff rooms."),
    ("Canteen", LocationCategory.CANTEEN, "Campus canteen and refreshment area."),
    ("Hostels", LocationCategory.HOSTEL, "Boys and girls hostel blocks."),
    ("Parking", LocationCategory.PARKING, "Two-wheeler and four-wheeler parking."),
    ("Washrooms", LocationCategory.WASHROOM, "Public washrooms across campus."),
]

DIRECTIONS_PLACEHOLDER = "To be confirmed and updated by the campus administrator."


class Command(BaseCommand):
    help = "Seed NHCE departments, programmes, academic structure, campus directory and demo data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--no-demo-students",
            action="store_true",
            help="Skip creating the demo student accounts.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write(self.style.MIGRATE_HEADING("Seeding NHCE Digital Campus..."))

        self._seed_branding()
        departments = self._seed_departments()
        schemes = self._seed_schemes()
        batches = self._seed_batches(schemes)
        programmes = self._seed_programmes(departments)
        self._seed_semesters_sections(programmes)
        subjects = self._seed_subjects(programmes, schemes)
        admin_user = self._seed_admin()
        teacher = self._seed_teacher(departments)
        self._seed_teaching_assignments(subjects, teacher)
        self._seed_hostel()
        self._seed_campus_locations()
        self._seed_notifications(admin_user)

        if not options["no_demo_students"]:
            self._seed_demo_students(programmes, schemes, batches)

        self.stdout.write(self.style.SUCCESS("NHCE seed data ready."))
        self.stdout.write("")
        self.stdout.write("Demo logins:")
        self.stdout.write(f"  Administrator : {DEMO_ADMIN_USERNAME} / {DEMO_ADMIN_PASSWORD}")
        self.stdout.write(f"  Teacher       : {DEMO_TEACHER_USERNAME} / {DEMO_TEACHER_PASSWORD}")
        if not options["no_demo_students"]:
            self.stdout.write(f"  Students      : 1XY22CS900 / {DEMO_STUDENT_PASSWORD} (first login forces a password change)")
        self.stdout.write("")
        self.stdout.write(
            self.style.WARNING(
                "Subjects seeded here are illustrative placeholders. Replace them with the "
                "verified NHCE curriculum per scheme and batch via the curriculum CSV import."
            )
        )

    # -- branding ---------------------------------------------------------
    def _seed_branding(self):
        config = InstitutionConfig.get_solo()
        config.name = "XYZ College Of Engineering"
        config.short_name = "XYZCE"
        config.app_name = "CampusFlow"
        config.tagline = "Smart Academic & Learning Management Platform"
        config.address = "Bengaluru, Karnataka, India"
        config.save()

        inquiry = GeneralInquiry.get_solo()
        inquiry.office_name = "General Inquiry & Student Support"
        inquiry.office_location = "General Inquiry desk, Administrative Block"
        inquiry.working_hours = "Monday to Saturday, 9:00 AM to 5:00 PM"
        inquiry.support_information = (
            "Contact the General Inquiry desk for admissions, fee and document queries, "
            "or use the Get Help section to reach the appropriate department."
        )
        inquiry.save()
        self.stdout.write("  - Institution branding and Get-Help office configured.")

    # -- structure --------------------------------------------------------
    def _seed_departments(self):
        departments = {}
        for name, code in DEPARTMENTS:
            dept, _ = Department.objects.get_or_create(
                code=code,
                defaults={"name": name},
            )
            departments[code] = dept
        self.stdout.write(f"  - Departments: {len(departments)}")
        return departments

    def _seed_schemes(self):
        schemes = {}
        for name, regulation, year in SCHEMES:
            scheme, _ = AcademicScheme.objects.get_or_create(
                name=name,
                defaults={"regulation_code": regulation, "effective_from_year": year},
            )
            schemes[name] = scheme
        self.stdout.write(f"  - Academic schemes: {len(schemes)}")
        return schemes

    def _seed_batches(self, schemes):
        batches = {}
        for name, year, scheme_name in BATCHES:
            batch, _ = AdmissionBatch.objects.get_or_create(
                name=name,
                defaults={"admission_year": year, "scheme": schemes[scheme_name]},
            )
            batches[name] = batch
        self.stdout.write(f"  - Admission batches: {len(batches)}")
        return batches

    def _seed_programmes(self, departments):
        programmes = {}
        for name, code, dept_code, level, years, semesters in PROGRAMMES:
            programme, _ = Programme.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "department": departments[dept_code],
                    "level": level,
                    "duration_years": years,
                    "total_semesters": semesters,
                },
            )
            programmes[code] = programme
        self.stdout.write(f"  - Programmes: {len(programmes)} (UG + PG)")
        return programmes

    def _seed_semesters_sections(self, programmes):
        sem_count = 0
        section_count = 0
        for programme in programmes.values():
            for number in range(1, programme.total_semesters + 1):
                semester, _ = Semester.objects.get_or_create(
                    programme=programme,
                    number=number,
                    defaults={"label": f"Semester {number}"},
                )
                sem_count += 1
                for label in ("A", "B"):
                    Section.objects.get_or_create(
                        programme=programme,
                        semester=semester,
                        name=label,
                    )
                    section_count += 1
        self.stdout.write(f"  - Semesters: {sem_count} | Sections: {section_count}")

    def _seed_subjects(self, programmes, schemes):
        scheme = schemes["2022 Scheme"]
        created = 0
        for code, programme in programmes.items():
            if programme.level != ProgrammeLevel.UG:
                continue
            department = programme.department

            # Common first-year foundation subjects for every UG programme.
            for number, subj_code, subj_name, credits, subj_type in FOUNDATION_SUBJECTS:
                semester = Semester.objects.get(programme=programme, number=number)
                _, was_created = Subject.objects.get_or_create(
                    code=subj_code,
                    programme=programme,
                    scheme=scheme,
                    batch=None,
                    defaults={
                        "name": subj_name,
                        "department": department,
                        "semester": semester,
                        "credits": credits,
                        "subject_type": subj_type,
                        "is_foundation_common": True,
                    },
                )
                created += int(was_created)

            # Branch-specific semester 3 subjects for CSE and AI & ML.
            for subj_code, subj_name, credits, subj_type in BRANCH_SUBJECTS.get(code, []):
                semester = Semester.objects.get(programme=programme, number=3)
                _, was_created = Subject.objects.get_or_create(
                    code=subj_code,
                    programme=programme,
                    scheme=scheme,
                    batch=None,
                    defaults={
                        "name": subj_name,
                        "department": department,
                        "semester": semester,
                        "credits": credits,
                        "subject_type": subj_type,
                    },
                )
                created += int(was_created)

        self.stdout.write(f"  - Subjects: {created} created")
        return Subject.objects.all()

    # -- users ------------------------------------------------------------
    def _seed_admin(self):
        user, created = User.objects.get_or_create(
            username=DEMO_ADMIN_USERNAME,
            defaults={
                "role": "admin",
                "is_staff": True,
                "is_superuser": True,
                "first_name": "XYZCE",
                "last_name": "Administrator",
                "email": "admin@xyzce.edu.in",
            },
        )
        if created:
            user.set_password(DEMO_ADMIN_PASSWORD)
            user.save()
        self.stdout.write(f"  - Demo administrator: {DEMO_ADMIN_USERNAME}")
        return user

    def _seed_teacher(self, departments):
        user, created = User.objects.get_or_create(
            username=DEMO_TEACHER_USERNAME,
            defaults={
                "role": "teacher",
                "first_name": "Kavitha",
                "last_name": "Rao",
                "email": "faculty@xyzce.edu.in",
            },
        )
        if created:
            user.set_password(DEMO_TEACHER_PASSWORD)
            user.save()
        profile, _ = TeacherProfile.objects.get_or_create(
            user=user,
            defaults={
                "employee_id": DEMO_TEACHER_USERNAME,
                "full_name": "Dr. Kavitha Rao",
                "designation": "Assistant Professor",
                "department": departments["CSE"],
                "email": "faculty@xyzce.edu.in",
            },
        )
        self.stdout.write(f"  - Demo teacher: {DEMO_TEACHER_USERNAME}")
        return profile

    def _seed_teaching_assignments(self, subjects, teacher):
        assigned = 0
        for subject in subjects.filter(code__in=["22CS31", "22CS32", "22CSL33", "22AI31", "22AI32", "22AIL33"]):
            if subject.assigned_teacher_id != teacher.id:
                subject.assigned_teacher = teacher
                subject.save(update_fields=["assigned_teacher"])
            TeachingAssignment.objects.get_or_create(
                teacher=teacher,
                subject=subject,
                section=None,
                academic_year="2025-26",
            )
            assigned += 1
        self.stdout.write(f"  - Teaching assignments: {assigned}")

    def _seed_demo_students(self, programmes, schemes, batches):
        scheme = schemes["2022 Scheme"]
        batch = batches["2022-2026"]
        demo_students = [
            {
                "usn": "1XY22CS900",
                "full_name": "Aarav Sharma",
                "programme_code": "CSE",
                "branch": "CSE",
                "semester": 3,
                "section": "A",
                "subject_codes": ["22CS31", "22CS32", "22CSL33"],
                "total_fees": Decimal("200000"),
                "paid_fees": Decimal("120000"),
                "guardian_name": "Ramesh Sharma",
                "guardian_contact": "9845000001",
            },
            {
                "usn": "1XY22AI901",
                "full_name": "Diya Nair",
                "programme_code": "AIML",
                "branch": "AI & ML",
                "semester": 3,
                "section": "A",
                "subject_codes": ["22AI31", "22AI32", "22AIL33"],
                "total_fees": Decimal("210000"),
                "paid_fees": Decimal("100000"),
                "guardian_name": "Suresh Nair",
                "guardian_contact": "9845000002",
            },
        ]

        for record in demo_students:
            programme = programmes[record["programme_code"]]
            user, created = User.objects.get_or_create(
                username=record["usn"],
                defaults={
                    "role": "student",
                    "must_change_password": True,
                    "first_name": record["full_name"],
                    "email": f"{record['usn'].lower()}@xyzce.edu.in",
                },
            )
            if created:
                user.set_password(DEMO_STUDENT_PASSWORD)
                user.save()

            semester = Semester.objects.get(programme=programme, number=record["semester"])
            section = Section.objects.get(programme=programme, semester=semester, name=record["section"])
            profile, _ = StudentProfile.objects.get_or_create(
                usn=record["usn"],
                defaults={
                    "user": user,
                    "full_name": record["full_name"],
                    "email": f"{record['usn'].lower()}@xyzce.edu.in",
                    "programme": programme,
                    "department": programme.department,
                    "branch": record["branch"],
                    "academic_scheme": scheme,
                    "admission_batch": batch,
                    "academic_year": "2025-26",
                    "semester": semester,
                    "section": section,
                    "guardian_name": record["guardian_name"],
                    "guardian_contact": record["guardian_contact"],
                },
            )
            subjects = Subject.objects.filter(code__in=record["subject_codes"], programme=programme, scheme=scheme)
            profile.subjects.set(subjects)
            FeeRecord.objects.get_or_create(
                student=profile,
                defaults={
                    "total_fees": record["total_fees"],
                    "paid_fees": record["paid_fees"],
                    "academic_year": "2025-26",
                },
            )

        self.stdout.write(f"  - Demo students: {len(demo_students)}")

    # -- hostel / campus / notifications ----------------------------------
    def _seed_hostel(self):
        buildings = [
            ("XYZ Boys Hostel", HostelType.BOYS, "Warden: Campus Hostel Office", "9876543210"),
            ("XYZ Girls Hostel", HostelType.GIRLS, "Warden: Campus Hostel Office", "9876543211"),
        ]
        rooms_created = 0
        for name, hostel_type, warden, contact in buildings:
            building, _ = HostelBuilding.objects.get_or_create(
                name=name,
                defaults={
                    "hostel_type": hostel_type,
                    "description": "Administrator-configurable hostel block.",
                    "facilities": "Wi-Fi, study room, mess, laundry, 24x7 security.",
                    "rules": "Entry before 9:00 PM. Visitors permitted in the visiting area only.",
                    "mess_timings": "Breakfast 7:30-9:00, Lunch 12:30-14:00, Dinner 19:30-21:00",
                    "mess_charges": Decimal("45000"),
                    "warden_name": warden,
                    "warden_contact": contact,
                },
            )
            for number in range(1, 5):
                _, was_created = HostelRoom.objects.get_or_create(
                    building=building,
                    room_number=f"{number:03d}",
                    defaults={
                        "room_type": RoomType.DOUBLE,
                        "total_beds": 2,
                        "rent_per_year": Decimal("85000"),
                    },
                )
                rooms_created += int(was_created)
        self.stdout.write(f"  - Hostel buildings: {len(buildings)} | Rooms: {rooms_created} created")

    def _seed_campus_locations(self):
        created = 0
        for order, (name, category, description) in enumerate(CAMPUS_LOCATIONS):
            _, was_created = CampusLocation.objects.get_or_create(
                name=name,
                defaults={
                    "category": category,
                    "description": description,
                    "directions": DIRECTIONS_PLACEHOLDER,
                    "display_order": order,
                },
            )
            created += int(was_created)
        self.stdout.write(f"  - Campus directory entries: {created} created")

    def _seed_notifications(self, admin_user):
        Notification.objects.get_or_create(
            title="Welcome to CampusFlow — XYZ College Of Engineering",
            defaults={
                "message": (
                    "Access your timetable, attendance, courses, and campus services from one unified platform. "
                    "Change your default password on first login."
                ),
                "category": NotificationCategory.COLLEGE,
                "audience": NotificationAudience.ALL,
                "created_by": admin_user,
            },
        )
        programme = Programme.objects.filter(code="CSE").first()
        semester = Semester.objects.filter(programme=programme, number=3).first() if programme else None
        Notification.objects.get_or_create(
            title="Semester 3 CSE - Internal Assessment Schedule",
            defaults={
                "message": "Internal assessment schedule for semester 3 CSE will be published shortly. Watch this space.",
                "category": NotificationCategory.EXAM,
                "audience": NotificationAudience.STUDENTS,
                "programme": programme,
                "semester": semester,
                "created_by": admin_user,
            },
        )
        self.stdout.write("  - Notifications: 2 seeded")
