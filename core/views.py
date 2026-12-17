"""Landing page, public campus exploration and get-help views."""

from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render

from academics.models import Department, Programme
from accounts.decorators import admin_required
from campus.models import CampusLocation

from .forms import GeneralInquiryForm, InstitutionConfigForm
from .models import GeneralInquiry, InstitutionConfig


def landing(request):
    """Modern public landing / login entry page with role selection."""
    stats = {
        "programmes": Programme.objects.filter(is_active=True).count(),
        "departments": Department.objects.filter(is_active=True).count(),
        "locations": CampusLocation.objects.filter(is_active=True).count(),
    }
    return render(request, "core/landing.html", {"stats": stats})


def explore_campus(request):
    """Public campus navigation. Does not require login."""
    query = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    locations = CampusLocation.objects.filter(is_active=True)
    if query:
        locations = locations.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(building__icontains=query)
            | Q(room_number__icontains=query)
        )
    if category:
        locations = locations.filter(category=category)
    categories = (
        CampusLocation.objects.filter(is_active=True)
        .values("category")
        .annotate(total=Count("id"))
        .order_by("category")
    )
    from campus.models import LocationCategory

    return render(
        request,
        "core/explore_campus.html",
        {
            "locations": locations,
            "query": query,
            "categories": categories,
            "selected_category": category,
            "category_choices": LocationCategory.choices,
        },
    )


def get_help(request):
    """Public general inquiry / student support information."""
    return render(
        request,
        "core/get_help.html",
        {"inquiry": GeneralInquiry.get_solo(), "config": InstitutionConfig.get_solo()},
    )


def scan_qr(request):
    """Entry page for scanning a campus QR code.

    Accepts a pasted token or full QR URL and redirects to the matching
    public location page. No login required.
    """
    error = None
    code = ""
    if request.method == "POST":
        code = (request.POST.get("code") or "").strip()
        token = code
        if ":" in token:
            token = token.rsplit(":", 1)[-1]
        if "/qr/" in token:
            token = token.rstrip("/").rsplit("/", 1)[-1]
        location = CampusLocation.objects.filter(qr_token=token, is_active=True).first() if token else None
        if location:
            return redirect("campus:location_by_token", token=location.qr_token)
        error = "No campus location matches that code. Please check and try again."
    return render(request, "core/scan_qr.html", {"error": error, "code": code})


# --------------------------- Administrator settings -------------------------
@admin_required
def get_help_manage(request):
    inquiry = GeneralInquiry.get_solo()
    form = GeneralInquiryForm(request.POST or None, instance=inquiry)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "General inquiry information updated.")
        return redirect("core:get_help_manage")
    return render(request, "core/get_help_manage.html", {"form": form, "inquiry": inquiry})


@admin_required
def institution_settings(request):
    config = InstitutionConfig.get_solo()
    form = InstitutionConfigForm(request.POST or None, request.FILES or None, instance=config)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Institution branding updated.")
        return redirect("core:institution_settings")
    return render(request, "core/institution_settings.html", {"form": form, "config": config})
