"""Views for the academics app: hub, catalogue CRUD and curriculum CSV import.

All views are restricted to administrators via ``@admin_required``. Delete
actions accept POST only; a GET renders a confirmation page instead.
"""

import csv
import io

from django.contrib import messages
from django.db import IntegrityError
from django.db.models import ProtectedError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from accounts.decorators import admin_required

from .forms import (
    AcademicSchemeForm,
    AdmissionBatchForm,
    CurriculumImportForm,
    DepartmentForm,
    ProgrammeForm,
    SectionForm,
    SemesterForm,
    SubjectForm,
    TeachingAssignmentForm,
)
from .models import (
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


# ---------------------------------------------------------------------------
# Shared CRUD helpers
# ---------------------------------------------------------------------------

def _render_list(request, template, queryset, title, select_related=None):
    """Render a catalogue list page with an optional ``select_related``."""
    if select_related:
        queryset = queryset.select_related(*select_related)
    return render(request, template, {"objects": queryset, "list_title": title})


def _handle_form(request, form_class, instance, title, list_url_name, success_msg):
    """Create/update helper shared by every catalogue entity."""
    if request.method == "POST":
        form = form_class(request.POST, request.FILES, instance=instance)
        if form.is_valid():
            form.save()
            messages.success(request, success_msg)
            return redirect(list_url_name)
    else:
        form = form_class(instance=instance)
    return render(
        request,
        "academics/_form.html",
        {"form": form, "form_title": title, "cancel_url": reverse(list_url_name)},
    )


def _delete(request, instance, verbose_name, list_url_name):
    """Delete helper: POST performs the delete, GET shows a confirm page."""
    if request.method == "POST":
        try:
            instance.delete()
            messages.success(request, f"{verbose_name.capitalize()} deleted.")
        except ProtectedError:
            messages.error(
                request,
                f"Cannot delete this {verbose_name}: other records still depend on it.",
            )
        return redirect(list_url_name)
    return render(
        request,
        "academics/confirm_delete.html",
        {
            "object": instance,
            "verbose_name": verbose_name,
            "cancel_url": reverse(list_url_name),
        },
    )


# ---------------------------------------------------------------------------
# Hub
# ---------------------------------------------------------------------------

@admin_required
def manage(request):
    """Academics hub showing counts of every catalogue entity."""
    return render(
        request,
        "academics/manage.html",
        {
            "department_count": Department.objects.count(),
            "programme_count": Programme.objects.count(),
            "scheme_count": AcademicScheme.objects.count(),
            "batch_count": AdmissionBatch.objects.count(),
            "semester_count": Semester.objects.count(),
            "section_count": Section.objects.count(),
            "subject_count": Subject.objects.count(),
            "assignment_count": TeachingAssignment.objects.count(),
        },
    )


# ---------------------------------------------------------------------------
# Departments
# ---------------------------------------------------------------------------

@admin_required
def department_list(request):
    return _render_list(
        request,
        "academics/department_list.html",
        Department.objects.all(),
        "Departments",
        select_related=["hod"],
    )


@admin_required
def department_create(request):
    return _handle_form(
        request, DepartmentForm, None, "Add department", "academics:department_list", "Department created."
    )


@admin_required
def department_edit(request, pk):
    obj = get_object_or_404(Department, pk=pk)
    return _handle_form(
        request, DepartmentForm, obj, f"Edit {obj.name}", "academics:department_list", "Department updated."
    )


@admin_required
def department_delete(request, pk):
    obj = get_object_or_404(Department, pk=pk)
    return _delete(request, obj, "department", "academics:department_list")


# ---------------------------------------------------------------------------
# Programmes
# ---------------------------------------------------------------------------

@admin_required
def programme_list(request):
    return _render_list(
        request,
        "academics/programme_list.html",
        Programme.objects.all(),
        "Programmes",
        select_related=["department"],
    )


@admin_required
def programme_create(request):
    return _handle_form(
        request, ProgrammeForm, None, "Add programme", "academics:programme_list", "Programme created."
    )


@admin_required
def programme_edit(request, pk):
    obj = get_object_or_404(Programme, pk=pk)
    return _handle_form(
        request, ProgrammeForm, obj, f"Edit {obj.name}", "academics:programme_list", "Programme updated."
    )


@admin_required
def programme_delete(request, pk):
    obj = get_object_or_404(Programme, pk=pk)
    return _delete(request, obj, "programme", "academics:programme_list")


# ---------------------------------------------------------------------------
# Academic schemes
# ---------------------------------------------------------------------------

@admin_required
def scheme_list(request):
    return _render_list(
        request, "academics/scheme_list.html", AcademicScheme.objects.all(), "Academic schemes"
    )


@admin_required
def scheme_create(request):
    return _handle_form(
        request, AcademicSchemeForm, None, "Add academic scheme", "academics:scheme_list", "Academic scheme created."
    )


@admin_required
def scheme_edit(request, pk):
    obj = get_object_or_404(AcademicScheme, pk=pk)
    return _handle_form(
        request, AcademicSchemeForm, obj, f"Edit {obj.name}", "academics:scheme_list", "Academic scheme updated."
    )


@admin_required
def scheme_delete(request, pk):
    obj = get_object_or_404(AcademicScheme, pk=pk)
    return _delete(request, obj, "academic scheme", "academics:scheme_list")


# ---------------------------------------------------------------------------
# Admission batches
# ---------------------------------------------------------------------------

@admin_required
def batch_list(request):
    return _render_list(
        request,
        "academics/batch_list.html",
        AdmissionBatch.objects.all(),
        "Admission batches",
        select_related=["scheme"],
    )


@admin_required
def batch_create(request):
    return _handle_form(
        request, AdmissionBatchForm, None, "Add admission batch", "academics:batch_list", "Admission batch created."
    )


@admin_required
def batch_edit(request, pk):
    obj = get_object_or_404(AdmissionBatch, pk=pk)
    return _handle_form(
        request, AdmissionBatchForm, obj, f"Edit {obj.name}", "academics:batch_list", "Admission batch updated."
    )


@admin_required
def batch_delete(request, pk):
    obj = get_object_or_404(AdmissionBatch, pk=pk)
    return _delete(request, obj, "admission batch", "academics:batch_list")


# ---------------------------------------------------------------------------
# Semesters
# ---------------------------------------------------------------------------

@admin_required
def semester_list(request):
    return _render_list(
        request,
        "academics/semester_list.html",
        Semester.objects.all(),
        "Semesters",
        select_related=["programme"],
    )


@admin_required
def semester_create(request):
    return _handle_form(
        request, SemesterForm, None, "Add semester", "academics:semester_list", "Semester created."
    )


@admin_required
def semester_edit(request, pk):
    obj = get_object_or_404(Semester, pk=pk)
    return _handle_form(
        request, SemesterForm, obj, f"Edit semester {obj.number}", "academics:semester_list", "Semester updated."
    )


@admin_required
def semester_delete(request, pk):
    obj = get_object_or_404(Semester, pk=pk)
    return _delete(request, obj, "semester", "academics:semester_list")


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------

@admin_required
def section_list(request):
    return _render_list(
        request,
        "academics/section_list.html",
        Section.objects.all(),
        "Sections",
        select_related=["programme", "semester"],
    )


@admin_required
def section_create(request):
    return _handle_form(
        request, SectionForm, None, "Add section", "academics:section_list", "Section created."
    )


@admin_required
def section_edit(request, pk):
    obj = get_object_or_404(Section, pk=pk)
    return _handle_form(
        request, SectionForm, obj, f"Edit section {obj.name}", "academics:section_list", "Section updated."
    )


@admin_required
def section_delete(request, pk):
    obj = get_object_or_404(Section, pk=pk)
    return _delete(request, obj, "section", "academics:section_list")


# ---------------------------------------------------------------------------
# Subjects
# ---------------------------------------------------------------------------

@admin_required
def subject_list(request):
    return _render_list(
        request,
        "academics/subject_list.html",
        Subject.objects.all(),
        "Subjects",
        select_related=["programme", "department", "semester", "scheme", "batch", "assigned_teacher"],
    )


@admin_required
def subject_create(request):
    return _handle_form(
        request, SubjectForm, None, "Add subject", "academics:subject_list", "Subject created."
    )


@admin_required
def subject_edit(request, pk):
    obj = get_object_or_404(Subject, pk=pk)
    return _handle_form(
        request, SubjectForm, obj, f"Edit {obj.code}", "academics:subject_list", "Subject updated."
    )


@admin_required
def subject_delete(request, pk):
    obj = get_object_or_404(Subject, pk=pk)
    return _delete(request, obj, "subject", "academics:subject_list")


# ---------------------------------------------------------------------------
# Teaching assignments
# ---------------------------------------------------------------------------

@admin_required
def assignment_list(request):
    return _render_list(
        request,
        "academics/assignment_list.html",
        TeachingAssignment.objects.all(),
        "Teaching assignments",
        select_related=["teacher", "subject", "section"],
    )


@admin_required
def assignment_create(request):
    return _handle_form(
        request,
        TeachingAssignmentForm,
        None,
        "Add teaching assignment",
        "academics:assignment_list",
        "Teaching assignment created.",
    )


@admin_required
def assignment_delete(request, pk):
    obj = get_object_or_404(TeachingAssignment, pk=pk)
    return _delete(request, obj, "teaching assignment", "academics:assignment_list")


# ---------------------------------------------------------------------------
# Curriculum CSV import
# ---------------------------------------------------------------------------

CURRICULUM_COLUMNS = [
    "code",
    "name",
    "programme_code",
    "department_code",
    "scheme_name",
    "semester_number",
    "credits",
    "subject_type",
    "batch_name",
]

VALID_SUBJECT_TYPES = {value for value, _ in SubjectType.choices}


def _parse_csv(file_obj):
    """Read an uploaded CSV into ``(headers, rows)``; rows are lists of strings."""
    raw = file_obj.read()
    if isinstance(raw, bytes):
        text = raw.decode("utf-8-sig", errors="replace")
    else:
        text = raw
    reader = csv.reader(io.StringIO(text))
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        return [], []
    headers = [h.strip() for h in rows[0]]
    return headers, rows[1:]


def _validate_curriculum_row(row, headers, index, seen_codes):
    """Validate one curriculum row, resolving related catalogue objects."""
    data = {headers[i]: (row[i].strip() if i < len(row) else "") for i in range(len(headers))}
    errors = []

    code = data.get("code", "")
    name = data.get("name", "")
    if not code:
        errors.append("code is required.")
    if not name:
        errors.append("name is required.")

    # Programme ----------------------------------------------------------
    programme = None
    programme_code = data.get("programme_code", "")
    if programme_code:
        programme = Programme.objects.filter(code__iexact=programme_code).first()
        if programme is None:
            errors.append(f"Programme '{programme_code}' not found.")
    else:
        errors.append("programme_code is required.")

    # Department ---------------------------------------------------------
    department = None
    department_code = data.get("department_code", "")
    if department_code:
        department = Department.objects.filter(code__iexact=department_code).first()
        if department is None:
            errors.append(f"Department '{department_code}' not found.")
    else:
        errors.append("department_code is required.")

    # Scheme -------------------------------------------------------------
    scheme = None
    scheme_name = data.get("scheme_name", "")
    if scheme_name:
        scheme = AcademicScheme.objects.filter(name__iexact=scheme_name).first()
        if scheme is None:
            errors.append(f"Academic scheme '{scheme_name}' not found.")
    else:
        errors.append("scheme_name is required.")

    # Semester (must belong to the programme) ----------------------------
    semester = None
    semester_value = data.get("semester_number", "")
    if not semester_value:
        errors.append("semester_number is required.")
    else:
        try:
            semester_number = int(float(semester_value))
        except ValueError:
            semester_number = None
            errors.append(f"semester_number '{semester_value}' is not a valid number.")
        if semester_number is not None:
            if programme is None:
                errors.append("Cannot resolve the semester without a valid programme.")
            else:
                semester = Semester.objects.filter(programme=programme, number=semester_number).first()
                if semester is None:
                    errors.append(
                        f"Semester {semester_number} is not configured for programme {programme.code}."
                    )

    # Batch (optional) ---------------------------------------------------
    batch = None
    batch_name = data.get("batch_name", "")
    if batch_name:
        batch = AdmissionBatch.objects.filter(name__iexact=batch_name).first()
        if batch is None:
            errors.append(f"Admission batch '{batch_name}' not found.")
        elif scheme and batch.scheme_id != scheme.id:
            errors.append(f"Batch '{batch.name}' does not follow scheme '{scheme.name}'.")

    # Credits ------------------------------------------------------------
    credits = 3
    credits_value = data.get("credits", "")
    if credits_value:
        try:
            credits = int(credits_value)
        except ValueError:
            errors.append(f"credits '{credits_value}' is not a valid integer.")
            credits = 3
    if credits < 0:
        errors.append("credits cannot be negative.")

    # Subject type -------------------------------------------------------
    subject_type = data.get("subject_type", "")
    if not subject_type:
        errors.append("subject_type is required.")
    elif subject_type not in VALID_SUBJECT_TYPES:
        allowed = ", ".join(sorted(VALID_SUBJECT_TYPES))
        errors.append(f"subject_type '{subject_type}' is invalid. Allowed values: {allowed}.")

    # Duplicates within the uploaded file and against the catalogue ------
    if code and programme and scheme:
        scope = (code.upper(), programme.id, scheme.id, batch.id if batch else None)
        if scope in seen_codes:
            errors.append(f"Duplicate code '{code}' for the same programme/scheme/batch within the file.")
        else:
            seen_codes.add(scope)

    if code and programme and scheme and not errors:
        if Subject.objects.filter(code__iexact=code, programme=programme, scheme=scheme, batch=batch).exists():
            errors.append(f"Subject '{code}' already exists for this programme/scheme/batch.")

    return {
        "row_number": index,
        "code": code,
        "name": name,
        "errors": errors,
        "valid": not errors,
        "credits": credits,
        "subject_type": subject_type,
        "resolved": {
            "programme": programme,
            "department": department,
            "scheme": scheme,
            "batch": batch,
            "semester": semester,
        },
    }


def _import_curriculum_rows(results):
    """Create subjects for every valid row, recording per-row DB failures."""
    created = 0
    for result in results:
        if not result["valid"]:
            continue
        resolved = result["resolved"]
        try:
            Subject.objects.create(
                code=result["code"],
                name=result["name"],
                programme=resolved["programme"],
                department=resolved["department"],
                scheme=resolved["scheme"],
                batch=resolved["batch"],
                semester=resolved["semester"],
                credits=result["credits"],
                subject_type=result["subject_type"],
            )
            created += 1
        except IntegrityError as exc:
            result["valid"] = False
            result["errors"].append(f"Database rejected this row: {exc}")
    return created


@admin_required
def curriculum_import(request):
    """Upload, validate and import a curriculum CSV, reporting per-row errors."""
    context = {
        "expected_columns": CURRICULUM_COLUMNS,
        "form": CurriculumImportForm(),
        "show_results": False,
    }

    if request.method == "POST":
        form = CurriculumImportForm(request.POST, request.FILES)
        context["form"] = form
        if form.is_valid():
            file_obj = form.cleaned_data["csv_file"]
            if not file_obj.name.lower().endswith(".csv"):
                messages.error(request, "Please upload a .csv file.")
                return render(request, "academics/curriculum_import.html", context)

            headers, rows = _parse_csv(file_obj)
            missing = [c for c in CURRICULUM_COLUMNS if c not in headers]
            if missing:
                context["missing_columns"] = missing
                context["found_headers"] = headers
                messages.error(request, "The uploaded CSV is missing required columns.")
                return render(request, "academics/curriculum_import.html", context)

            seen_codes = set()
            results = [
                _validate_curriculum_row(row, headers, i + 2, seen_codes)
                for i, row in enumerate(rows)
            ]
            created = _import_curriculum_rows(results)

            context.update(
                {
                    "results": results,
                    "show_results": True,
                    "total": len(results),
                    "created": created,
                    "valid_count": sum(1 for r in results if r["valid"]),
                    "invalid_count": sum(1 for r in results if not r["valid"]),
                }
            )
            if created:
                messages.success(request, f"Curriculum import finished. {created} subject(s) created.")
            else:
                messages.warning(request, "No subjects were imported. Please review the reported errors.")

    return render(request, "academics/curriculum_import.html", context)


@admin_required
def curriculum_template(request):
    """Download a blank curriculum import CSV template (header row only)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CURRICULUM_COLUMNS)
    response = HttpResponse(buffer.getvalue(), content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="xyzce_curriculum_import_template.csv"'
    return response
