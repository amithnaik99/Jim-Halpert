"""Views for practice tests and student submissions.

Practice test marks are strictly separate from official university exam
results; the distinction is stated on every screen that shows marks.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from academics.models import Subject
from accounts.decorators import student_required, teacher_or_admin_required

from .forms import PracticeTestForm, SubmissionReviewForm
from .models import PracticeTest, SubmissionStatus, TestSubmission


@login_required
def subject(request, pk):
    """Published practice tests for a subject; students see their own status."""
    subject_obj = get_object_or_404(
        Subject.objects.select_related("department", "semester"), pk=pk
    )
    tests = list(subject_obj.practice_tests.filter(is_published=True).select_related("published_by"))

    submissions = {}
    student = getattr(request.user, "student_profile", None)
    if getattr(request.user, "is_student", False) and student is not None and tests:
        submissions = {
            sub.practice_test_id: sub
            for sub in TestSubmission.objects.filter(student=student, practice_test__in=tests)
        }

    test_rows = [{"test": test, "submission": submissions.get(test.id)} for test in tests]

    return render(
        request,
        "assessments/subject.html",
        {"subject": subject_obj, "test_rows": test_rows},
    )


@teacher_or_admin_required
def create(request, subject_pk):
    """Publish a practice test for the given subject."""
    subject_obj = get_object_or_404(Subject, pk=subject_pk)
    teacher = getattr(request.user, "teacher_profile", None)

    if request.method == "POST":
        form = PracticeTestForm(request.POST, request.FILES)
        if form.is_valid():
            test = form.save(commit=False)
            test.published_by = teacher
            test.save()
            messages.success(request, f"Practice test \u201c{test.title}\u201d published.")
            return redirect("assessments:subject", pk=test.subject_id)
    else:
        form = PracticeTestForm(initial={"subject": subject_obj.pk})

    return render(request, "assessments/create.html", {"form": form, "subject": subject_obj})


@student_required
def test_detail(request, pk):
    """A student views a practice test, downloads the paper and sees their submission."""
    test = get_object_or_404(
        PracticeTest.objects.select_related("subject", "published_by"), pk=pk
    )
    if not test.is_published:
        raise PermissionDenied("This practice test is not available.")

    student = request.user.student_profile
    submission = TestSubmission.objects.filter(practice_test=test, student=student).first()

    return render(
        request,
        "assessments/test_detail.html",
        {"test": test, "submission": submission},
    )


@student_required
def submit(request, pk):
    """Create or replace the student's own submission for a practice test (POST)."""
    test = get_object_or_404(PracticeTest, pk=pk)

    if request.method != "POST":
        return redirect("assessments:test_detail", pk=test.pk)

    if not test.is_published:
        raise PermissionDenied("This practice test is not available.")

    answer_file = request.FILES.get("answer_file")
    if not answer_file:
        messages.error(request, "Please attach your answer file (PDF).")
        return redirect("assessments:test_detail", pk=test.pk)
    if not answer_file.name.lower().endswith(".pdf"):
        messages.error(request, "Only PDF answer files are accepted.")
        return redirect("assessments:test_detail", pk=test.pk)

    student = request.user.student_profile
    submission, created = TestSubmission.objects.update_or_create(
        practice_test=test,
        student=student,
        defaults={
            "answer_file": answer_file,
            "submitted_at": timezone.now(),
            "status": SubmissionStatus.SUBMITTED,
            "marks_awarded": None,
            "feedback": "",
            "reviewed_at": None,
        },
    )
    if created:
        messages.success(request, "Your answer was submitted for review.")
    else:
        messages.success(request, "Your submission was updated and sent back for review.")

    return redirect("assessments:test_detail", pk=test.pk)


@teacher_or_admin_required
def review(request, pk):
    """Review a submission. Teachers may only review tests they published."""
    submission = get_object_or_404(
        TestSubmission.objects.select_related("practice_test", "student", "practice_test__published_by"),
        pk=pk,
    )
    test = submission.practice_test

    if not request.user.is_admin_staff:
        teacher = getattr(request.user, "teacher_profile", None)
        if teacher is None or test.published_by_id != teacher.id:
            raise PermissionDenied("You can only review submissions for tests you published.")

    if request.method == "POST":
        form = SubmissionReviewForm(request.POST, instance=submission)
        if form.is_valid():
            reviewed = form.save(commit=False)
            reviewed.reviewed_at = timezone.now()
            reviewed.save()
            messages.success(request, f"Review saved for {submission.student.full_name}.")
            return redirect("assessments:subject", pk=test.subject_id)
    else:
        form = SubmissionReviewForm(instance=submission)

    return render(
        request,
        "assessments/review.html",
        {"form": form, "submission": submission, "test": test},
    )
