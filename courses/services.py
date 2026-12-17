"""Business logic for sequential module unlocking, strict test grading,
automatic course completion, and 7-day learning milestone evaluation."""

import json
import random
import uuid
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.utils import timezone

from notifications.models import Notification, NotificationAudience, NotificationCategory

from .models import (
    CourseCertificate,
    CourseCompletion,
    CoursePaymentStatus,
    CourseRefundAuditLog,
    CourseRefundRequest,
    CourseRefundStatus,
    LearningMilestone,
    ModuleCompletion,
    ModuleQuestion,
    ModuleTestAttempt,
)
from .refund_gateway import RefundGatewayError, get_refund_gateway


def get_ordered_modules(course):
    """Return all published modules for a course in sequential order."""
    return list(course.modules.filter(is_published=True).prefetch_related("resources", "questions").order_by("order", "id"))


def get_module_access_map(enrolment):
    """Compute sequential lock/unlock state and progress for every module in an enrolment.

    Rule: Module 1 is unlocked on enrolment. Module k (k > 1) unlocks ONLY after
    Module k-1 has been completed by passing its assessment test.
    """
    modules = get_ordered_modules(enrolment.course)
    progress_by_mod = {
        mc.module_id: mc
        for mc in ModuleCompletion.objects.filter(enrolment=enrolment)
    }

    result = []
    previous_passed = True  # First module starts unlocked
    for idx, mod in enumerate(modules):
        mc = progress_by_mod.get(mod.id)
        is_unlocked = previous_passed
        is_passed = bool(mc and mc.passed)
        material_done = bool(mc and mc.material_completed)

        attempts_used = ModuleTestAttempt.objects.filter(
            enrolment=enrolment, module=mod, submitted_at__isnull=False
        ).count()

        result.append(
            {
                "index": idx + 1,
                "module": mod,
                "progress": mc,
                "is_unlocked": is_unlocked,
                "material_completed": material_done,
                "is_passed": is_passed,
                "best_score": mc.best_score if mc else Decimal("0.0"),
                "attempts_used": attempts_used,
                "attempts_remaining": max(0, mod.max_attempts - attempts_used),
                "can_take_test": is_unlocked and material_done and not is_passed and attempts_used < mod.max_attempts,
                "question_count": mod.questions.count(),
            }
        )
        previous_passed = is_passed

    return result


def is_module_unlocked(enrolment, module):
    """Strict backend check verifying whether ``module`` is unlocked for ``enrolment``."""
    if module.course_id != enrolment.course_id or not module.is_published:
        return False
    modules = get_ordered_modules(enrolment.course)
    passed_ids = set(
        ModuleCompletion.objects.filter(enrolment=enrolment, passed=True).values_list("module_id", flat=True)
    )
    for idx, mod in enumerate(modules):
        if mod.id == module.id:
            if idx == 0:
                return True
            return modules[idx - 1].id in passed_ids
    return False


def mark_material_completed(enrolment, module):
    """Mark a module's learning material as viewed/completed (prerequisite for the module test)."""
    if not enrolment.is_active:
        raise PermissionDenied("Course access has been revoked; further progress tracking is stopped.")
    mc, _ = ModuleCompletion.objects.get_or_create(enrolment=enrolment, module=module)
    if not mc.material_completed:
        mc.material_completed = True
        mc.material_completed_at = timezone.now()
        mc.save(update_fields=["material_completed", "material_completed_at"])
    return mc


def start_or_resume_test_attempt(enrolment, module):
    """Return an active unsubmitted attempt or create a new randomized attempt within limits."""
    if not enrolment.is_active:
        return None, "Course access has been revoked following a processed refund."
    open_attempt = (
        ModuleTestAttempt.objects.filter(enrolment=enrolment, module=module, submitted_at__isnull=True)
        .order_by("-started_at")
        .first()
    )
    if open_attempt:
        deadline = open_attempt.started_at + timedelta(minutes=module.time_limit_minutes, seconds=15)
        if timezone.now() <= deadline:
            return open_attempt, None
        # Auto-close expired unsubmitted attempt as timed out
        open_attempt.submitted_at = timezone.now()
        open_attempt.timed_out = True
        open_attempt.passed = False
        open_attempt.save(update_fields=["submitted_at", "timed_out", "passed"])

    submitted_count = ModuleTestAttempt.objects.filter(
        enrolment=enrolment, module=module, submitted_at__isnull=False
    ).count()
    if submitted_count >= module.max_attempts:
        return None, f"Maximum attempts ({module.max_attempts}) reached for this module assessment."

    bank_ids = list(module.questions.values_list("id", flat=True))
    if not bank_ids:
        return None, "This module does not have assessment questions configured yet."

    count = min(module.questions_per_attempt, len(bank_ids))
    chosen_ids = random.sample(bank_ids, count)

    attempt = ModuleTestAttempt.objects.create(
        enrolment=enrolment,
        module=module,
        attempt_number=submitted_count + 1,
        question_ids_json=json.dumps(chosen_ids),
        total_questions=count,
    )
    return attempt, None


