"""Views for Course Catalogue, Simulated Checkout, Sequential Modules,
Strict Module Assessments, Automatic Course Completion & 7-Day Milestones (PS 14A)."""

import json
import uuid

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from academics.models import Subject
from accounts.decorators import admin_required, student_required, teacher_or_admin_required

from . import services
from .certificate_pdf import build_certificate_pdf
from .forms import (
    CourseForm,
    CourseModuleForm,
    CourseRefundRequestForm,
    ModuleQuestionForm,
    ModuleResourceForm,
    SimulatedCheckoutForm,
)
from .models import (
    Course,
    CourseCategory,
    CourseCertificate,
    CourseCompletion,
    CourseEnrolment,
    CourseModule,
    CoursePayment,
    CoursePaymentStatus,
    CourseRefundAuditLog,
    CourseRefundRequest,
    CourseRefundStatus,
    DifficultyLevel,
    LearningMilestone,
    ModuleCompletion,
    ModuleQuestion,
    ModuleResource,
    ModuleTestAttempt,
)
from .refund_gateway import RefundGatewayError, RefundGatewayResult, get_refund_gateway


def _check_course_manage_permission(request, course):
    """Ensure only admins or the course's assigned instructor can edit it."""
    if request.user.is_admin_staff or request.user.is_superuser:
        return
    teacher = getattr(request.user, "teacher_profile", None)
    if teacher is None or course.instructor_id != teacher.id:
        raise PermissionDenied("You can only manage courses assigned to you.")


# ---------------------------------------------------------------------------
# Course Catalogue & Course Details
# ---------------------------------------------------------------------------

@login_required
def catalogue(request):
    """Searchable & filterable Course Catalogue showing price, availability, and enrolment status."""
    query = request.GET.get("q", "").strip()
    subject_id = request.GET.get("subject", "").strip()
    level = request.GET.get("level", "").strip()
    category = request.GET.get("category", "").strip()
    only_relevant = request.GET.get("recommended", "") == "1"

    courses_qs = (
        Course.objects.filter(is_published=True)
        .select_related("instructor", "instructor__department", "subject", "programme")
        .annotate(
            module_total=Count("modules", filter=Q(modules__is_published=True), distinct=True),
            enrolled_total=Count("enrolments", distinct=True),
        )
    )

    if query:
        courses_qs = courses_qs.filter(
            Q(title__icontains=query)
            | Q(code__icontains=query)
            | Q(short_description__icontains=query)
            | Q(description__icontains=query)
            | Q(subject__name__icontains=query)
            | Q(subject__code__icontains=query)
            | Q(instructor__full_name__icontains=query)
        )
    if subject_id.isdigit():
        courses_qs = courses_qs.filter(subject_id=int(subject_id))
    if level in {c[0] for c in DifficultyLevel.choices}:
        courses_qs = courses_qs.filter(level=level)
    if category in {c[0] for c in CourseCategory.choices}:
        courses_qs = courses_qs.filter(category=category)

    student = getattr(request.user, "student_profile", None) if request.user.is_student else None
    enrolled_map = {}
    relevant_course_ids = set()

    if student is not None:
        for enr in CourseEnrolment.objects.filter(student=student).select_related("course_completion", "refund_request").prefetch_related("completions"):
            enrolled_map[enr.course_id] = enr

        student_subj_ids = list(student.subjects.values_list("id", flat=True))
        sem_num = student.semester.number if student.semester else None
        rel_q = Q(subject_id__in=student_subj_ids)
        if student.programme_id:
            if sem_num:
                rel_q |= Q(programme_id=student.programme_id, semester_number=sem_num)
            else:
                rel_q |= Q(programme_id=student.programme_id)
        relevant_course_ids = set(Course.objects.filter(is_published=True).filter(rel_q).values_list("id", flat=True))
        if only_relevant:
            courses_qs = courses_qs.filter(id__in=relevant_course_ids)

    course_cards = []
    for c in courses_qs.order_by("title"):
        enrolment = enrolled_map.get(c.id)
        course_cards.append(
            {
                "course": c,
                "enrolment": enrolment,
                "is_enrolled": enrolment is not None and enrolment.is_active,
                "is_revoked": enrolment is not None and not enrolment.is_active,
                "is_relevant": c.id in relevant_course_ids,
                "progress": enrolment.completion_percentage if enrolment else 0,
            }
        )

    subjects_with_courses = Subject.objects.filter(is_active=True, courses__is_published=True).distinct().order_by("code")

    return render(
        request,
        "courses/catalogue.html",
        {
            "course_cards": course_cards,
            "query": query,
            "selected_subject": subject_id,
            "selected_level": level,
            "selected_category": category,
            "only_relevant": only_relevant,
            "subjects": subjects_with_courses,
            "level_choices": DifficultyLevel.choices,
            "category_choices": CourseCategory.choices,
            "student": student,
        },
    )


@login_required
def course_detail(request, pk):
    """Dedicated course page with price, description, objectives, instructor, modules, and resources."""
    course = get_object_or_404(
        Course.objects.select_related("instructor", "instructor__department", "subject", "programme"),
        pk=pk,
    )
    if not course.is_published and not (request.user.is_admin_staff or request.user.is_teacher):
        raise PermissionDenied("This course is not currently published.")

    modules = list(course.modules.filter(is_published=True).prefetch_related("resources", "questions").order_by("order"))
    student = getattr(request.user, "student_profile", None) if request.user.is_student else None
    enrolment = None
    completed_module_ids = set()

    if student is not None:
        enrolment = (
            CourseEnrolment.objects.filter(student=student, course=course)
            .select_related("course_completion", "payment", "refund_request")
            .first()
        )
        if enrolment:
            completed_module_ids = set(enrolment.completions.filter(passed=True).values_list("module_id", flat=True))

    can_manage = request.user.is_admin_staff or (
        request.user.is_teacher
        and getattr(request.user, "teacher_profile", None) is not None
        and course.instructor_id == request.user.teacher_profile.id
    )

    return render(
        request,
        "courses/detail.html",
        {
            "course": course,
            "modules": modules,
            "enrolment": enrolment,
            "completed_module_ids": completed_module_ids,
            "can_manage": can_manage,
        },
    )


