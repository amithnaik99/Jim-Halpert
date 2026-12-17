"""Campus location views: public detail pages, QR images and admin management."""

from django.conf import settings
from django.contrib import messages
from django.core.files.base import ContentFile
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from accounts.decorators import admin_required

from .forms import CampusLocationForm
from .models import CampusLocation
from .qr import qr_png_bytes


def _absolute_qr_url(request, location):
    path = reverse("campus:location_by_token", args=[location.qr_token])
    return request.build_absolute_uri(path)


def location_by_token(request, token):
    """Public location page opened by scanning a QR code. No login required."""
    location = get_object_or_404(CampusLocation, qr_token=token, is_active=True)
    return render(
        request,
        "campus/location_public.html",
        {"location": location, "from_qr": True},
    )


def location_detail(request, pk):
    """Public location page reached from the explore-campus listing."""
    location = get_object_or_404(CampusLocation, pk=pk, is_active=True)
    return render(request, "campus/location_public.html", {"location": location, "from_qr": False})


def qr_image(request, token):
    """Stream a PNG QR code for a location. Encodes the full public URL."""
    location = get_object_or_404(CampusLocation, qr_token=token)
    url = _absolute_qr_url(request, location)
    png = qr_png_bytes(url)
    return HttpResponse(png, content_type="image/png")


# --------------------------- Administrator management -----------------------
@admin_required
def manage(request):
    locations = CampusLocation.objects.all()
    return render(request, "campus/manage.html", {"locations": locations})


@admin_required
def create(request):
    form = CampusLocationForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        location = form.save()
        messages.success(request, f"Campus location '{location.name}' added.")
        return redirect("campus:manage")
    return render(request, "campus/form.html", {"form": form, "title": "Add campus location"})


@admin_required
def edit(request, pk):
    location = get_object_or_404(CampusLocation, pk=pk)
    form = CampusLocationForm(request.POST or None, request.FILES or None, instance=location)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Campus location updated.")
        return redirect("campus:manage")
    return render(
        request,
        "campus/form.html",
        {"form": form, "title": f"Edit {location.name}", "location": location},
    )


@admin_required
def delete(request, pk):
    location = get_object_or_404(CampusLocation, pk=pk)
    if request.method == "POST":
        name = location.name
        location.delete()
        messages.success(request, f"Campus location '{name}' removed.")
    return redirect("campus:manage")


@admin_required
def qr_sheet(request):
    """Printable sheet of all campus QR codes for the administrator."""
    locations = CampusLocation.objects.filter(is_active=True)
    return render(request, "campus/qr_sheet.html", {"locations": locations})