@transaction.atomic
def evaluate_and_submit_attempt(attempt, post_data):
    """Grade a module assessment server-side, unlock next module, and evaluate course/milestone completion."""
    if not attempt.enrolment.is_active:
        raise PermissionDenied("Course access has been revoked; further progress tracking is stopped.")
    if attempt.is_submitted:
        return attempt

    module = attempt.module
    enrolment = attempt.enrolment
    now = timezone.now()

    deadline = attempt.started_at + timedelta(minutes=module.time_limit_minutes, seconds=20)
    is_timed_out = now > deadline

    question_ids = attempt.question_ids
    questions = {q.id: q for q in ModuleQuestion.objects.filter(id__in=question_ids)}

    submitted_answers = {}
    correct = 0
    for qid in question_ids:
        ans = (post_data.get(f"q_{qid}", "") or "").strip().upper()
        if ans in {"A", "B", "C", "D"}:
            submitted_answers[str(qid)] = ans
            q_obj = questions.get(qid)
            if q_obj and q_obj.correct_option == ans:
                correct += 1

    total = len(question_ids)
    # If the timer expired before submission, mark timed_out and do not award a pass
    score_pct = Decimal(str(round((correct / total) * 100, 1))) if (total and not is_timed_out) else Decimal("0.0")
    passed = (not is_timed_out) and (score_pct >= Decimal(str(module.passing_percentage)))

    attempt.answers_json = json.dumps(submitted_answers)
    attempt.submitted_at = now
    attempt.correct_count = correct if not is_timed_out else 0
    attempt.total_questions = total
    attempt.score_percentage = score_pct
    attempt.passed = passed
    attempt.timed_out = is_timed_out
    attempt.save()

    if passed:
        mc, _ = ModuleCompletion.objects.get_or_create(enrolment=enrolment, module=module)
        mc.material_completed = True
        if mc.material_completed_at is None:
            mc.material_completed_at = now
        mc.passed = True
        if mc.completed_at is None:
            mc.completed_at = now
        if score_pct > mc.best_score:
            mc.best_score = score_pct
        mc.save()

        # Automatically evaluate full course completion & 7-day Fast Starter milestone
        evaluate_automatic_course_completion(enrolment)
        evaluate_seven_day_milestone(enrolment)

    return attempt


def evaluate_automatic_course_completion(enrolment):
    """Automatically mark the course as COMPLETED when every published module's test is passed."""
    published_ids = list(enrolment.course.modules.filter(is_published=True).values_list("id", flat=True))
    if not published_ids:
        return None

    passed_qs = ModuleCompletion.objects.filter(enrolment=enrolment, module_id__in=published_ids, passed=True)
    if passed_qs.count() < len(published_ids):
        return None

    scores = [float(mc.best_score) for mc in passed_qs]
    avg_score = Decimal(str(round(sum(scores) / len(scores), 1))) if scores else Decimal("0.0")

    completion, _ = CourseCompletion.objects.get_or_create(
        enrolment=enrolment,
        defaults={
            "student": enrolment.student,
            "course": enrolment.course,
            "completed_at": timezone.now(),
            "average_score": avg_score,
        },
    )
    get_or_create_certificate(completion)
    return completion


def get_or_create_certificate(completion):
    """Return the single CourseCertificate for a CourseCompletion, creating it once if missing."""
    cert = CourseCertificate.objects.filter(student=completion.student, course=completion.course).first()
    if cert is not None:
        return cert
    year = completion.completed_at.year if completion.completed_at else timezone.now().year
    cert_id = f"CF-CERT-{year}-{uuid.uuid4().hex[:8].upper()}"
    cert, _ = CourseCertificate.objects.get_or_create(
        student=completion.student,
        course=completion.course,
        defaults={
            "completion": completion,
            "certificate_id": cert_id,
            "issued_at": completion.completed_at or timezone.now(),
        },
    )
    return cert