# ---------------------------------------------------------------------------
# Enrolment & Simulated Payment Gateway
# ---------------------------------------------------------------------------

@student_required
def enrol(request, pk):
    """Enrol student directly for free courses, or redirect paid courses to simulated checkout."""
    course = get_object_or_404(Course, pk=pk)
    student = getattr(request.user, "student_profile", None)
    if student is None:
        messages.error(request, "Complete your student profile before enrolling in courses.")
        return redirect("dashboard:student")

    if request.method != "POST":
        return redirect("courses:detail", pk=course.pk)

    existing_enr = CourseEnrolment.objects.filter(student=student, course=course).first()
    if existing_enr is not None:
        if not existing_enr.is_active:
            messages.warning(request, f"Your enrolment for {course.title} was refunded and access has been revoked.")
            return redirect("courses:my_courses")
        messages.info(request, f"You are already enrolled in {course.title}.")
        return redirect("courses:learn", pk=course.pk)

    if not course.is_available_for_enrolment:
        messages.error(request, f"{course.title} is currently not available for enrolment.")
        return redirect("courses:detail", pk=course.pk)

    # Paid courses MUST go through the simulated checkout flow
    if course.is_paid:
        return redirect("courses:checkout", pk=course.pk)

    try:
        CourseEnrolment.objects.create(student=student, course=course)
        messages.success(request, f"Enrolment confirmed! You are now enrolled in {course.title}.")
    except IntegrityError:
        messages.info(request, f"You are already enrolled in {course.title}.")

    return redirect("courses:learn", pk=course.pk)


@student_required
def checkout(request, pk):
    """Simulated checkout gateway for paid courses (demonstration only)."""
    course = get_object_or_404(Course.objects.select_related("instructor", "subject"), pk=pk)
    student = getattr(request.user, "student_profile", None)
    if student is None:
        messages.error(request, "Complete your student profile before enrolling in courses.")
        return redirect("dashboard:student")

    existing_enr = CourseEnrolment.objects.filter(student=student, course=course).first()
    if existing_enr is not None:
        if not existing_enr.is_active:
            messages.warning(request, f"Your enrolment for {course.title} was refunded and access has been revoked.")
            return redirect("courses:my_courses")
        messages.info(request, f"You are already enrolled in {course.title}.")
        return redirect("courses:learn", pk=course.pk)

    if not course.is_available_for_enrolment:
        messages.error(request, f"{course.title} is currently unavailable for enrolment.")
        return redirect("courses:detail", pk=course.pk)

    if not course.is_paid:
        return redirect("courses:detail", pk=course.pk)

    form = SimulatedCheckoutForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        action = request.POST.get("action", "success")
        method = form.cleaned_data["payment_method"]
        note = (form.cleaned_data.get("simulated_reference") or f"Simulated {dict(form.fields['payment_method'].choices).get(method)}").strip()[:120]

        # Prevent duplicate successful payments or enrolments
        existing_success = CoursePayment.objects.filter(
            student=student, course=course, status=CoursePaymentStatus.SUCCESS
        ).first()
        if existing_success:
            if not CourseEnrolment.objects.filter(student=student, course=course).exists():
                CourseEnrolment.objects.create(student=student, course=course, payment=existing_success)
            messages.info(request, f"Payment already verified ({existing_success.transaction_id}).")
            return redirect("courses:payment_receipt", payment_pk=existing_success.pk)

        txn_id = f"CFPAY-{uuid.uuid4().hex[:10].upper()}"
        if action == "success":
            with transaction.atomic():
                payment = CoursePayment.objects.create(
                    student=student,
                    course=course,
                    amount=course.price,
                    payment_method=method,
                    status=CoursePaymentStatus.SUCCESS,
                    transaction_id=txn_id,
                    gateway_provider=getattr(settings, "PAYMENT_PROVIDER", "mock"),
                    payment_note=note,
                    paid_at=timezone.now(),
                )
                CourseEnrolment.objects.create(student=student, course=course, payment=payment)
            messages.success(
                request,
                f"Payment successful! Transaction {txn_id} confirmed and you are now enrolled in {course.title}.",
            )
            return redirect("courses:payment_receipt", payment_pk=payment.pk)

        if action == "cancel":
            CoursePayment.objects.create(
                student=student,
                course=course,
                amount=course.price,
                payment_method=method,
                status=CoursePaymentStatus.CANCELLED,
                transaction_id=txn_id,
                payment_note="User cancelled simulated checkout",
            )
            messages.warning(request, "Payment cancelled. You have not been enrolled.")
            return redirect("courses:detail", pk=course.pk)

        # Simulated failed payment — do NOT enrol student
        CoursePayment.objects.create(
            student=student,
            course=course,
            amount=course.price,
            payment_method=method,
            status=CoursePaymentStatus.FAILED,
            transaction_id=txn_id,
            payment_note="Simulated payment gateway failure",
        )
        messages.error(request, f"Simulated payment failed (Ref: {txn_id}). Enrolment was not completed. Please try again.")

    return render(
        request,
        "courses/checkout.html",
        {
            "course": course,
            "student": student,
            "form": form,
        },
    )


