"""Business logic for sequential module unlocking, strict test grading,
automatic course completion, and 7-day learning milestone evaluation."""

import json
import random
import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import (
    CourseCertificate,
    CourseCompletion,
    LearningMilestone,
    ModuleCompletion,
    ModuleQuestion,
    ModuleTestAttempt,
)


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
    mc, _ = ModuleCompletion.objects.get_or_create(enrolment=enrolment, module=module)
    if not mc.material_completed:
        mc.material_completed = True
        mc.material_completed_at = timezone.now()
        mc.save(update_fields=["material_completed", "material_completed_at"])
    return mc


def start_or_resume_test_attempt(enrolment, module):
    """Return an active unsubmitted attempt or create a new randomized attempt within limits."""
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
