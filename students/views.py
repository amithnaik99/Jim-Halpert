"""Student management views: NHCE-format CSV import, listing and student pages."""

import io

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from academics.models import Programme, Section, Semester
from accounts.decorators import admin_required, student_required
from accounts.models import StudentProfile

from . import services
from .forms import StudentCreateForm


@admin_required
def import_students(request):
    """Three-step CSV import: upload -> preview/validate -> confirm import."""
    context = {"expected_columns": services.EXPECTED_COLUMNS, "step": "upload"}

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "preview" and request.FILES.get("csv_file"):
            file_obj = request.FILES["csv_file"]
            if not file_obj.name.lower().endswith(".csv"):
                messages.error(request, "Please upload a .csv file.")
                return render(request, "students/import.html", context)

            headers, rows = services.parse_csv(file_obj)
            missing = services.validate_headers(headers)

            if missing:
                context.update({
                    "step": "upload",
                    "missing_columns": missing,
                    "found_headers": headers,
                })
                messages.error(request, "The uploaded CSV is missing required columns.")
                return render(request, "students/import.html", context)

            seen = set()
            results = [services.validate_row(row, headers, i + 2, seen) for i, row in enumerate(rows)]

            # Keep the raw text so the confirm step can re-process it.
            file_obj.seek(0)
            request.session["import_csv_text"] = file_obj.read().decode("utf-8-sig", errors="replace")

            context.update({
                "step": "preview",
                "results": results,
                "total": len(results),
                "valid_count": sum(1 for r in results if r["valid"]),
                "invalid_count": sum(1 for r in results if not r["valid"]),
            })
            return render(request, "students/import.html", context)

        if action == "confirm":
            text = request.session.get("import_csv_text")
            if not text:
                messages.error(request, "Your upload session expired. Please upload the CSV again.")
                return redirect("students:import")

            headers, rows = services.parse_csv(io.BytesIO(text.encode("utf-8")))
            seen = set()
            results = [services.validate_row(row, headers, i + 2, seen) for i, row in enumerate(rows)]
            created, failed = services.import_valid_rows(results)
            request.session.pop("import_csv_text", None)

            context.update({
                "step": "done",
                "created": created,
                "failed": failed,
                "skipped": sum(1 for r in results if not r["valid"]),
                "results": [r for r in results if not r["valid"]],
            })
            messages.success(request, f"Import complete. {created} student account(s) created.")
            return render(request, "students/import.html", context)

    return render(request, "students/import.html", context)


def sample_template(request):
    """Download the student import template."""
    response = HttpResponse(services.sample_csv_text(), content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="xyzce_student_import_template.csv"'
    return response


@admin_required
def add_student(request):
    """Manually add a single student without a CSV upload."""
    if request.method == "POST":
        form = StudentCreateForm(request.POST, request.FILES)
        if form.is_valid():
            cd = form.cleaned_data
            _user, profile = services.create_student_account(
                usn=cd["usn"],
                full_name=cd["full_name"],
                email=cd.get("email", ""),
                phone=cd.get("phone", ""),
                admission_number=cd.get("admission_number", ""),
                date_of_birth=cd.get("date_of_birth"),
                programme=cd["programme"],
                department=cd.get("department"),
                branch=cd.get("branch", ""),
                scheme=cd.get("scheme"),
                batch=cd.get("batch"),
                academic_year=cd.get("academic_year", ""),
                semester=cd.get("semester"),
                section=cd.get("section"),
                subjects=list(cd.get("subjects") or []),
                guardian_name=cd.get("guardian_name", ""),
                guardian_contact=cd.get("guardian_contact", ""),
                total_fees=cd.get("total_fees"),
                paid_fees=cd.get("paid_fees"),
                profile_photo=cd.get("profile_photo"),
            )
            messages.success(
                request,
                f"Student {profile.usn} created. Default password is "
                f"{settings.DEFAULT_STUDENT_PASSWORD} (change on first login).",
            )
            return redirect("students:detail", pk=profile.pk)
    else:
        form = StudentCreateForm()
    return render(request, "students/add.html", {"form": form})


@admin_required
def manage(request):
    students = StudentProfile.objects.select_related(
        "programme", "department", "semester", "section", "admission_batch"
    )
    query = request.GET.get("q", "").strip()
    programme_id = request.GET.get("programme", "")
    semester_id = request.GET.get("semester", "")
    if query:
        students = students.filter(usn__icontains=query) | students.filter(full_name__icontains=query)
    if programme_id:
        students = students.filter(programme_id=programme_id)
    if semester_id:
        students = students.filter(semester_id=semester_id)

    paginator = Paginator(students.distinct(), 25)
    page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "students/manage.html",
        {
            "page": page,
            "query": query,
            "programmes": Programme.objects.filter(is_active=True),
            "semesters": Semester.objects.select_related("programme"),
            "selected_programme": programme_id,
            "selected_semester": semester_id,
        },
    )


@admin_required
def detail(request, pk):
    student = get_object_or_404(
        StudentProfile.objects.select_related("programme", "department", "semester", "section", "admission_batch"),
        pk=pk,
    )
    return render(
        request,
        "students/detail.html",
        {
            "student": student,
            "subjects": student.subjects.select_related("assigned_teacher"),
            "fee_record": getattr(student, "fee_record", None),
            "documents": student.documents.all(),
            "transactions": student.transactions.all(),
        },
    )


@student_required
def my_subjects(request):
    student = request.user.student_profile
    from attendance.services import get_student_attendance_summary
    from courses.models import Course, CourseEnrolment

    summary = get_student_attendance_summary(student)
    enrolled_map = {
        e.course_id: e
        for e in CourseEnrolment.objects.filter(student=student).select_related("course")
    }
    subject_ids = [row["subject"].id for row in summary["subjects"]]
    courses_by_subj = {}
    for c in Course.objects.filter(is_published=True, subject_id__in=subject_ids).select_related("instructor"):
        courses_by_subj.setdefault(c.subject_id, []).append(
            {
                "course": c,
                "enrolment": enrolled_map.get(c.id),
            }
        )

    subject_cards = []
    for row in summary["subjects"]:
        subj = row["subject"]
        subject_cards.append(
            {
                **row,
                "linked_courses": courses_by_subj.get(subj.id, []),
            }
        )

    return render(
        request,
        "students/my_subjects.html",
        {
            "student": student,
            "subjects": [row["subject"] for row in summary["subjects"]],
            "subject_cards": subject_cards,
            "overall": summary["overall"],
        },
    )


@student_required
def digital_id(request):
    student = request.user.student_profile
    return render(request, "students/digital_id.html", {"student": student})


@student_required
def digital_id_qr(request):
    """Stream the QR code embedded in the digital student ID."""
    from campus.qr import qr_png_bytes

    student = request.user.student_profile
    payload = request.build_absolute_uri(f"/students/manage/{student.pk}/")
    return HttpResponse(qr_png_bytes(payload, box_size=6), content_type="image/png")