@login_required
def payment_receipt(request, payment_pk):
    """Display generated payment receipt for a successful course payment."""
    payment = get_object_or_404(
        CoursePayment.objects.select_related("student", "student__programme", "course"),
        pk=payment_pk,
    )
    if not request.user.is_admin_staff:
        student = getattr(request.user, "student_profile", None)
        if student is None or payment.student_id != student.id:
            raise PermissionDenied("You do not have permission to view this receipt.")

    return render(request, "courses/payment_receipt.html", {"payment": payment})


# ---------------------------------------------------------------------------
# My Courses, Sequential Learning, Module Assessments & 7-Day Milestone
# ---------------------------------------------------------------------------

@student_required
def my_courses(request):
    """Display all enrolled courses, passed vs pending modules, completion badge, and 7-day milestone."""
    student = getattr(request.user, "student_profile", None)
    if student is None:
        return render(request, "dashboard/student_no_profile.html")

    enrolments = list(
        CourseEnrolment.objects.filter(student=student)
        .select_related(
            "course",
            "course__instructor",
            "course__subject",
            "payment",
            "refund_request",
            "course_completion",
            "learning_milestone",
        )
        .prefetch_related("course__modules", "completions")
    )

    items = []
    completed_courses = 0
    total_modules_done = 0
    total_modules_all = 0
    milestones_count = 0

    for enr in enrolments:
        mods = [m for m in enr.course.modules.all() if m.is_published]
        passed_ids = {c.module_id for c in enr.completions.all() if c.passed}
        completed_mods = [m for m in mods if m.id in passed_ids]
        pending_mods = [m for m in mods if m.id not in passed_ids]
        pct = enr.completion_percentage
        is_done = enr.is_completed
        if is_done and enr.is_active:
            completed_courses += 1
        milestone_info = services.get_seven_day_status(enr)
        if milestone_info["awarded"] and enr.is_active:
            milestones_count += 1
        if enr.is_active:
            total_modules_done += len(completed_mods)
            total_modules_all += len(mods)
        refund_info = services.evaluate_refund_eligibility(enr)

        items.append(
            {
                "enrolment": enr,
                "course": enr.course,
                "is_active": enr.is_active,
                "revoked_at": enr.revoked_at,
                "total_modules": len(mods),
                "completed_count": len(completed_mods),
                "pending_count": len(pending_mods),
                "completed_modules": completed_mods,
                "pending_modules": pending_mods,
                "percentage": pct,
                "is_completed": is_done and enr.is_active,
                "completed_at": enr.completed_at,
                "milestone": milestone_info,
                "refund": refund_info,
            }
        )

    return render(
        request,
        "courses/my_courses.html",
        {
            "student": student,
            "items": items,
            "completed_courses": completed_courses,
            "total_modules_done": total_modules_done,
            "total_modules_all": total_modules_all,
            "milestones_count": milestones_count,
        },
    )


@student_required
def learn(request, pk):
    """Course learning roadmap showing unlocked vs locked sequential modules."""
    student = getattr(request.user, "student_profile", None)
    if student is None:
        return render(request, "dashboard/student_no_profile.html")

    course = get_object_or_404(Course.objects.select_related("instructor", "subject"), pk=pk)
    enrolment = (
        CourseEnrolment.objects.filter(student=student, course=course)
        .select_related("course_completion", "learning_milestone")
        .first()
    )
    if enrolment is None:
        messages.warning(request, "Please enrol in this course to access module learning.")
        return redirect("courses:detail", pk=course.pk)
    if not enrolment.is_active:
        raise PermissionDenied("Your access to this course has been revoked following a processed refund.")

    module_rows = services.get_module_access_map(enrolment)
    total_count = len(module_rows)
    completed_count = sum(1 for r in module_rows if r["is_passed"])
    percentage = enrolment.completion_percentage
    milestone_info = services.get_seven_day_status(enrolment)

    return render(
        request,
        "courses/learn.html",
        {
            "course": course,
            "enrolment": enrolment,
            "module_rows": module_rows,
            "completed_count": completed_count,
            "pending_count": total_count - completed_count,
            "total_count": total_count,
            "percentage": percentage,
            "is_completed": enrolment.is_completed,
            "completed_at": enrolment.completed_at,
            "milestone": milestone_info,
        },
    )


@student_required
def module_detail(request, pk, module_pk):
    """Module learning workspace: material + resources + assessment launcher.

    Strictly enforces sequential module unlocking on the backend (returns 403 if locked).
    """
    student = getattr(request.user, "student_profile", None)
    if student is None:
        return render(request, "dashboard/student_no_profile.html")

    course = get_object_or_404(Course, pk=pk)
    enrolment = get_object_or_404(CourseEnrolment, student=student, course=course)
    if not enrolment.is_active:
        raise PermissionDenied("Your access to this course has been revoked following a processed refund.")
    module = get_object_or_404(CourseModule.objects.prefetch_related("resources", "questions"), pk=module_pk, course=course)

    if not services.is_module_unlocked(enrolment, module):
        raise PermissionDenied("This module is locked. Pass the previous module's assessment test first.")

    progress = ModuleCompletion.objects.filter(enrolment=enrolment, module=module).first()
    attempts = list(
        ModuleTestAttempt.objects.filter(enrolment=enrolment, module=module, submitted_at__isnull=False)
        .order_by("-attempt_number")
    )
    attempts_used = len(attempts)
    attempts_remaining = max(0, module.max_attempts - attempts_used)

    return render(
        request,
        "courses/module_detail.html",
        {
            "course": course,
            "enrolment": enrolment,
            "module": module,
            "progress": progress,
            "material_completed": bool(progress and progress.material_completed),
            "is_passed": bool(progress and progress.passed),
            "attempts": attempts,
            "attempts_used": attempts_used,
            "attempts_remaining": attempts_remaining,
            "question_bank_count": module.questions.count(),
        },
    )


