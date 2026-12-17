"""Hostel views: student browsing/applications/complaints and admin management."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import admin_required, student_required

from .forms import (
    HostelApplicationForm,
    HostelBuildingForm,
    HostelComplaintForm,
    HostelRoomForm,
)
from .models import (
    ApplicationStatus,
    ComplaintStatus,
    HostelApplication,
    HostelBuilding,
    HostelComplaint,
    HostelRoom,
)


# ------------------------------- Student side -------------------------------
@login_required
def browse(request):
    """Browse active hostel buildings, their rooms and hostel details."""
    buildings = HostelBuilding.objects.filter(is_active=True).prefetch_related("rooms")

    pending_ids, approved_ids, rejected_ids = set(), set(), set()
    student = getattr(request.user, "student_profile", None)
    if student is not None:
        for app in HostelApplication.objects.filter(student=student):
            if app.status == ApplicationStatus.PENDING:
                pending_ids.add(app.room_id)
            elif app.status == ApplicationStatus.APPROVED:
                approved_ids.add(app.room_id)
            elif app.status == ApplicationStatus.REJECTED:
                rejected_ids.add(app.room_id)

    return render(
        request,
        "hostel/browse.html",
        {
            "buildings": buildings,
            "pending_ids": pending_ids,
            "approved_ids": approved_ids,
            "rejected_ids": rejected_ids,
            "can_apply": student is not None,
        },
    )


@student_required
def apply(request, room_pk):
    """Submit a pending hostel application for a specific room."""
    student = request.user.student_profile
    room = get_object_or_404(
        HostelRoom.objects.select_related("building"),
        pk=room_pk,
        building__is_active=True,
    )

    existing = HostelApplication.objects.filter(
        student=student,
        status__in=[ApplicationStatus.PENDING, ApplicationStatus.APPROVED],
    )
    if existing.exists():
        messages.info(request, "You already have a pending or approved hostel application.")
        return redirect("hostel:my_applications")

    if request.method != "POST":
        return redirect("hostel:browse")

    if not room.is_available or room.beds_available <= 0:
        messages.error(request, "That room is no longer available.")
        return redirect("hostel:browse")

    form = HostelApplicationForm(request.POST)
    form.fields["room"].queryset = HostelRoom.objects.filter(pk=room.pk)
    if form.is_valid():
        application = form.save(commit=False)
        application.student = student
        application.status = ApplicationStatus.PENDING
        application.save()
        messages.success(request, f"Application submitted for {room}.")
    else:
        messages.error(request, "Could not submit your application. Please try again.")
    return redirect("hostel:my_applications")


@student_required
def my_applications(request):
    """A student tracks their own applications and complaints."""
    student = request.user.student_profile
    applications = student.hostel_applications.select_related("room__building", "decided_by")
    complaints = student.hostel_complaints.select_related("building")
    return render(
        request,
        "hostel/my_applications.html",
        {
            "applications": applications,
            "complaints": complaints,
            "complaint_form": HostelComplaintForm(),
        },
    )


@student_required
def complain(request):
    """A student raises a hostel complaint."""
    student = request.user.student_profile
    if request.method == "POST":
        form = HostelComplaintForm(request.POST)
        if form.is_valid():
            complaint = form.save(commit=False)
            complaint.student = student
            complaint.save()
            messages.success(request, "Your complaint has been submitted.")
        else:
            messages.error(request, "Please correct the errors in your complaint.")
    return redirect("hostel:my_applications")


# ----------------------------- Administrator side ---------------------------
@admin_required
def manage(request):
    """Administrator dashboard for applications, complaints and rooms."""
    applications = HostelApplication.objects.select_related(
        "student", "room__building", "decided_by"
    )
    complaints = HostelComplaint.objects.select_related("student", "building")
    rooms = HostelRoom.objects.select_related("building")
    return render(
        request,
        "hostel/manage.html",
        {
            "applications": applications,
            "complaints": complaints,
            "rooms": rooms,
            "pending_count": applications.filter(status=ApplicationStatus.PENDING).count(),
            "open_complaints": complaints.exclude(status=ComplaintStatus.RESOLVED).count(),
        },
    )


@admin_required
def decide(request, pk):
    """Approve or reject a hostel application."""
    application = get_object_or_404(
        HostelApplication.objects.select_related("room"), pk=pk
    )
    if request.method != "POST":
        return redirect("hostel:manage")

    decision = request.POST.get("decision")
    if decision not in {ApplicationStatus.APPROVED, ApplicationStatus.REJECTED}:
        messages.error(request, "Invalid decision.")
        return redirect("hostel:manage")

    if application.status == ApplicationStatus.APPROVED:
        messages.info(request, "This application has already been approved.")
        return redirect("hostel:manage")

    teacher = getattr(request.user, "teacher_profile", None)

    if decision == ApplicationStatus.APPROVED:
        room = application.room
        if room.beds_available <= 0:
            messages.error(request, "No beds are available in this room to approve the application.")
            return redirect("hostel:manage")
        room.occupied_beds += 1
        room.save(update_fields=["occupied_beds"])
        application.status = ApplicationStatus.APPROVED
        messages.success(request, f"Application for {application.student.usn} approved.")
    else:
        application.status = ApplicationStatus.REJECTED
        messages.success(request, f"Application for {application.student.usn} rejected.")

    remarks = request.POST.get("remarks", "").strip()
    if remarks:
        application.remarks = remarks
    application.decided_by = teacher
    application.decided_at = timezone.now()
    application.save(update_fields=["status", "remarks", "decided_by", "decided_at"])
    return redirect("hostel:manage")


@admin_required
def building_create(request):
    """Add a hostel building."""
    form = HostelBuildingForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        building = form.save()
        messages.success(request, f"Hostel building '{building.name}' added.")
        return redirect("hostel:manage")
    return render(request, "hostel/building_form.html", {"form": form})


@admin_required
def room_create(request):
    """Add a hostel room."""
    form = HostelRoomForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        room = form.save()
        messages.success(request, f"Hostel room '{room}' added.")
        return redirect("hostel:manage")
    return render(request, "hostel/room_form.html", {"form": form})


@admin_required
def room_toggle(request, pk):
    """Flip a room's availability flag."""
    room = get_object_or_404(HostelRoom, pk=pk)
    if request.method == "POST":
        room.is_available = not room.is_available
        room.save(update_fields=["is_available"])
        state = "available" if room.is_available else "unavailable"
        messages.success(request, f"Room {room.room_number} is now {state}.")
    return redirect("hostel:manage")


@admin_required
def resolve_complaint(request, pk):
    """Update a complaint's status and resolution time."""
    complaint = get_object_or_404(HostelComplaint, pk=pk)
    if request.method == "POST":
        status = request.POST.get("status")
        valid_statuses = {choice.value for choice in ComplaintStatus}
        if status not in valid_statuses:
            messages.error(request, "Invalid complaint status.")
        else:
            complaint.status = status
            complaint.resolved_at = (
                timezone.now() if status == ComplaintStatus.RESOLVED else None
            )
            complaint.save(update_fields=["status", "resolved_at"])
            messages.success(request, "Complaint status updated.")
    return redirect("hostel:manage")
