"""CSV import + student creation service for NHCE-format student records.

The importer is deliberately forgiving about *formatting* (header names,
column order, delimiters, semester notation) but strict about *data*: every
programme/scheme/semester/subject combination is validated before a student is
created and no subjects are ever assigned randomly. Valid rows are imported;
invalid rows are reported back to the administrator with reasons, while
non-fatal problems surface as warnings.
"""

import csv
import io
import re
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction

from academics.models import (
    AcademicScheme,
    AdmissionBatch,
    Department,
    Programme,
    Section,
    Semester,
    Subject,
)
from fees.models import FeeRecord

User = get_user_model()

# Canonical NHCE import columns (only these names are stored internally).
EXPECTED_COLUMNS = [
    "USN",
    "Full Name",
    "Email",
    "Phone Number",
    "Programme",
    "Programme Code",
    "Department",
    "Branch",
    "Academic Scheme",
    "Admission Batch",
    "Academic Year",
    "Semester",
    "Section",
    "Subject Codes",
    "Total Fees",
    "Paid Fees",
    "Pending Fees",
    "Guardian Name",
    "Guardian Contact",
]

# Only these are truly required. Everything else can be inferred or left blank.
REQUIRED_COLUMNS = ["USN", "Full Name", "Semester"]

# Accepted spellings mapped to the canonical column name. Matching is
# case-insensitive and ignores underscores, dots and repeated spaces.
HEADER_ALIASES = {
    "usn": "USN",
    "university seat number": "USN",
    "university seat no": "USN",
    "seat number": "USN",
    "roll no": "USN",
    "roll number": "USN",
    "register number": "USN",
    "reg no": "USN",
    "reg number": "USN",
    "student id": "USN",
    "full name": "Full Name",
    "name": "Full Name",
    "student name": "Full Name",
    "email": "Email",
    "email id": "Email",
    "email address": "Email",
    "mail": "Email",
    "phone": "Phone Number",
    "phone number": "Phone Number",
    "phone no": "Phone Number",
    "mobile": "Phone Number",
    "mobile number": "Phone Number",
    "mobile no": "Phone Number",
    "contact": "Phone Number",
    "contact number": "Phone Number",
    "programme": "Programme",
    "program": "Programme",
    "programme name": "Programme",
    "program name": "Programme",
    "course": "Programme",
    "course name": "Programme",
    "programme code": "Programme Code",
    "program code": "Programme Code",
    "course code": "Programme Code",
    "department": "Department",
    "dept": "Department",
    "department name": "Department",
    "dept name": "Department",
    "branch": "Branch",
    "branch name": "Branch",
    "academic scheme": "Academic Scheme",
    "scheme": "Academic Scheme",
    "scheme name": "Academic Scheme",
    "regulation": "Academic Scheme",
    "admission batch": "Admission Batch",
    "batch": "Admission Batch",
    "batch name": "Admission Batch",
    "admission year": "Academic Year",
    "academic year": "Academic Year",
    "year": "Academic Year",
    "semester": "Semester",
    "sem": "Semester",
    "semester number": "Semester",
    "semester no": "Semester",
    "sem no": "Semester",
    "section": "Section",
    "sec": "Section",
    "subject codes": "Subject Codes",
    "subject code": "Subject Codes",
    "subjects": "Subject Codes",
    "subject": "Subject Codes",
    "total fees": "Total Fees",
    "total fee": "Total Fees",
    "tuition fees": "Total Fees",
    "paid fees": "Paid Fees",
    "paid fee": "Paid Fees",
    "amount paid": "Paid Fees",
    "fees paid": "Paid Fees",
    "pending fees": "Pending Fees",
    "pending fee": "Pending Fees",
    "balance fees": "Pending Fees",
    "guardian name": "Guardian Name",
    "parent name": "Guardian Name",
    "guardian": "Guardian Name",
    "guardian contact": "Guardian Contact",
    "guardian phone": "Guardian Contact",
    "guardian number": "Guardian Contact",
    "parent contact": "Guardian Contact",
    "admission number": "Admission Number",
    "admission no": "Admission Number",
    "date of birth": "Date of Birth",
    "dob": "Date of Birth",
    "birth date": "Date of Birth",
}