@student_required
def complete_material(request, pk, module_pk):
    """Mark a module's learning material as completed so the assessment test unlocks."""
    student = getattr(request.user, "student_profile", None)
    if student is None or request.method != "POST":
        return redirect("courses:module_detail", pk=pk, module_pk=module_pk)

    course = get_object_or_404(Course, pk=pk)
    enrolment = get_object_or_404(CourseEnrolment, student=student, course=course)
    if not enrolment.is_active:
        raise PermissionDenied("Your access to this course has been revoked following a processed refund.")
    module = get_object_or_404(CourseModule, pk=module_pk, course=course)

    if not services.is_module_unlocked(enrolment, module):
        raise PermissionDenied("Cannot complete material for a locked module.")

    services.mark_material_completed(enrolment, module)
    messages.success(request, f"Learning material completed! You can now take the Module {module.order} assessment test.")
    return redirect("courses:module_detail", pk=course.pk, module_pk=module.pk)


@student_required
def module_test(request, pk, module_pk):
    """Timed, randomized MCQ module assessment test (never reveals answers before submission)."""
    student = getattr(request.user, "student_profile", None)
    if student is None:
        return render(request, "dashboard/student_no_profile.html")

    course = get_object_or_404(Course, pk=pk)
    enrolment = get_object_or_404(CourseEnrolment, student=student, course=course)
    if not enrolment.is_active:
        raise PermissionDenied("Your access to this course has been revoked following a processed refund.")
    module = get_object_or_404(CourseModule, pk=module_pk, course=course)

    # Strict backend enforcement: unlocked AND material completed
    if not services.is_module_unlocked(enrolment, module):
        raise PermissionDenied("This module assessment is locked until the previous module is passed.")

    progress = ModuleCompletion.objects.filter(enrolment=enrolment, module=module).first()
    if not progress or not progress.material_completed:
        messages.warning(request, "Please complete the module learning material before attempting the test.")
        return redirect("courses:module_detail", pk=course.pk, module_pk=module.pk)

    if progress.passed:
        messages.info(request, "You have already passed this module assessment.")
        return redirect("courses:module_detail", pk=course.pk, module_pk=module.pk)

    if request.method == "POST":
        attempt_id = request.POST.get("attempt_id")
        attempt = get_object_or_404(
            ModuleTestAttempt, pk=attempt_id, enrolment=enrolment, module=module
        )
        if attempt.is_submitted:
            return redirect("courses:attempt_result", pk=course.pk, module_pk=module.pk, attempt_pk=attempt.pk)

        services.evaluate_and_submit_attempt(attempt, request.POST)
        if attempt.passed:
            messages.success(
                request,
                f"Congratulations! You scored {attempt.score_percentage}% and passed Module {module.order}.",
            )
        elif attempt.timed_out:
            messages.error(request, "Time limit expired before submission. This attempt was marked as timed out.")
        else:
            messages.warning(
                request,
                f"You scored {attempt.score_percentage}% (required {module.passing_percentage}%). Review the material and try again.",
            )
        return redirect("courses:attempt_result", pk=course.pk, module_pk=module.pk, attempt_pk=attempt.pk)

    attempt, err = services.start_or_resume_test_attempt(enrolment, module)
    if err:
        messages.error(request, err)
        return redirect("courses:module_detail", pk=course.pk, module_pk=module.pk)

    q_ids = attempt.question_ids
    q_map = {q.id: q for q in ModuleQuestion.objects.filter(id__in=q_ids)}
    questions = [q_map[qid] for qid in q_ids if qid in q_map]

    deadline = attempt.started_at + timezone.timedelta(minutes=module.time_limit_minutes)
    seconds_remaining = max(0, int((deadline - timezone.now()).total_seconds()))

    return render(
        request,
        "courses/module_test.html",
        {
            "course": course,
            "module": module,
            "attempt": attempt,
            "questions": questions,
            "seconds_remaining": seconds_remaining,
        },
    )


@student_required
def attempt_result(request, pk, module_pk, attempt_pk):
    """Display final score, pass/fail status, and question review ONLY after submission."""
    student = getattr(request.user, "student_profile", None)
    course = get_object_or_404(Course, pk=pk)
    enrolment = get_object_or_404(CourseEnrolment, student=student, course=course)
    if not enrolment.is_active:
        raise PermissionDenied("Your access to this course has been revoked following a processed refund.")
    module = get_object_or_404(CourseModule, pk=module_pk, course=course)
    attempt = get_object_or_404(ModuleTestAttempt, pk=attempt_pk, enrolment=enrolment, module=module)

    if not attempt.is_submitted:
        return redirect("courses:module_test", pk=course.pk, module_pk=module.pk)

    q_ids = attempt.question_ids
    q_map = {q.id: q for q in ModuleQuestion.objects.filter(id__in=q_ids)}
    ans_map = attempt.answers_map

    review_rows = []
    for qid in q_ids:
        q = q_map.get(qid)
        if not q:
            continue
        selected = ans_map.get(str(qid), "")
        review_rows.append(
            {
                "question": q,
                "selected": selected,
                "is_correct": selected == q.correct_option,
            }
        )

    attempts_used = ModuleTestAttempt.objects.filter(enrolment=enrolment, module=module, submitted_at__isnull=False).count()

    return render(
        request,
        "courses/attempt_result.html",
        {
            "course": course,
            "enrolment": enrolment,
            "module": module,
            "attempt": attempt,
            "review_rows": review_rows,
            "attempts_remaining": max(0, module.max_attempts - attempts_used),
        },
    )


