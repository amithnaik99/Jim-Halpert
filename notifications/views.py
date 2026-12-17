"""Notification views: audience-aware listing plus teacher/admin publishing."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import admin_required, teacher_or_admin_required

from .forms import NotificationForm
from .models import Notification, NotificationAudience, NotificationRead


@login_required
def notification_list(request):
    """List notifications relevant to the current user, newest first."""
    user = request.user
    read_ids = set(user.notification_reads.values_list("notification_id", flat=True))

    student = getattr(user, "student_profile", None) if user.is_student else None
    if student is not None:
        candidates = (
            Notification.objects.filter(is_published=True)
            .exclude(audience=NotificationAudience.TEACHERS)
            .select_related("programme", "department", "semester", "section")
        )
        notifications = [n for n in candidates if n.matches_student(student)]
    elif user.is_teacher:
        notifications = list(
            Notification.objects.filter(
                is_published=True,
                audience__in=[NotificationAudience.ALL, NotificationAudience.TEACHERS],
            ).filter(target_user__isnull=True)
        )
    else:
        notifications = list(Notification.objects.filter(is_published=True))

    return render(
        request,
        "notifications/list.html",
        {"notifications": notifications, "read_ids": read_ids},
    )


@login_required
def mark_read(request, pk):
    """Record that the current user has read a notification."""
    notification = get_object_or_404(Notification, pk=pk)
    if request.method == "POST":
        NotificationRead.objects.get_or_create(notification=notification, user=request.user)
    return redirect("notifications:list")


@teacher_or_admin_required
def create(request):
    """Publish a notification. Teachers need the can_publish_notifications flag."""
    user = request.user
    if user.is_teacher and not user.is_superuser:
        teacher = getattr(user, "teacher_profile", None)
        if teacher is None or not teacher.can_publish_notifications:
            raise PermissionDenied("You are not allowed to publish notifications.")

    form = NotificationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        notification = form.save(commit=False)
        notification.created_by = user
        notification.save()
        messages.success(request, "Notification published.")
        if user.is_admin_staff:
            return redirect("notifications:manage")
        return redirect("notifications:list")
    return render(request, "notifications/create.html", {"form": form})


@admin_required
def manage(request):
    """Administrator list of every notification with delete actions."""
    notifications = Notification.objects.select_related(
        "created_by", "programme", "department", "semester", "section"
    )
    return render(request, "notifications/manage.html", {"notifications": notifications})


@admin_required
def delete(request, pk):
    """Administrator deletes a notification."""
    notification = get_object_or_404(Notification, pk=pk)
    if request.method == "POST":
        notification.delete()
        messages.success(request, "Notification deleted.")
    return redirect("notifications:manage")
