# CampusFlow — Smart Academic & Learning Management Platform

A unified, role-based EdTech platform built for **XYZ College Of Engineering**, integrating academic operations (**PS 19A – Attendance & Timetable**) with self-paced skill learning (**PS 14A – Course Catalogue & Enrolment**) in a single Django + SQLite web application.

---

## 1. Tech Stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3.11 + Django 5.2 |
| Frontend | HTML5, CSS3, Vanilla JavaScript, Bootstrap 5, Bootstrap Icons |
| Database | SQLite (`db.sqlite3` default) — configurable for PostgreSQL via env vars |
| Auth & RBAC | Custom role-based `User` model (`student`, `teacher`, `admin`) |
| Charts | Chart.js (student attendance visualizations & admin analytics) |
| Certificates & QR | Pure-Python A4 PDF certificate generator (`courses/certificate_pdf.py`), `qrcode` + Pillow |
| Payments & Refunds | Pluggable gateway (`mock` simulator default; Razorpay API + HMAC webhook support) |

---

## 2. Quick Start (Local Development)

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate        # macOS / Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Apply database migrations
python manage.py migrate

# 4. Seed CampusFlow (XYZ College Of Engineering) demo data
python manage.py seed_campusflow

# 5. Start the development server
python manage.py runserver
```

Open <http://127.0.0.1:8000/>.

### Optional: Create an Additional Superuser

```bash
python manage.py createsuperuser
```

---

## 3. Demo & Database Login Credentials

All accounts verified in `db.sqlite3` (seeded by `seed_campusflow` and student records):

### Administrator
| Username | Name | Role | Password | Notes |
| --- | --- | --- | --- | --- |
| `admin` | NHCE Administrator | Admin (`is_superuser=True`) | `CampusFlow@123` | Full platform + `/django-admin/` access |

### Faculty
| Username | Name | Role | Password | Notes |
| --- | --- | --- | --- | --- |
| `T1001` | Dr. Kavitha Rao | Teacher | `CampusFlow@123` | CSE HOD & assigned subjects/courses |
| `T1002` | Prof. Arvind Kulkarni | Teacher | `CampusFlow@123` | AIML HOD & assigned subjects/courses |
| `T1003` | Dr. Meenakshi Iyer | Teacher | `CampusFlow@123` | ECE HOD & assigned subjects/courses |

### Students
| Username | Name | Role | Password | Notes |
| --- | --- | --- | --- | --- |
| `CF22CS01` | Rohan Verma | Student | `CampusFlow@123` | CampusFlow demo student (CSE Sem 3 Sec A) |
| `CF22CS02` | Ananya Reddy | Student | `CampusFlow@123` | CampusFlow demo student (CSE Sem 3 Sec A) |
| `CF22AI01` | Kabir Menon | Student | `CampusFlow@123` | CampusFlow demo student (AIML Sem 3 Sec A) |
| `1XY22CS900` | Aarav Sharma | Student | `12345` | Forces password change on first login |
| `1XY22AI901` | Diya Nair | Student | `12345` | Forces password change on first login |
| `1NH22AI901` | Diya Nair | Student | `12345` | Forces password change on first login |
| `26MCA125-T` | Amith Naik | Student | `12345` | Forces password change on first login |
| `1NH22CS900` | Aarav Sharma | Student | *Custom password* | Already changed from `12345`; reset via `/django-admin/` if needed |

> Change all demo passwords before any real deployment.

---

## 4. Core Features

### Attendance, Timetable & Medical Leave (PS 19A)
- **Timetable Management:** Programme, semester, and section timetables with server-side faculty and classroom conflict checks.
- **Faculty Attendance & 48-Hour Lock:** Assigned-subject attendance marking (`Present`, `Absent`, `On Duty`) without duplicate sessions; server-enforced 48-hour edit window after which sessions lock automatically.
- **Immutable Attendance Audit Log:** Records initial markings and every modification with actor, timestamps, previous/new status, and reason.
- **75% Shortage Alerts:** Automatic subject-wise percentage tracking and consecutive classes needed calculation; holidays are excluded from conducted class counts.
- **Student Attendance Calendar:** Monthly interactive calendar (`Green` = Present / Approved Medical Leave, `Red` = Absent / Rejected Leave, `Black` = Pending / Under Review Leave, `Yellow` = Holiday) with per-day subject breakdown.
- **Medical Leave & Approval System:** Students submit absence reasons and upload PDF/JPG/PNG certificates stored privately (`private_media/`, never public URLs). Faculty/HOD review and approve/reject with full audit history and admin-configurable submission deadlines & attendance policy.

### Course Catalogue, Assessments, Certificates & Refunds (PS 14A)
- **Course Catalogue & Integrated LMS:** Searchable and filterable catalogue linked to academic subjects, programmes, and difficulty levels. Official attendance remains strictly separate from online course completion.
- **Simulated Checkout Gateway:** Paid courses route through a demo checkout (UPI / Card / Net Banking) supporting simulated success, cancellation, and failure with unique transaction IDs and receipts (never collects real card/CVV/UPI PINs).
- **Sequential Modules & Strict Assessments:** Next module unlocks only after completing learning material and passing the randomized, timed MCQ test (`80%` default pass mark, `3` attempts default). Direct URL access to locked modules returns `403`.
- **Automatic Course Completion & 7-Day Milestone:** Passing all module tests automatically creates a `CourseCompletion` record and awards the **Fast Starter** badge if `>=20%` is completed within 7 days of enrolment.
- **Course Completion Certificate (PDF):** Automatically generates a unique `CourseCertificate` upon completion and provides a **Download Certificate** button (`My Courses`, `Course Workspace`, `Course Details`, and Admin registry). Generates an A4-landscape PDF containing **XYZ College Of Engineering**, student name & USN from the database, course title, actual completion date, unique certificate ID, and a clearly labelled **Dummy Signature** (`Course Coordinator`).
- **7-Day Course Refund System:** Paid enrolments reaching `>=20%` assessment-verified progress within 7 days of enrolment can submit a refund request within the same 7-day window back to the original payment source. Includes confirmation dialog, duplicate prevention, gateway webhook verification (`HMAC-SHA256`), immutable `CourseRefundAuditLog`, targeted student notifications, Admin Refund Management & Retry dashboard, and automatic course access revocation upon confirmed refund while preserving historical progress and payment records.

### Role-Based Dashboards
- **Student Dashboard:** Clean, focused overview of today's timetable, overall attendance & shortage alerts, enrolled courses, progress, and upcoming tests.
- **Faculty Dashboard:** Today's schedule, quick attendance marking, 48-hour edit history, medical leave reviews, managed courses, module/question bank authoring, and student progress analytics.
- **Admin Dashboard:** Platform KPIs, Chart.js analytics, student/faculty/academic setup, timetable & holiday management, attendance shortage & lock reports, leave policy settings, simulated payments, refund management, and completion certificates.

---

## 5. CSV Imports (Students & Curriculum)

- **Student Import (`Students → Import Students`):** 3-step upload → preview/validate → confirm flow using [`sample_students.csv`](sample_students.csv). Default imported student password: `12345` (mandatory password change on first login).
- **Curriculum Import (`Academics → Curriculum CSV import`):** Imports subjects across programmes, departments, schemes, semesters, and batches (`code,name,programme_code,department_code,scheme_name,semester_number,credits,subject_type,batch_name`).

---

## 6. Environment Variables

Copy `.env.example` to `.env` if needed (all settings have safe development defaults):

| Variable | Purpose |
| --- | --- |
| `DJANGO_SECRET_KEY` | Django secret key (override in production) |
| `DJANGO_DEBUG` | `True` / `False` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames |
| `POSTGRES_DB` | Optional PostgreSQL DB name (uses SQLite when empty) |
| `DEFAULT_STUDENT_PASSWORD` | Default password for CSV-imported students (`12345`) |
| `PAYMENT_PROVIDER` | `mock` (default demo simulator) or `razorpay` |
| `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` | Razorpay API credentials (optional, production/test mode) |
| `RAZORPAY_WEBHOOK_SECRET` | HMAC-SHA256 secret for verifying `/courses/webhooks/refund/` |

---

## 7. Security Highlights

- Role-based access decorators enforced on every backend route (`@student_required`, `@teacher_required`, `@admin_required`, `@teacher_or_admin_required`).
- CSRF protection across all forms; private medical certificates served only through authenticated permission-checked views.
- Server-side validation for 48-hour attendance locks, sequential module locking, timed test grading, refund eligibility (`20%` within 7 days), and gateway webhook HMAC signatures.

---

## 8. Testing

Run system checks and the full test suite (`32` tests across `core`, `attendance`, and `courses`):

```bash
python manage.py makemigrations --check --dry-run
python manage.py check
python manage.py test
```

---

## 9. Project Structure

```text
nhce_digital_campus/    Project settings, root URLs, WSGI/ASGI
core/                   Landing, branding, campus directory/Get Help, seed_campusflow & seed_nhce
accounts/               Custom User model, Student/Teacher profiles, RBAC, password middleware
academics/              Departments, programmes, schemes, batches, semesters, subjects
attendance/             Timetables, attendance marking, 48h lock, audit log, calendar, medical leaves
courses/                Catalogue, checkout, modules/MCQs, milestones, PDF certificates, 7-day refunds
students/               Student CSV import, profiles, digital QR ID
materials/              Subject study materials and recorded classes
assessments/            Practice tests and submissions
documents/              Student document submissions and verification
fees/                   Institutional fee records, payments, receipts
hostel/                 Hostel buildings, rooms, applications, complaints
campus/                 Campus directory and QR sheets
notifications/          Targeted announcements & personal refund notifications
dashboard/              Role-based Student, Faculty, and Admin dashboards
static/                 CampusFlow CSS and JavaScript
templates/              Shared base layout and per-app Bootstrap 5 templates
```