# ---------------------------------------------------------------------------
# Faculty & Admin Course, Module, Question Bank & Payment Management
# ---------------------------------------------------------------------------

@teacher_or_admin_required
def manage(request):
    """Manage courses (faculty see their own courses; admin sees all)."""
    is_admin = request.user.is_admin_staff
    teacher = getattr(request.user, "teacher_profile", None)

    qs = Course.objects.select_related("instructor", "subject", "programme").annotate(
        module_count=Count("modules", distinct=True),
        enrolment_count=Count("enrolments", distinct=True),
    )
    if not is_admin:
        if teacher is None:
            return render(request, "dashboard/teacher_no_profile.html")
        qs = qs.filter(instructor=teacher)

    return render(
        request,
        "courses/manage.html",
        {"courses": qs.order_by("-created_at"), "is_admin": is_admin},
    )


@teacher_or_admin_required
def create_course(request):
    is_admin = request.user.is_admin_staff
    teacher = getattr(request.user, "teacher_profile", None)
    if not is_admin and teacher is None:
        return render(request, "dashboard/teacher_no_profile.html")

    form = CourseForm(request.POST or None, teacher=None if is_admin else teacher)
    if request.method == "POST" and form.is_valid():
        course = form.save(commit=False)
        if not is_admin and teacher is not None:
            course.instructor = teacher
        course.save()
        messages.success(request, f"Course \u201c{course.title}\u201d created. Add sequential modules and questions.")
        return redirect("courses:manage_modules", pk=course.pk)

    return render(
        request,
        "courses/course_form.html",
        {"form": form, "form_title": "Create New Course"},
    )


@teacher_or_admin_required
def edit_course(request, pk):
    course = get_object_or_404(Course, pk=pk)
    _check_course_manage_permission(request, course)
    is_admin = request.user.is_admin_staff
    teacher = getattr(request.user, "teacher_profile", None)

    form = CourseForm(request.POST or None, instance=course, teacher=None if is_admin else teacher)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        if not is_admin and teacher is not None:
            updated.instructor = teacher
        updated.save()
        messages.success(request, f"Updated course \u201c{updated.title}\u201d.")
        return redirect("courses:manage")

    return render(
        request,
        "courses/course_form.html",
        {"form": form, "form_title": f"Edit Course · {course.code}", "course": course},
    )


@teacher_or_admin_required
def manage_modules(request, pk):
    """Add/manage modules, assessment configuration, and learning resources."""
    course = get_object_or_404(Course.objects.select_related("instructor", "subject"), pk=pk)
    _check_course_manage_permission(request, course)

    next_order = (course.modules.order_by("-order").values_list("order", flat=True).first() or 0) + 1
    module_form = CourseModuleForm(request.POST or None, initial={"order": next_order})
    resource_form = ModuleResourceForm()

    if request.method == "POST" and "add_module" in request.POST:
        if module_form.is_valid():
            mod = module_form.save(commit=False)
            mod.course = course
            try:
                mod.save()
                messages.success(request, f"Module \u201c{mod.title}\u201d added.")
                return redirect("courses:manage_modules", pk=course.pk)
            except IntegrityError:
                module_form.add_error("order", f"Module order {mod.order} already exists for this course.")

    modules = course.modules.prefetch_related("resources", "questions").order_by("order")
    return render(
        request,
        "courses/manage_modules.html",
        {
            "course": course,
            "modules": modules,
            "module_form": module_form,
            "resource_form": resource_form,
        },
    )


@teacher_or_admin_required
def edit_module(request, pk, module_pk):
    """Edit module material, passing percentage, time limit, and max attempts."""
    course = get_object_or_404(Course, pk=pk)
    _check_course_manage_permission(request, course)
    module = get_object_or_404(CourseModule, pk=module_pk, course=course)

    form = CourseModuleForm(request.POST or None, instance=module)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Module {module.order} settings updated.")
        return redirect("courses:manage_modules", pk=course.pk)

    return render(
        request,
        "courses/module_form.html",
        {"course": course, "module": module, "form": form},
    )


@teacher_or_admin_required
def manage_questions(request, pk, module_pk):
    """Create and manage the MCQ question bank for a module."""
    course = get_object_or_404(Course, pk=pk)
    _check_course_manage_permission(request, course)
    module = get_object_or_404(CourseModule, pk=module_pk, course=course)

    form = ModuleQuestionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        q = form.save(commit=False)
        q.module = module
        q.save()
        messages.success(request, "Question added to module question bank.")
        return redirect("courses:manage_questions", pk=course.pk, module_pk=module.pk)

    questions = module.questions.all().order_by("id")
    return render(
        request,
        "courses/manage_questions.html",
        {"course": course, "module": module, "questions": questions, "form": form},
    )


@teacher_or_admin_required
def delete_question(request, pk, module_pk, question_pk):
    course = get_object_or_404(Course, pk=pk)
    _check_course_manage_permission(request, course)
    module = get_object_or_404(CourseModule, pk=module_pk, course=course)
    question = get_object_or_404(ModuleQuestion, pk=question_pk, module=module)
    if request.method == "POST":
        question.delete()
        messages.success(request, "Question deleted.")
    return redirect("courses:manage_questions", pk=course.pk, module_pk=module.pk)


