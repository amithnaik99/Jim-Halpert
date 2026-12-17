# NHCE Digital Campus

A complete, responsive College Management Web Application built for
**NEW HORIZON COLLEGE OF ENGINEERING (NHCE)**, Bengaluru — an autonomous
engineering college affiliated to Visvesvaraya Technological University (VTU).

The application unifies student management, teacher tools, academic resources,
campus navigation, fee payments, hostel management, document tracking and
communication into a single mobile-first platform with role-based access for
**Students, Teachers and Administrators**.

---

## 1. Tech stack

| Layer          | Technology                                              |
| -------------- | ------------------------------------------------------- |
| Backend        | Python 3.11 + Django 5.2                                |
| Frontend       | HTML5, CSS3, JavaScript, Bootstrap 5, Bootstrap Icons    |
| Database       | SQLite (default) — switchable to PostgreSQL via env vars |
| Auth           | Django authentication with custom role-based User model  |
| Charts         | Chart.js (administrator analytics dashboard)             |
| QR codes       | `qrcode` + Pillow (campus locations, digital student ID) |
| Payments       | Pluggable gateway — offline-safe **mock** provider by default; Razorpay test-mode stub included |

---

## 2. Quick start (local development)

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate        # macOS / Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Apply database migrations
python manage.py migrate

# 4. Load the NHCE programme catalogue and demo data
python manage.py seed_nhce