def evaluate_seven_day_milestone(enrolment):
    """Automatically award the 'Fast Starter' badge if >=20% of course modules are passed within 7 days."""
    if hasattr(enrolment, "learning_milestone") or LearningMilestone.objects.filter(enrolment=enrolment).exists():
        return enrolment.learning_milestone

    now = timezone.now()
    seven_day_deadline = enrolment.enrolled_at + timedelta(days=7)
    if now > seven_day_deadline:
        return None

    pct = enrolment.completion_percentage
    if pct >= 20:
        return LearningMilestone.objects.create(
            enrolment=enrolment,
            student=enrolment.student,
            course=enrolment.course,
            badge_name="Fast Starter",
            progress_at_award=pct,
            awarded_at=now,
        )
    return None


def get_seven_day_status(enrolment):
    """Return display data for the student's 7-day learning milestone / progress reminder."""
    milestone = LearningMilestone.objects.filter(enrolment=enrolment).first()
    if milestone:
        return {
            "awarded": True,
            "milestone": milestone,
            "days_left": 0,
            "expired": False,
            "progress": enrolment.completion_percentage,
        }

    deadline = enrolment.enrolled_at + timedelta(days=7)
    now = timezone.now()
    expired = now > deadline
    days_left = max(0, (deadline - now).days + (1 if (deadline - now).seconds > 0 and not expired else 0))
    return {
        "awarded": False,
        "milestone": None,
        "days_left": days_left,
        "expired": expired,
        "progress": enrolment.completion_percentage,
        "needed": max(0, 20 - enrolment.completion_percentage),
    }


# ---------------------------------------------------------------------------
# 7-Day Course Refund Eligibility, Processing & Audit Trail
# ---------------------------------------------------------------------------

class RefundValidationError(Exception):
    """Raised when a refund request fails server-side eligibility or duplicate checks."""


def _format_remaining_refund_time(remaining_seconds):
    if remaining_seconds <= 0:
        return "Expired"
    days = remaining_seconds // 86400
    hours = (remaining_seconds % 86400) // 3600
    mins = (remaining_seconds % 3600) // 60
    if days > 0:
        return f"{days}d {hours}h remaining"
    if hours > 0:
        return f"{hours}h {mins}m remaining"
    return f"{max(1, mins)}m remaining"


def evaluate_refund_eligibility(enrolment):
    """Compute server-side 7-day refund eligibility for a CourseEnrolment.

    Eligibility requires ALL of:
    1. Paid course with a verified SUCCESS CoursePayment (amount > 0).
    2. No existing CourseRefundRequest (duplicates forbidden).
    3. Current timestamp is within 7 days of ``enrolment.enrolled_at``.
    4. At least 20% of published modules were legitimately passed (material + test)
       within that same 7-day window.
    """
    payment = getattr(enrolment, "payment", None)
    payment_verified = bool(
        payment is not None
        and payment.status == CoursePaymentStatus.SUCCESS
        and payment.amount > Decimal("0.00")
    )
    existing_refund = CourseRefundRequest.objects.filter(enrolment=enrolment).first()

    now = timezone.now()
    deadline = enrolment.enrolled_at + timedelta(days=7)
    remaining_seconds = max(0, int((deadline - now).total_seconds()))
    remaining_display = _format_remaining_refund_time(remaining_seconds)

    total_mods = enrolment.total_modules_count
    progress_pct = enrolment.completion_percentage
    passed_in_window = enrolment.completions.filter(
        module__is_published=True,
        passed=True,
        completed_at__isnull=False,
        completed_at__lte=deadline,
    ).count()
    progress_within_window_pct = round((passed_in_window / total_mods) * 100) if total_mods else 0

    if existing_refund is not None:
        if existing_refund.status == CourseRefundStatus.REFUNDED:
            status_label = "Refund Completed"
            status_key = "refunded"
        else:
            status_label = "Refund Already Requested"
            status_key = "already_requested"
        eligible = False
    elif not enrolment.course.is_paid:
        status_label = "Not Eligible – Free Course"
        status_key = "free"
        eligible = False
    elif not payment_verified:
        status_label = "Not Eligible – Successful Payment Required"
        status_key = "no_payment"
        eligible = False
    elif now > deadline:
        status_label = "Not Eligible – 7-day refund period expired"
        status_key = "expired"
        eligible = False
    elif progress_within_window_pct < 20:
        status_label = "Not Eligible – Minimum 20% progress not completed"
        status_key = "progress_low"
        eligible = False
    else:
        status_label = "Eligible for Refund"
        status_key = "eligible"
        eligible = True

    return {
        "is_paid_course": enrolment.course.is_paid,
        "payment": payment,
        "payment_verified": payment_verified,
        "payment_amount": payment.amount if payment else Decimal("0.00"),
        "existing_refund": existing_refund,
        "eligible": eligible,
        "can_request": eligible,
        "status_label": status_label,
        "status_key": status_key,
        "progress_pct": progress_pct,
        "progress_within_window_pct": progress_within_window_pct,
        "deadline": deadline,
        "remaining_seconds": remaining_seconds,
        "remaining_display": remaining_display,
    }