@teacher_or_admin_required
def add_resource(request, pk, module_pk):
    course = get_object_or_404(Course, pk=pk)
    _check_course_manage_permission(request, course)
    module = get_object_or_404(CourseModule, pk=module_pk, course=course)

    if request.method == "POST":
        form = ModuleResourceForm(request.POST, request.FILES)
        if form.is_valid():
            res = form.save(commit=False)
            res.module = module
            res.save()
            messages.success(request, f"Resource \u201c{res.title}\u201d added to {module.title}.")
        else:
            for err in form.non_field_errors():
                messages.error(request, err)
            for field, errs in form.errors.items():
                if field != "__all__":
                    messages.error(request, f"{field}: {' '.join(errs)}")
    return redirect("courses:manage_modules", pk=course.pk)


@teacher_or_admin_required
def delete_module(request, pk, module_pk):
    course = get_object_or_404(Course, pk=pk)
    _check_course_manage_permission(request, course)
    module = get_object_or_404(CourseModule, pk=module_pk, course=course)
    if request.method == "POST":
        module.delete()
        messages.success(request, "Module removed.")
    return redirect("courses:manage_modules", pk=course.pk)


@teacher_or_admin_required
def delete_resource(request, pk, resource_pk):
    course = get_object_or_404(Course, pk=pk)
    _check_course_manage_permission(request, course)
    resource = get_object_or_404(ModuleResource, pk=resource_pk, module__course=course)
    if request.method == "POST":
        resource.delete()
        messages.success(request, "Resource removed.")
    return redirect("courses:manage_modules", pk=course.pk)


@teacher_or_admin_required
def progress_overview(request):
    """Student course completion & 7-day learning milestone analytics for faculty & admins."""
    is_admin = request.user.is_admin_staff
    teacher = getattr(request.user, "teacher_profile", None)

    enrolments_qs = CourseEnrolment.objects.select_related(
        "student",
        "student__programme",
        "student__semester",
        "course",
        "course__subject",
        "course_completion",
        "course_completion__certificate",
        "learning_milestone",
    ).prefetch_related("course__modules", "completions")

    courses_qs = Course.objects.all()
    if not is_admin:
        if teacher is None:
            return render(request, "dashboard/teacher_no_profile.html")
        enrolments_qs = enrolments_qs.filter(course__instructor=teacher)
        courses_qs = courses_qs.filter(instructor=teacher)

    course_id = request.GET.get("course", "").strip()
    if course_id.isdigit():
        enrolments_qs = enrolments_qs.filter(course_id=int(course_id))

    rows = []
    completed_enrolments = 0
    fast_starters = 0
    for enr in enrolments_qs:
        pct = enr.completion_percentage
        if enr.is_completed:
            completed_enrolments += 1
        if enr.fast_starter_milestone:
            fast_starters += 1
        rows.append(
            {
                "enrolment": enr,
                "student": enr.student,
                "course": enr.course,
                "completed_modules": enr.completed_modules_count,
                "total_modules": enr.total_modules_count,
                "percentage": pct,
                "is_completed": enr.is_completed,
                "completed_at": enr.completed_at,
                "milestone": enr.fast_starter_milestone,
            }
        )

    chart_labels = []
    chart_enrolments = []
    for c in courses_qs.annotate(cnt=Count("enrolments")).order_by("-cnt")[:8]:
        chart_labels.append(c.code)
        chart_enrolments.append(c.cnt)

    return render(
        request,
        "courses/progress_overview.html",
        {
            "rows": rows,
            "courses": courses_qs.order_by("title"),
            "selected_course": course_id,
            "total_enrolments": len(rows),
            "completed_enrolments": completed_enrolments,
            "fast_starters": fast_starters,
            "avg_completion": round(sum(r["percentage"] for r in rows) / len(rows), 1) if rows else 0,
            "chart_labels_json": json.dumps(chart_labels),
            "chart_enrolments_json": json.dumps(chart_enrolments),
        },
    )


@admin_required
def admin_payments(request):
    """Administrator view of simulated course payment transactions."""
    payments = CoursePayment.objects.select_related("student", "course").all()
    status_filter = request.GET.get("status", "").strip()
    if status_filter in {c[0] for c in CoursePaymentStatus.choices}:
        payments = payments.filter(status=status_filter)

    total_revenue = CoursePayment.objects.filter(status=CoursePaymentStatus.SUCCESS).aggregate(s=Sum("amount"))["s"] or 0
    success_count = CoursePayment.objects.filter(status=CoursePaymentStatus.SUCCESS).count()
    failed_count = CoursePayment.objects.filter(status__in=[CoursePaymentStatus.FAILED, CoursePaymentStatus.CANCELLED]).count()

    return render(
        request,
        "courses/admin_payments.html",
        {
            "payments": payments[:200],
            "total_revenue": total_revenue,
            "success_count": success_count,
            "failed_count": failed_count,
            "status_choices": CoursePaymentStatus.choices,
            "selected_status": status_filter,
        },
    )


# ---------------------------------------------------------------------------
# Course Completion Certificate Download & Admin Certificate Registry
# ---------------------------------------------------------------------------

