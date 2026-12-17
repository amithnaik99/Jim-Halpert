"""Views for study materials, recorded classes and student bookmarks."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from academics.models import Subject
from accounts.decorators import student_required, teacher_or_admin_required

from .forms import RecordedClassForm, StudyMaterialForm
from .models import SavedMaterial, StudyMaterial


@login_required
def subject(request, pk):
    """Published materials + recorded classes for a subject.

    Any authenticated user may browse. Students additionally get a
    "Save for later" toggle per study material.
    """
    subject = get_object_or_404(
        Subject.objects.select_related("department", "semester", "assigned_teacher"),
        pk=pk,
    )
    materials = list(subject.materials.filter(is_published=True).select_related("uploaded_by"))
    recorded_classes = subject.recorded_classes.filter(is_published=True).select_related("uploaded_by")

    saved_ids = set()
    subject_attendance = None
    enrolled_course_ids = set()
    student = getattr(request.user, "student_profile", None)
    if getattr(request.user, "is_student", False) and student is not None:
        if materials:
            saved_ids = set(
                SavedMaterial.objects.filter(student=student, material__in=materials).values_list(
                    "material_id", flat=True
                )
            )
        from attendance.services import calculate_attendance_metrics
        from attendance.models import AttendanceRecord, AttendanceStatus
        from courses.models import CourseEnrolment

        recs = AttendanceRecord.objects.filter(student=student, session__subject=subject)
        p = recs.filter(status=AttendanceStatus.PRESENT).count()
        od = recs.filter(status=AttendanceStatus.ON_DUTY).count()
        ab = recs.filter(status=AttendanceStatus.ABSENT).count()
        subject_attendance = calculate_attendance_metrics(p, od, ab, planned_classes=getattr(subject, "planned_classes", 45))
        enrolled_course_ids = set(
            CourseEnrolment.objects.filter(student=student).values_list("course_id", flat=True)
        )

    from courses.models import Course

    linked_courses = list(
        Course.objects.filter(subject=subject, is_published=True).select_related("instructor")
    )

    return render(
        request,
        "materials/subject.html",
        {
            "subject": subject,
            "materials": materials,
            "recorded_classes": recorded_classes,
            "saved_ids": saved_ids,
            "subject_attendance": subject_attendance,
            "linked_courses": linked_courses,
            "enrolled_course_ids": enrolled_course_ids,
        },
    )


@teacher_or_admin_required
def upload(request):
    """Publish a study material. Optional ``?subject=<id>`` preselects the subject."""
    teacher = getattr(request.user, "teacher_profile", None)

    initial = {}
    subject_id = request.GET.get("subject")
    if subject_id and str(subject_id).isdigit():
        initial["subject"] = int(subject_id)

    if request.method == "POST":
        form = StudyMaterialForm(request.POST, request.FILES)
        if form.is_valid():
            material = form.save(commit=False)
            # Admins may not have a TeacherProfile; uploaded_by is nullable.
            material.uploaded_by = teacher
            material.save()
            messages.success(request, f"Study material \u201c{material.title}\u201d published.")
            return redirect("materials:subject", pk=material.subject_id)
    else:
        form = StudyMaterialForm(initial=initial)

    return render(request, "materials/upload.html", {"form": form})


@teacher_or_admin_required
def upload_recorded(request):
    """Publish a recorded class. Optional ``?subject=<id>`` preselects the subject."""
    teacher = getattr(request.user, "teacher_profile", None)

    initial = {}
    subject_id = request.GET.get("subject")
    if subject_id and str(subject_id).isdigit():
        initial["subject"] = int(subject_id)

    if request.method == "POST":
        form = RecordedClassForm(request.POST, request.FILES)
        if form.is_valid():
            recorded = form.save(commit=False)
            recorded.uploaded_by = teacher
            recorded.save()
            messages.success(request, f"Recorded class \u201c{recorded.title}\u201d published.")
            return redirect("materials:subject", pk=recorded.subject_id)
    else:
        form = RecordedClassForm(initial=initial)

    return render(request, "materials/upload_recorded.html", {"form": form})


@student_required
def save_material(request, pk):
    """Toggle a SavedMaterial bookmark for the logged-in student (POST only)."""
    material = get_object_or_404(StudyMaterial, pk=pk)

    if request.method != "POST":
        return redirect("materials:subject", pk=material.subject_id)

    student = request.user.student_profile
    bookmark = SavedMaterial.objects.filter(student=student, material=material).first()
    if bookmark:
        bookmark.delete()
        messages.info(request, f"Removed \u201c{material.title}\u201d from your saved materials.")
    else:
        SavedMaterial.objects.create(student=student, material=material)
        messages.success(request, f"Saved \u201c{material.title}\u201d for later.")

    return redirect("materials:subject", pk=material.subject_id)


@student_required
def my_saved(request):
    """The student's bookmarked study materials."""
    student = request.user.student_profile
    saved = SavedMaterial.objects.filter(student=student).select_related(
        "material", "material__subject", "material__uploaded_by"
    )
    return render(request, "materials/my_saved.html", {"saved": saved, "student": student})