# 5. Run the development server
python manage.py runserver
```

Open <http://127.0.0.1:8000/>.

### Optional: create a superuser

`seed_nhce` already creates a demo administrator. To create your own Django
admin account as well:

```bash
python manage.py createsuperuser
```

---

## 3. Demo logins

Created by `python manage.py seed_nhce`:

| Role          | Username     | Password        | Notes                                             |
| ------------- | ------------ | --------------- | ------------------------------------------------- |
| Administrator | `admin`      | `NHCEDemo@123`  | Full system access + Django admin at `/django-admin/` |
| Teacher       | `T1001`      | `NHCEDemo@123`  | Assigned to CSE / AI&ML semester-3 subjects       |
| Student       | `1NH22CS900` | `12345`         | Forces a password change on first login           |
| Student       | `1NH22AI901` | `12345`         | Forces a password change on first login           |

**Student credentials:** username = **USN**, default password = **12345**.
Accounts are created **only** through the administrator's CSV import, and every
student must change the default password on first login.

> Change all demo passwords before any real deployment.

---

## 4. Roles and features

### Student
- Personal dashboard: name, USN, programme/branch, department, semester, section,
  batch, subjects, assigned faculty, fee status, notifications and campus services.
- Digital student ID with QR code.
- Subject list, study materials, recorded classes and saved materials.
- Practice tests (marks kept **separate** from official university results) and
  document submission/review tracking.
- Fees overview with online payment (UPI / debit / credit / net banking) and
  downloadable receipts.
- Hostel room browsing, applications and complaints.
- Public campus navigation and the Get Help section.
- Anonymous complaint redirect (no identifying information collected).

### Teacher
- Dashboard with assigned subjects, submissions to review and material counts.
- Upload study materials and recorded classes.
- Create practice tests and review submissions for their own tests.
- Review document submissions (status changes notify the student).
- Publish targeted notifications (where permitted).

### Administrator
- Analytics dashboard with Chart.js (students, teachers, fees, hostel occupancy).
- Import students from CSV (NHCE format) with preview, validation and reports.
- Manage students, programmes, schemes, batches, semesters, sections and subjects.
- Curriculum CSV import and syllabus upload.
- Manage hostel buildings/rooms/applications/complaints.
- Manage fees, record offline payments and view transactions.
- Manage the campus directory and generate QR sheets.
- Publish notifications targeted by programme/department/semester/section.
- Edit NHCE branding and the Get Help office details.

---

## 5. Student CSV import (NHCE format)

Go to **Students → Import Students**. The three-step flow is
**upload → preview/validate → confirm**, and it never assigns random data:
every programme/department/scheme/batch/semester/section/subject combination is
validated and invalid rows are reported with reasons.

Expected columns:

```
USN, Full Name, Email, Phone Number, Programme, Programme Code, Department,
Branch, Academic Scheme, Admission Batch, Academic Year, Semester, Section,
Subject Codes, Total Fees, Paid Fees, Pending Fees, Guardian Name, Guardian Contact
```

- Download the template from within the app, or use the bundled
  [`sample_students.csv`](sample_students.csv).
- Multiple subject codes may be separated by `;`, `,` or `|`.

---

## 6. Curriculum and academic data

- The programme catalogue, schemes, batches, semesters and subjects are all
  **data-driven** — administrators maintain them without touching source code.
- Multiple academic schemes and admission batches can coexist; different batches
  may follow different schemes.
- Curriculum can be imported via CSV (**Academics → Curriculum CSV import**) with
  columns: `code,name,programme_code,department_code,scheme_name,semester_number,credits,subject_type,batch_name`.
- Students are **never** promoted automatically; an authorised administrator must
  update the semester.

> **Note on seeded subjects:** `seed_nhce` creates clearly-labelled *illustrative*
> first-year foundation subjects and a small branch set (matching the CSV template)
> so the app is runnable immediately. Replace them with the verified NHCE curriculum
> for each scheme and batch before enabling real admissions.

---

## 7. Payments

- Provider is selected by `PAYMENT_PROVIDER`. The default **`mock`** provider works
  fully offline for demonstrations; success is decided **server-side only**.
- To use Razorpay test mode, set `PAYMENT_PROVIDER=razorpay` and provide
  `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` (test keys). Keys are read from the
  environment and are never committed.
- Administrators can record offline/counter payments, which are included in the
  student's paid-fees total.

---

## 8. Environment variables

Copy `.env.example` to `.env` and edit as needed. All values have safe local
defaults, so `.env` is optional in development. Key variables:

| Variable                   | Purpose                                             |
| -------------------------- | --------------------------------------------------- |
| `DJANGO_SECRET_KEY`        | Secret key (set a long random value in production)  |
| `DJANGO_DEBUG`             | `True`/`False`                                      |
| `DJANGO_ALLOWED_HOSTS`     | Comma-separated hosts                               |
| `POSTGRES_DB`              | Set to switch from SQLite to PostgreSQL             |
| `DEFAULT_STUDENT_PASSWORD` | Default password for imported students (`12345`)    |
| `ANONYMOUS_COMPLAINT_URL`  | External anonymous complaint URL                    |
| `PAYMENT_PROVIDER`         | `mock` (default) or `razorpay`                      |
| `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` | Razorpay test keys (optional)          |
| `SMS_ENABLED`              | Reserved for optional SMS notifications (off)       |

---

## 9. Security

- Passwords are hashed by Django's authentication system (never stored in plain text).
- Mandatory first-login password change is enforced by middleware until completed;
  students are signed out after changing it.
- Role-based access control via decorators; students only ever see their own data.
- CSRF protection on all forms; secure-cookie and security headers enabled when
  `DEBUG=False`.
- Payment success is verified server-side; uploaded files are validated.
- Secrets are read from environment variables and are not committed.

---

## 10. Deployment notes

1. Set real environment variables (`DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`,
   `DJANGO_ALLOWED_HOSTS`, and `POSTGRES_*` if using PostgreSQL).
2. `python manage.py migrate` and `python manage.py collectstatic`.
3. Serve with a production WSGI/ASGI server (e.g. Gunicorn + Nginx); WhiteNoise is
   included for static file serving.
4. Configure media storage and backups for the database.

---

## 11. Testing

End-to-end workflow tests (seed → CSV import → account creation → first login →
password change → dashboard) live in `core/tests.py`:

```bash
python manage.py test core
```

---

## 12. Project structure

```
nhce_digital_campus/    Project settings, URLs, WSGI/ASGI
core/                   Landing, campus navigation, Get Help, branding, seed command
accounts/               Custom User, Student/Teacher profiles, auth, RBAC
academics/              Departments, programmes, schemes, batches, semesters, subjects
students/               NHCE-format CSV import, student pages, digital ID
materials/              Study materials and recorded classes
assessments/            Practice tests and submissions
documents/              Document upload and review tracking
fees/                   Fee records, payments, receipts
hostel/                 Buildings, rooms, applications, complaints
campus/                 Campus directory and QR codes
notifications/          Targeted announcements
dashboard/              Role-based dashboards
static/                 NHCE theme CSS and JavaScript
templates/              Shared and per-app templates
```