def _log_refund_audit(refund_request, action, previous_status="", new_status="", actor=None, details=""):
    """Append an immutable audit log entry for a refund lifecycle event."""
    return CourseRefundAuditLog.objects.create(
        refund_request=refund_request,
        action=action,
        previous_status=previous_status,
        new_status=new_status,
        actor=actor if (actor is not None and getattr(actor, "is_authenticated", False)) else None,
        details=details,
    )


def _notify_student_refund_result(refund_request):
    """Send an in-app targeted Notification to the student when refund status updates."""
    course = refund_request.course
    if refund_request.status == CourseRefundStatus.REFUNDED:
        title = f"Refund Completed · {course.code} ({refund_request.refund_id})"
        mode_note = " (Simulated Demo Refund — no real money transferred)" if refund_request.is_simulated else ""
        msg = (
            f"Your 7-day refund of ₹{refund_request.amount} for {course.title} has been confirmed{mode_note}. "
            f"Gateway Ref: {refund_request.gateway_refund_id}. Original payment method: "
            f"{refund_request.payment.get_payment_method_display()} ({refund_request.payment.transaction_id}). "
            f"Course access has now been revoked while preserving your records."
        )
    elif refund_request.status == CourseRefundStatus.FAILED:
        title = f"Refund Failed · {course.code} ({refund_request.refund_id})"
        msg = (
            f"Your refund request ({refund_request.refund_id}) for {course.title} could not be completed by the "
            f"payment gateway ({refund_request.gateway_response_message}). Your course access remains active for retry or admin review."
        )
    else:
        title = f"Refund Pending Confirmation · {course.code} ({refund_request.refund_id})"
        msg = (
            f"Your refund request ({refund_request.refund_id}) for ₹{refund_request.amount} is awaiting gateway "
            f"confirmation (Gateway Ref: {refund_request.gateway_refund_id}). Course access remains active until confirmed."
        )

    Notification.objects.create(
        title=title[:200],
        message=msg,
        category=NotificationCategory.COLLEGE,
        audience=NotificationAudience.STUDENTS,
        target_user=refund_request.student.user,
        created_by=None,
        is_published=True,
    )


@transaction.atomic
def apply_gateway_refund_result(refund_request, gw_result, actor=None, source="GATEWAY"):
    """Apply a verified gateway response to CourseRefundRequest, audit log, and course access.

    - Only marks REFUNDED and revokes enrolment access when gateway confirms ``processed``.
    - Keeps enrolment access active if status is ``pending`` or ``failed``.
    - Never deletes payment or historical progress records.
    """
    prev_status = refund_request.status
    refund_request.gateway_provider = gw_result.provider
    if gw_result.gateway_refund_id:
        refund_request.gateway_refund_id = gw_result.gateway_refund_id
    refund_request.is_simulated = gw_result.is_simulated
    refund_request.gateway_response_message = (gw_result.message or "")[:255]
    refund_request.gateway_payload_json = json.dumps(gw_result.raw_payload or {})

    if gw_result.gateway_status == "processed":
        refund_request.status = CourseRefundStatus.REFUNDED
        if refund_request.processed_at is None:
            refund_request.processed_at = timezone.now()
        refund_request.save()
        _log_refund_audit(
            refund_request,
            f"{source}_CONFIRMED",
            previous_status=prev_status,
            new_status=CourseRefundStatus.REFUNDED,
            actor=actor,
            details=gw_result.message,
        )
        enr = refund_request.enrolment
        if enr.is_active:
            enr.is_active = False
            enr.revoked_at = timezone.now()
            enr.revoked_reason = f"7-day refund confirmed ({refund_request.refund_id})"
            enr.save(update_fields=["is_active", "revoked_at", "revoked_reason"])
            _log_refund_audit(
                refund_request,
                "ACCESS_REVOKED",
                previous_status=CourseRefundStatus.REFUNDED,
                new_status=CourseRefundStatus.REFUNDED,
                actor=actor,
                details=(
                    f"Revoked access to {enr.course.code} for {enr.student.usn}; "
                    f"historical progress ({enr.completion_percentage}%) and payment {refund_request.payment.transaction_id} retained."
                ),
            )
    elif gw_result.gateway_status == "pending":
        refund_request.status = CourseRefundStatus.PROCESSING
        refund_request.save()
        _log_refund_audit(
            refund_request,
            f"{source}_PENDING",
            previous_status=prev_status,
            new_status=CourseRefundStatus.PROCESSING,
            actor=actor,
            details=gw_result.message,
        )
    else:
        refund_request.status = CourseRefundStatus.FAILED
        refund_request.save()
        _log_refund_audit(
            refund_request,
            f"{source}_FAILED",
            previous_status=prev_status,
            new_status=CourseRefundStatus.FAILED,
            actor=actor,
            details=gw_result.message,
        )

    _notify_student_refund_result(refund_request)
    return refund_request