_ROMAN_SEMESTERS = {
    "i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6,
    "vii": 7, "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12,
}


def _norm_header(value):
    """Normalise a raw header cell for alias lookup."""
    text = str(value or "").strip().lower().replace("_", " ").replace(".", " ")
    return " ".join(text.split())


def normalize_headers(headers):
    """Map raw CSV headers to the canonical column names, preserving order."""
    canonical = []
    for header in headers:
        key = _norm_header(header)
        canonical.append(HEADER_ALIASES.get(key, str(header or "").strip()))
    return canonical


def sample_csv_text():
    """Return a downloadable sample CSV template with two illustrative rows."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(EXPECTED_COLUMNS)
    writer.writerow([
        "1XY22CS001", "Aarav Sharma", "aarav.sharma@xyzce.edu.in", "9876500001",
        "Computer Science & Engineering", "CSE", "Computer Science & Engineering", "CSE",
        "2022 Scheme", "2022-2026", "2025-26", "3", "A",
        "22CS31;22CS32;22CSL33", "200000", "120000", "80000", "Ramesh Sharma", "9845000001",
    ])
    writer.writerow([
        "1XY22AI002", "Diya Nair", "diya.nair@xyzce.edu.in", "9876500002",
        "Artificial Intelligence & Machine Learning", "AIML", "Artificial Intelligence & Machine Learning", "AI & ML",
        "2022 Scheme", "2022-2026", "2025-26", "3", "A",
        "22AI31;22AI32;22AIL33", "210000", "100000", "110000", "Suresh Nair", "9845000002",
    ])
    return buffer.getvalue()


def _dec(value):
    text = str(value or "").strip().replace(",", "").replace("₹", "").replace("Rs.", "").strip()
    if not text:
        return Decimal("0.00")
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        raise ValueError(f"'{value}' is not a valid amount")


def _split_codes(value):
    if not value:
        return []
    for sep in [";", ",", "|", "/"]:
        value = value.replace(sep, ";")
    return [code.strip().upper() for code in value.split(";") if code.strip()]


def _parse_semester(value):
    """Accept '3', '3rd', 'Semester 3', 'III', 'sem-3', etc."""
    text = str(value or "").strip().lower()
    if not text:
        return None
    match = re.search(r"\d+", text)
    if match:
        return int(match.group())
    token = re.sub(r"[^a-z]", "", text)
    return _ROMAN_SEMESTERS.get(token)


def _detect_delimiter(sample):
    """Pick the most likely delimiter from the header line."""
    candidates = [",", ";", "\t", "|"]
    first_line = next((line for line in sample.splitlines() if line.strip()), "")
    counts = {delimiter: first_line.count(delimiter) for delimiter in candidates}
    best = max(candidates, key=lambda delimiter: counts[delimiter])
    return best if counts[best] > 0 else ","


def parse_csv(file_obj):
    """Read an uploaded CSV into ``(headers, rows)``.

    The delimiter is detected from the header line so comma-, semicolon- and
    tab-separated files (and Excel exports) all work. Rows are ``list[str]``.
    """
    raw = file_obj.read()
    text = raw.decode("utf-8-sig", errors="replace") if isinstance(raw, bytes) else raw
    delimiter = _detect_delimiter(text[:4096])
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [row for row in reader if any(str(cell).strip() for cell in row)]
    if not rows:
        return [], []
    headers = [str(h).strip() for h in rows[0]]
    return headers, rows[1:]


def validate_headers(headers):
    """Return the list of required columns that are missing (after aliasing)."""
    canonical = set(normalize_headers(headers))
    missing = []
    for column in REQUIRED_COLUMNS:
        if column not in canonical:
            missing.append(column)
    if "Programme" not in canonical and "Programme Code" not in canonical:
        missing.append("Programme (or Programme Code)")
    return missing


def validate_row(row, headers, index, seen_usns):
    """Validate a single data row. Returns a dict describing the outcome.

    ``errors`` block the import for that row; ``warnings`` are informational
    and the row is still imported.
    """
    canonical_headers = normalize_headers(headers)
    data = {canonical_headers[i]: (str(row[i]).strip() if i < len(row) else "") for i in range(len(canonical_headers))}
    errors = []
    warnings = []
    usn = data.get("USN", "").upper()

    if not usn:
        errors.append("USN is required.")
    elif usn in seen_usns:
        errors.append(f"Duplicate USN '{usn}' within the uploaded file.")
    else:
        seen_usns.add(usn)

    if not data.get("Full Name"):
        errors.append("Full Name is required.")

    # ---- Programme (by code or name) ------------------------------------
    programme = None
    code = data.get("Programme Code", "").strip()
    name = data.get("Programme", "").strip()
    if code:
        programme = Programme.objects.filter(code__iexact=code).first()
    if programme is None and name:
        programme = Programme.objects.filter(name__iexact=name).first()
    if programme is None:
        errors.append(f"Programme '{code or name}' not found in the XYZ College Of Engineering programme catalogue.")
    elif not programme.is_active:
        errors.append(f"Programme '{programme.code}' is inactive and cannot accept admissions.")

    # ---- Department (optional; inferred from the programme) -------------
    department = None
    dept_value = data.get("Department", "").strip()
    if dept_value:
        department = (
            Department.objects.filter(code__iexact=dept_value).first()
            or Department.objects.filter(name__iexact=dept_value).first()
        )
        if department is None:
            warnings.append(f"Department '{dept_value}' not found; using the programme's department instead.")
        elif programme and programme.department_id != department.id:
            errors.append(f"Department '{department.name}' does not match programme '{programme.code}'.")
    if department is None and programme is not None:
        department = programme.department

    # ---- Scheme / Batch (optional) --------------------------------------
    scheme = None
    scheme_value = data.get("Academic Scheme", "").strip()
    if scheme_value:
        scheme = AcademicScheme.objects.filter(name__iexact=scheme_value).first()
        if scheme is None:
            warnings.append(f"Academic scheme '{scheme_value}' not found; imported without a scheme.")

    batch = None
    batch_value = data.get("Admission Batch", "").strip()
    if batch_value:
        batch = AdmissionBatch.objects.filter(name__iexact=batch_value).first()
        if batch is None:
            warnings.append(f"Admission batch '{batch_value}' not found; imported without a batch.")
        elif scheme and batch.scheme_id != scheme.id:
            errors.append(f"Batch '{batch.name}' does not follow scheme '{scheme.name}'.")

    # ---- Semester (required, tolerant parsing) --------------------------
    semester = None
    sem_value = data.get("Semester", "").strip()
    sem_number = _parse_semester(sem_value)
    if not sem_value:
        errors.append("Semester is required.")
    elif sem_number is None:
        errors.append(f"Semester '{sem_value}' could not be understood. Use a number such as 3.")
    elif programme is not None:
        semester = Semester.objects.filter(programme=programme, number=sem_number).first()
        if semester is None:
            errors.append(f"Semester {sem_number} is not configured for {programme.code}.")

    # ---- Section (optional) ---------------------------------------------
    section = None
    section_value = data.get("Section", "").strip()
    if section_value and programme and semester:
        section = Section.objects.filter(programme=programme, semester=semester, name__iexact=section_value).first()
        if section is None:
            errors.append(f"Section '{section_value}' does not exist for {programme.code} semester {semester.number}.")

    # ---- Subjects (optional; validated only when provided) --------------
    subject_codes = _split_codes(data.get("Subject Codes", ""))
    subjects = []
    if not subject_codes:
        warnings.append("No subject codes provided; the student was imported without subjects.")
    else:
        scope = Subject.objects.filter(code__in=subject_codes)
        found = {s.code.upper(): s for s in scope}
        for code_item in subject_codes:
            subject = found.get(code_item)
            if subject is None:
                errors.append(f"Subject code '{code_item}' does not exist.")
                continue
            if programme and subject.programme_id != programme.id:
                errors.append(f"Subject '{code_item}' does not belong to programme {programme.code}.")
                continue
            if semester and subject.semester_id != semester.id:
                errors.append(f"Subject '{code_item}' is not offered in semester {semester.number}.")
                continue
            if scheme and subject.scheme_id != scheme.id:
                errors.append(f"Subject '{code_item}' is not part of scheme {scheme.name}.")
                continue
            if batch and subject.batch_id and subject.batch_id != batch.id:
                errors.append(f"Subject '{code_item}' is not mapped to batch {batch.name}.")
                continue
            subjects.append(subject)

    # ---- Fees -----------------------------------------------------------
    try:
        total_fees = _dec(data.get("Total Fees"))
        paid_fees = _dec(data.get("Paid Fees"))
    except ValueError as exc:
        errors.append(str(exc))
        total_fees = paid_fees = Decimal("0.00")
    if paid_fees > total_fees:
        errors.append("Paid fees cannot be greater than total fees.")

    # ---- Existing USN ---------------------------------------------------
    if usn and User.objects.filter(username__iexact=usn).exists():
        errors.append(f"A user account with USN '{usn}' already exists.")

    return {
        "row_number": index,
        "usn": usn,
        "full_name": data.get("Full Name", ""),
        "data": data,
        "errors": errors,
        "warnings": warnings,
        "valid": not errors,
        "resolved": {
            "programme": programme,
            "department": department,
            "scheme": scheme,
            "batch": batch,
            "semester": semester,
            "section": section,
            "subjects": subjects,
            "total_fees": total_fees,
            "paid_fees": paid_fees,
        },
    }


def create_student_account(
    *,
    usn,
    full_name,
    programme,
    department=None,
    branch="",
    scheme=None,
    batch=None,
    academic_year="",
    semester=None,
    section=None,
    subjects=None,
    email="",
    phone="",
    admission_number="",
    date_of_birth=None,
    guardian_name="",
    guardian_contact="",
    total_fees=None,
    paid_fees=None,
    profile_photo=None,
):
    """Create a student login + profile + fee record.

    Used by both the CSV importer and the administrator's manual "Add student"
    screen so account creation behaves identically everywhere.
    """
    from accounts.models import StudentProfile

    usn = (usn or "").strip().upper()
    user = User.objects.create_user(
        username=usn,
        password=settings.DEFAULT_STUDENT_PASSWORD,
        role="student",
        must_change_password=True,
        email=email or "",
        phone=phone or "",
        first_name=(full_name or "")[:150],
    )
    profile = StudentProfile.objects.create(
        user=user,
        usn=usn,
        full_name=full_name or "",
        email=email or "",
        phone=phone or "",
        admission_number=admission_number or "",
        date_of_birth=date_of_birth or None,
        programme=programme,
        department=department or (programme.department if programme else None),
        branch=branch or (programme.name if programme else ""),
        academic_scheme=scheme,
        admission_batch=batch,
        academic_year=academic_year or "",
        semester=semester,
        section=section,
        guardian_name=guardian_name or "",
        guardian_contact=guardian_contact or "",
        profile_photo=profile_photo,
    )
    if subjects:
        profile.subjects.set(subjects)
    FeeRecord.objects.create(
        student=profile,
        total_fees=total_fees if total_fees is not None else Decimal("0.00"),
        paid_fees=paid_fees if paid_fees is not None else Decimal("0.00"),
        academic_year=academic_year or "",
    )
    return user, profile


@transaction.atomic
def import_valid_rows(results):
    """Create users, profiles, fee records and subject links for valid rows."""
    created, failed = 0, []
    for result in results:
        if not result["valid"]:
            continue
        data = result["data"]
        resolved = result["resolved"]
        usn = result["usn"]
        try:
            create_student_account(
                usn=usn,
                full_name=data.get("Full Name", ""),
                email=data.get("Email", ""),
                phone=data.get("Phone Number", ""),
                admission_number=data.get("Admission Number", ""),
                programme=resolved["programme"],
                department=resolved["department"],
                branch=data.get("Branch", "") or (resolved["programme"].name if resolved["programme"] else ""),
                scheme=resolved["scheme"],
                batch=resolved["batch"],
                academic_year=data.get("Academic Year", ""),
                semester=resolved["semester"],
                section=resolved["section"],
                subjects=resolved["subjects"],
                guardian_name=data.get("Guardian Name", ""),
                guardian_contact=data.get("Guardian Contact", ""),
                total_fees=resolved["total_fees"],
                paid_fees=resolved["paid_fees"],
            )
            created += 1
        except Exception as exc:  # pragma: no cover - defensive
            failed.append({"usn": usn, "error": str(exc)})
    return created, failed