def _render_certificate_pdf_response(cert):
    """Build a downloadable PDF HttpResponse from a CourseCertificate record."""
    completion_date = cert.completion.completed_at or cert.issued_at
    pdf_bytes = build_certificate_pdf(
        college_name="XYZ College Of Engineering",
        student_name=cert.student.full_name,
        usn=cert.student.usn,
        course_title=cert.course.title,
        course_code=cert.course.code,
        completion_date_str=timezone.localtime(completion_date).strftime("%d %B %Y"),
        certificate_id=cert.certificate_id,
    )
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    filename = f"CampusFlow_Certificate_{cert.student.usn}_{cert.course.code}.pdf"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def download_certificate(request, pk):
    """Download the PDF completion certificate for a completed course.

    Rules enforced on backend:
    - Students can only download their own certificates after completing the course.
    - Fetches student name/USN, course title, and actual completion date from DB.
    - Reuses the single CourseCertificate record (never creates duplicates).
    """
    course = get_object_or_404(Course, pk=pk)

    if request.user.is_admin_staff and request.GET.get("student", "").isdigit():
        from accounts.models import StudentProfile

        student = get_object_or_404(StudentProfile, pk=int(request.GET["student"]))
    else:
        if not request.user.is_student:
            raise PermissionDenied("Only enrolled students or administrators can download certificates.")
        student = getattr(request.user, "student_profile", None)
        if student is None:
            raise PermissionDenied("Student profile required.")

    enrolment = CourseEnrolment.objects.filter(student=student, course=course).first()
    completion = CourseCompletion.objects.filter(student=student, course=course).first()
    if enrolment is None or not enrolment.is_active or completion is None or not enrolment.is_completed:
        raise PermissionDenied(
            "You must hold an active enrolment and pass all required assessments before downloading a certificate."
        )

    cert = services.get_or_create_certificate(completion)
    return _render_certificate_pdf_response(cert)


@login_required
def download_certificate_by_id(request, cert_pk):
    """Download a specific CourseCertificate by PK (strictly owner student or admin only)."""
    cert = get_object_or_404(
        CourseCertificate.objects.select_related("student", "course", "completion"),
        pk=cert_pk,
    )
    if not request.user.is_admin_staff:
        student = getattr(request.user, "student_profile", None)
        if student is None or cert.student_id != student.id:
            raise PermissionDenied("You are not authorized to download another student's certificate.")
        if not cert.completion.enrolment.is_active:
            raise PermissionDenied("Your access to this course has been revoked following a processed refund.")

    return _render_certificate_pdf_response(cert)


@admin_required
def admin_certificates(request):
    """Administrator registry of all issued course completion certificates."""
    # Ensure any completed courses without a persisted certificate row get one deterministically
    for comp in CourseCompletion.objects.select_related("student", "course").all():
        services.get_or_create_certificate(comp)

    query = request.GET.get("q", "").strip()
    course_id = request.GET.get("course", "").strip()

    certs = CourseCertificate.objects.select_related("student", "course", "completion").order_by("-issued_at")
    if query:
        certs = certs.filter(
            Q(certificate_id__icontains=query)
            | Q(student__usn__icontains=query)
            | Q(student__full_name__icontains=query)
            | Q(course__title__icontains=query)
            | Q(course__code__icontains=query)
        )
    if course_id.isdigit():
        certs = certs.filter(course_id=int(course_id))

    return render(
        request,
        "courses/admin_certificates.html",
        {
            "certificates": certs,
            "courses": Course.objects.order_by("title"),
            "query": query,
            "selected_course": course_id,
        },
    )


# ---------------------------------------------------------------------------
# 7-Day Course Refund System (Student, Admin & Gateway Webhook)
# ---------------------------------------------------------------------------

@student_required
def request_refund(request, pk):
    """Display refund confirmation & process 7-day refund back to original payment source."""
    student = getattr(request.user, "student_profile", None)
    if student is None:
        return render(request, "dashboard/student_no_profile.html")

    course = get_object_or_404(Course, pk=pk)
    enrolment = (
        CourseEnrolment.objects.filter(student=student, course=course)
        .select_related("payment", "refund_request", "course")
        .first()
    )
    if enrolment is None:
        raise PermissionDenied("You can only request a refund for your own enrolled course.")

    eligibility = services.evaluate_refund_eligibility(enrolment)
    if not eligibility["eligible"]:
        messages.error(request, f"Refund unavailable: {eligibility['status_label']}")
        return redirect("courses:my_courses")

    is_mock_mode = (getattr(settings, "PAYMENT_PROVIDER", "mock") or "mock").strip().lower() != "razorpay"
    form = CourseRefundRequestForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        simulate_outcome = request.POST.get("simulate_outcome", "processed") if is_mock_mode else "processed"
        try:
            refund_req = services.submit_course_refund_request(
                enrolment,
                reason=form.cleaned_data["reason"],
                actor=request.user,
                simulate_outcome=simulate_outcome,
            )
        except (services.RefundValidationError, RefundGatewayError) as exc:
            messages.error(request, str(exc))
            return redirect("courses:my_courses")

        if refund_req.status == CourseRefundStatus.REFUNDED:
            sim_tag = " (Simulated Demo Refund — no real money transferred)" if refund_req.is_simulated else ""
            messages.success(
                request,
                f"Refund {refund_req.refund_id} confirmed{sim_tag}. ₹{refund_req.amount} will return to your original "
                f"{refund_req.payment.get_payment_method_display()} source ({refund_req.payment.transaction_id}). "
                f"Your access to {course.title} has been revoked.",
            )
        elif refund_req.status == CourseRefundStatus.FAILED:
            messages.error(
                request,
                f"Refund request {refund_req.refund_id} failed at payment gateway ({refund_req.gateway_response_message}). "
                f"Your course access remains active pending retry or admin review.",
            )
        else:
            messages.info(
                request,
                f"Refund request {refund_req.refund_id} submitted and awaiting gateway confirmation "
                f"(Ref: {refund_req.gateway_refund_id}). Access remains active until confirmed.",
            )
        return redirect("courses:my_courses")

    return render(
        request,
        "courses/request_refund.html",
        {
            "course": course,
            "enrolment": enrolment,
            "payment": eligibility["payment"],
            "eligibility": eligibility,
            "form": form,
            "is_mock_mode": is_mock_mode,
        },
    )


