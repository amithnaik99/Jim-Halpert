"""Document submission and review workflows.

Students upload supporting documents (admission, scholarship, exam, etc.) and
reviewers move each submission through the ``DocumentStatus`` lifecycle. A
status change notifies the student through the shared notifications app.
"""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import student_required, teacher_or_admin_required
from notifications.models import Notification, NotificationAudience, NotificationCategory

from .forms import DocumentReviewForm, DocumentUploadForm
from .models import DocumentStatus, DocumentSubmission, DocumentType


def _student_upload_context(request, form):
    """Reusable context for the student's document page."""
    student = request.user.student_profile
    return {
        "student": student,
        "submissions": student.documents.select_related("document_type", "reviewed_by"),
        "form": form,
        "required_types": DocumentType.objects.filter(is_active=True, is_required=True),
    }


def _notify_student(request, submission, previous_status):
    """Create a targeted notification so the student learns of the change."""
    student = submission.student
    previous_label = dict(DocumentStatus.choices).get(previous_status, previous_status)
    message = (
        f"Your document '{submission.document_type.name}' is now "
        f"'{submission.get_status_display()}' (previously '{previous_label}')."
    )
    if submission.remarks:
        message = f"{message}\n\nReviewer remarks: {submission.remarks}"
    Notification.objects.create(
        title=f"Document status updated: {submission.document_type.name}",
        message=message,
        category=NotificationCategory.COLLEGE,
        audience=NotificationAudience.STUDENTS,
        programme=student.programme,
        department=student.department,
        semester=student.semester,
        section=student.section,
        created_by=request.user if request.user.is_authenticated else None,
        is_published=True,
    )


@student_required
def my_documents(request):
    """Student's document list plus the upload form."""
    return render(request, "documents/my_documents.html", _student_upload_context(request, DocumentUploadForm()))


@student_required
def upload(request):
    """Create a DocumentSubmission for the logged-in student (status RECEIVED)."""
    if request.method != "POST":
        return redirect("documents:my_documents")

    student = request.user.student_profile
    form = DocumentUploadForm(request.POST, request.FILES)
    if form.is_valid():
        submission = form.save(commit=False)
        submission.student = student
        submission.status = DocumentStatus.RECEIVED
        submission.save()
        messages.success(
            request, f"'{submission.document_type.name}' uploaded and is now pending review."
        )
        return redirect("documents:my_documents")

    messages.error(request, "Could not upload the document. Please review the form and try again.")
    return render(request, "documents/my_documents.html", _student_upload_context(request, form))


@teacher_or_admin_required
def review_queue(request):
    """Submissions awaiting a decision (anything not yet APPROVED)."""
    status_filter = request.GET.get("status", "").strip()
    submissions = DocumentSubmission.objects.exclude(
        status=DocumentStatus.APPROVED
    ).select_related("student", "document_type", "reviewed_by")

    if status_filter in dict(DocumentStatus.choices):
        submissions = submissions.filter(status=status_filter)

    return render(
        request,
        "documents/review_queue.html",
        {
            "submissions": submissions,
            "status_filter": status_filter,
            "statuses": DocumentStatus.choices,
        },
    )


@teacher_or_admin_required
def review(request, pk):
    """Record a reviewer decision and inform the student when the status changes."""
    submission = get_object_or_404(
        DocumentSubmission.objects.select_related("student", "document_type"), pk=pk
    )
    form = DocumentReviewForm(request.POST or None, instance=submission)

    if request.method == "POST" and form.is_valid():
        previous_status = submission.status
        reviewed = form.save(commit=False)
        reviewed.reviewed_by = getattr(request.user, "teacher_profile", None)
        reviewed.reviewed_at = timezone.now()
        reviewed.save()

        if reviewed.status != previous_status:
            _notify_student(request, reviewed, previous_status)

        messages.success(request, f"Review saved for {reviewed.student.usn}.")
        return redirect("documents:review_queue")

    return render(request, "documents/review.html", {"submission": submission, "form": form})
