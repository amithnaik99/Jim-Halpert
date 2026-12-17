"""Authentication, first-login password change and profile views."""

from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from .constants import Role
from .decorators import admin_required
from .forms import (
    FacultyCreateForm,
    FacultyEditForm,
    ForcePasswordChangeForm,
    LoginForm,
    ProfilePasswordChangeForm,
    StudentContactForm,
    TeacherContactForm,
)
from .models import TeacherProfile


def _post_login_redirect(user):
    if getattr(user, "must_change_password", False):
        return redirect("accounts:force_password_change")
    return redirect("dashboard:home")


@never_cache
def login_view(request):
    if request.user.is_authenticated:
        return _post_login_redirect(request.user)

    role_hint = request.GET.get("role", "student")
    form = LoginForm(request.POST or None, initial={"role": role_hint})
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"].strip()
        password = form.cleaned_data["password"]
        user = authenticate(request, username=username, password=password)
        if user is None:
            # USNs are stored uppercase; allow case-insensitive login.
            from django.contrib.auth import get_user_model

            match = get_user_model().objects.filter(username__iexact=username).first()
            if match:
                user = authenticate(request, username=match.username, password=password)
        if user is None or not user.is_active:
            messages.error(request, "Invalid credentials. Please check your USN/username and password.")
        else:
            login(request, user)
            messages.success(request, f"Welcome, {user.display_name}.")
            return _post_login_redirect(user)
    return render(request, "accounts/login.html", {"form": form, "role_hint": role_hint})


def logout_view(request):
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("core:landing")


@login_required
@never_cache
def force_password_change(request):
    if not getattr(request.user, "must_change_password", False):
        return redirect("dashboard:home")
    form = ForcePasswordChangeForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your password has been updated. Please sign in again.")
        logout(request)
        return redirect(reverse("accounts:login"))
    return render(request, "accounts/force_password_change.html", {"form": form})


@login_required
def profile(request):
    user = request.user
    student_form = teacher_form = None
    if user.is_student and hasattr(user, "student_profile"):
        student_form = StudentContactForm(request.POST or None, request.FILES or None, instance=user.student_profile)
        if request.method == "POST" and "save_profile" in request.POST and student_form.is_valid():
            student_form.save()
            messages.success(request, "Profile updated.")
            return redirect("accounts:profile")
    elif user.is_teacher and hasattr(user, "teacher_profile"):
        teacher_form = TeacherContactForm(request.POST or None, request.FILES or None, instance=user.teacher_profile)
        if request.method == "POST" and "save_profile" in request.POST and teacher_form.is_valid():
            teacher_form.save()
            messages.success(request, "Profile updated.")
            return redirect("accounts:profile")
    return render(
        request,
        "accounts/profile.html",
        {"student_form": student_form, "teacher_form": teacher_form},
    )


@login_required
def change_password(request):
    form = ProfilePasswordChangeForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Password changed successfully.")
        return redirect("accounts:profile")
    return render(request, "accounts/change_password.html", {"form": form})


@admin_required
def faculty_list(request):
    """Administrator list & search of all faculty members."""
    query = request.GET.get("q", "").strip()
    dept_id = request.GET.get("department", "").strip()
    faculty = TeacherProfile.objects.select_related("department", "user").all()
    if query:
        faculty = faculty.filter(
            Q(full_name__icontains=query)
            | Q(employee_id__icontains=query)
            | Q(email__icontains=query)
        )
    if dept_id and dept_id.isdigit():
        faculty = faculty.filter(department_id=int(dept_id))

    from academics.models import Department

    return render(
        request,
        "accounts/faculty_list.html",
        {
            "faculty": faculty,
            "query": query,
            "selected_department": dept_id,
            "departments": Department.objects.filter(is_active=True),
        },
    )


@admin_required
@transaction.atomic
def faculty_create(request):
    """Administrator creates a new faculty account and TeacherProfile."""
    form = FacultyCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        User = get_user_model()
        parts = cd["full_name"].strip().split(None, 1)
        user = User.objects.create_user(
            username=cd["employee_id"],
            password=cd["password"],
            role=Role.TEACHER,
            first_name=parts[0] if parts else "",
            last_name=parts[1] if len(parts) > 1 else "",
            email=cd.get("email", ""),
            phone=cd.get("phone", ""),
        )
        TeacherProfile.objects.create(
            user=user,
            employee_id=cd["employee_id"],
            full_name=cd["full_name"].strip(),
            designation=cd.get("designation", "").strip() or "Assistant Professor",
            department=cd.get("department"),
            email=cd.get("email", ""),
            phone=cd.get("phone", ""),
            can_publish_notifications=cd.get("can_publish_notifications", True),
        )
        messages.success(request, f"Faculty account {cd['employee_id']} ({cd['full_name']}) created.")
        return redirect("accounts:faculty_list")
    return render(
        request,
        "accounts/faculty_form.html",
        {"form": form, "form_title": "Add Faculty Member", "is_create": True},
    )


@admin_required
def faculty_edit(request, pk):
    """Administrator edits a faculty member's profile and active status."""
    teacher = get_object_or_404(TeacherProfile.objects.select_related("user"), pk=pk)
    form = FacultyEditForm(request.POST or None, instance=teacher)
    if request.method == "POST" and form.is_valid():
        updated = form.save()
        if updated.user.is_active != updated.is_active:
            updated.user.is_active = updated.is_active
            updated.user.save(update_fields=["is_active"])
        messages.success(request, f"Updated faculty profile for {updated.full_name}.")
        return redirect("accounts:faculty_list")
    return render(
        request,
        "accounts/faculty_form.html",
        {"form": form, "form_title": f"Edit Faculty · {teacher.full_name}", "teacher": teacher, "is_create": False},
    )