@admin_required
def admin_refunds(request):
    """Administrator Refund Management dashboard & immutable audit history."""
    status_filter = request.GET.get("status", "").strip()
    query = request.GET.get("q", "").strip()

    refunds_qs = (
        CourseRefundRequest.objects.select_related("student", "course", "payment", "enrolment")
        .prefetch_related("audit_logs__actor")
        .order_by("-requested_at")
    )
    if status_filter in {c[0] for c in CourseRefundStatus.choices}:
        refunds_qs = refunds_qs.filter(status=status_filter)
    if query:
        refunds_qs = refunds_qs.filter(
            Q(refund_id__icontains=query)
            | Q(gateway_refund_id__icontains=query)
            | Q(payment__transaction_id__icontains=query)
            | Q(student__usn__icontains=query)
            | Q(student__full_name__icontains=query)
            | Q(course__code__icontains=query)
            | Q(course__title__icontains=query)
        )

    total_requests = CourseRefundRequest.objects.count()
    refunded_count = CourseRefundRequest.objects.filter(status=CourseRefundStatus.REFUNDED).count()
    refunded_amount = CourseRefundRequest.objects.filter(status=CourseRefundStatus.REFUNDED).aggregate(s=Sum("amount"))[
        "s"
    ] or 0
    pending_count = CourseRefundRequest.objects.filter(
        status__in=[CourseRefundStatus.PENDING, CourseRefundStatus.PROCESSING]
    ).count()
    failed_count = CourseRefundRequest.objects.filter(status=CourseRefundStatus.FAILED).count()

    recent_audit_logs = CourseRefundAuditLog.objects.select_related(
        "refund_request", "refund_request__student", "refund_request__course", "actor"
    )[:50]

    return render(
        request,
        "courses/admin_refunds.html",
        {
            "refunds": refunds_qs[:200],
            "status_choices": CourseRefundStatus.choices,
            "selected_status": status_filter,
            "query": query,
            "total_requests": total_requests,
            "refunded_count": refunded_count,
            "refunded_amount": refunded_amount,
            "pending_count": pending_count,
            "failed_count": failed_count,
            "recent_audit_logs": recent_audit_logs,
            "is_mock_mode": (getattr(settings, "PAYMENT_PROVIDER", "mock") or "mock").strip().lower() != "razorpay",
        },
    )


@admin_required
@require_POST
def admin_refund_retry(request, refund_pk):
    """Authorised gateway retry or status sync (never overrides status without gateway verification)."""
    refund_req = get_object_or_404(
        CourseRefundRequest.objects.select_related("payment", "enrolment", "course", "student"),
        pk=refund_pk,
    )
    is_mock_mode = (getattr(settings, "PAYMENT_PROVIDER", "mock") or "mock").strip().lower() != "razorpay"
    simulate_outcome = request.POST.get("simulate_outcome", "processed") if is_mock_mode else "processed"

    try:
        updated = services.retry_or_sync_refund(
            refund_req,
            actor=request.user,
            simulate_outcome=simulate_outcome,
        )
    except (services.RefundValidationError, RefundGatewayError) as exc:
        messages.error(request, str(exc))
        return redirect("courses:admin_refunds")

    if updated.status == CourseRefundStatus.REFUNDED:
        messages.success(request, f"Gateway confirmed refund {updated.refund_id}. Course access revoked.")
    elif updated.status == CourseRefundStatus.FAILED:
        messages.error(request, f"Gateway retry failed for {updated.refund_id}: {updated.gateway_response_message}")
    else:
        messages.info(request, f"Gateway status for {updated.refund_id} is {updated.get_status_display()}.")
    return redirect("courses:admin_refunds")


@csrf_exempt
@require_POST
def refund_webhook(request):
    """Verified payment gateway webhook endpoint (e.g. Razorpay refund.processed / refund.failed)."""
    gateway = get_refund_gateway()
    signature = request.META.get("HTTP_X_RAZORPAY_SIGNATURE", "")
    if not gateway.verify_webhook_signature(request.body, signature):
        return JsonResponse({"error": "Invalid webhook signature."}, status=403)

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid JSON payload."}, status=400)

    event = (payload.get("event") or "").strip().lower()
    entity = (payload.get("payload") or {}).get("refund", {}).get("entity", {})
    gw_refund_id = (entity.get("id") or "").strip()
    internal_refund_id = ((entity.get("notes") or {}).get("refund_id") or "").strip()

    refund_req = None
    if gw_refund_id:
        refund_req = CourseRefundRequest.objects.filter(gateway_refund_id=gw_refund_id).first()
    if refund_req is None and internal_refund_id:
        refund_req = CourseRefundRequest.objects.filter(refund_id=internal_refund_id).first()

    if refund_req is None:
        return JsonResponse({"error": "Matching refund request not found."}, status=404)

    raw_status = (entity.get("status") or "").strip().lower()
    if event == "refund.processed" or raw_status == "processed":
        normalized = "processed"
        msg = f"Webhook confirmed refund {gw_refund_id or refund_req.refund_id} processed."
    elif event == "refund.failed" or raw_status == "failed":
        normalized = "failed"
        msg = f"Webhook reported refund {gw_refund_id or refund_req.refund_id} failed."
    else:
        normalized = "pending"
        msg = f"Webhook received ({event or raw_status or 'pending'})."

    gw_result = RefundGatewayResult(
        provider=gateway.name,
        gateway_status=normalized,
        gateway_refund_id=gw_refund_id or refund_req.gateway_refund_id,
        message=msg,
        is_simulated=gateway.is_simulated,
        raw_payload=payload,
    )
    services.apply_gateway_refund_result(refund_req, gw_result, actor=None, source="WEBHOOK")
    return JsonResponse({"ok": True, "refund_id": refund_req.refund_id, "status": refund_req.status})