@transaction.atomic
def submit_course_refund_request(enrolment, reason="", actor=None, simulate_outcome="processed"):
    """Validate eligibility on backend, create single CourseRefundRequest, and invoke gateway."""
    eligibility = evaluate_refund_eligibility(enrolment)
    if eligibility["existing_refund"] is not None:
        raise RefundValidationError("A refund request has already been submitted for this course enrolment.")
    if not eligibility["eligible"]:
        raise RefundValidationError(eligibility["status_label"])

    payment = eligibility["payment"]
    gateway = get_refund_gateway()
    refund_id = f"CFRFND-{uuid.uuid4().hex[:10].upper()}"

    try:
        refund_request = CourseRefundRequest.objects.create(
            enrolment=enrolment,
            student=enrolment.student,
            course=enrolment.course,
            payment=payment,
            refund_id=refund_id,
            gateway_provider=gateway.name,
            is_simulated=gateway.is_simulated,
            amount=payment.amount,
            progress_at_request=eligibility["progress_pct"],
            reason=(reason or "").strip(),
            status=CourseRefundStatus.PENDING,
        )
    except IntegrityError as exc:
        raise RefundValidationError("Duplicate refund request prevented for this enrolment.") from exc

    _log_refund_audit(
        refund_request,
        "REQUEST_CREATED",
        previous_status="",
        new_status=CourseRefundStatus.PENDING,
        actor=actor,
        details=(
            f"Refund requested at {eligibility['progress_pct']}% progress for payment "
            f"{payment.transaction_id} ({payment.get_payment_method_display()})."
        ),
    )

    outcome = simulate_outcome if gateway.is_simulated else "processed"
    gw_result = gateway.initiate_refund(payment, refund_request, simulate_outcome=outcome)
    return apply_gateway_refund_result(refund_request, gw_result, actor=actor, source="GATEWAY")


@transaction.atomic
def retry_or_sync_refund(refund_request, actor=None, simulate_outcome="processed"):
    """Retry a FAILED refund or sync a PENDING/PROCESSING refund with the configured gateway.

    Never allows marking a real refund as REFUNDED without a verified gateway response.
    """
    if refund_request.status == CourseRefundStatus.REFUNDED:
        raise RefundValidationError("This refund has already been completed.")

    gateway = get_refund_gateway(refund_request.gateway_provider)
    prev_status = refund_request.status

    if refund_request.status in {CourseRefundStatus.PENDING, CourseRefundStatus.PROCESSING} and refund_request.gateway_refund_id:
        _log_refund_audit(
            refund_request,
            "STATUS_SYNC_REQUESTED",
            previous_status=prev_status,
            new_status=prev_status,
            actor=actor,
            details=f"Queried {gateway.name} status for {refund_request.gateway_refund_id}.",
        )
        gw_result = gateway.fetch_refund_status(refund_request.gateway_refund_id)
        return apply_gateway_refund_result(refund_request, gw_result, actor=actor, source="GATEWAY_SYNC")

    _log_refund_audit(
        refund_request,
        "RETRY_INITIATED",
        previous_status=prev_status,
        new_status=prev_status,
        actor=actor,
        details=f"Authorised retry initiated via {gateway.name}.",
    )
    outcome = simulate_outcome if gateway.is_simulated else "processed"
    gw_result = gateway.initiate_refund(refund_request.payment, refund_request, simulate_outcome=outcome)
    return apply_gateway_refund_result(refund_request, gw_result, actor=actor, source="RETRY_GATEWAY")
