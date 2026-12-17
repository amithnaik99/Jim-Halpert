"""Fee management views: student self-service and administrator tools.

Security notes:
    * Pending fees are always derived through ``FeeRecord.pending_fees`` and are
      recomputed from successful transactions via ``recalculate_paid()``.
    * The mock gateway never trusts a client-supplied "success": the outcome is
      decided server-side from the posted action and only then is the
      transaction marked SUCCESS and the gateway's ``verify`` consulted.
"""

import uuid
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import admin_required, student_required

from .forms import OfflinePaymentForm
from .models import FeeRecord, PaymentMethod, PaymentStatus, PaymentTransaction
from .payment_gateway import GatewayNotConfigured, get_gateway


@student_required
def my_fees(request):
    """Student fee summary, payment history and receipts."""
    student = request.user.student_profile
    fee_record = getattr(student, "fee_record", None)
    transactions = student.transactions.select_related("fee_record")
    return render(
        request,
        "fees/my_fees.html",
        {
            "student": student,
            "fee_record": fee_record,
            "transactions": transactions,
            "methods": PaymentMethod.choices,
        },
    )


@student_required
def initiate(request):
    """Create a pending PaymentTransaction and hand off to the gateway."""
    if request.method != "POST":
        return redirect("fees:my_fees")

    student = request.user.student_profile
    fee_record = getattr(student, "fee_record", None)
    if fee_record is None:
        messages.error(request, "No fee record is set up for your account yet. Please contact the office.")
        return redirect("fees:my_fees")

    try:
        amount = Decimal(request.POST.get("amount", "").strip())
    except (InvalidOperation, AttributeError, TypeError):
        amount = None

    method = request.POST.get("method", "").strip()

    if amount is None or amount <= 0:
        messages.error(request, "Enter a valid payment amount greater than zero.")
        return redirect("fees:my_fees")
    if method not in dict(PaymentMethod.choices):
        messages.error(request, "Select a valid payment method.")
        return redirect("fees:my_fees")

    try:
        gateway = get_gateway()
    except GatewayNotConfigured as exc:
        messages.error(request, str(exc))
        return redirect("fees:my_fees")

    order_id = gateway.create_order(amount, student=student)
    txn = PaymentTransaction.objects.create(
        student=student,
        fee_record=fee_record,
        amount=amount,
        method=method,
        provider=gateway.name,
        status=PaymentStatus.CREATED,
        order_id=order_id,
    )

    if gateway.name == "mock":
        return redirect("fees:mock_gateway", order_id=txn.order_id)

    messages.info(request, "Payment initiated. Please complete it through the configured gateway.")
    return redirect("fees:my_fees")


@student_required
def mock_gateway(request, order_id):
    """Simulated checkout page shown only for the mock provider."""
    if getattr(settings, "PAYMENT_PROVIDER", "mock").lower() != "mock":
        raise Http404("The mock gateway is not enabled.")

    student = request.user.student_profile
    txn = get_object_or_404(PaymentTransaction, order_id=order_id, student=student)
    return render(request, "fees/mock_gateway.html", {"txn": txn})


@student_required
def mock_complete(request, order_id):
    """Decide the outcome server-side and settle the transaction accordingly."""
    if request.method != "POST":
        raise Http404("Mock payment completion requires a POST request.")
    if getattr(settings, "PAYMENT_PROVIDER", "mock").lower() != "mock":
        raise Http404("The mock gateway is not enabled.")

    student = request.user.student_profile
    txn = get_object_or_404(PaymentTransaction, order_id=order_id, student=student)

    if txn.status != PaymentStatus.CREATED:
        messages.error(request, "This payment has already been processed.")
        return redirect("fees:my_fees")

    # The ONLY source of truth for success is the posted action -- never a GET.
    simulated_success = request.POST.get("action") == "success"

    if simulated_success:
        gateway = get_gateway()
        payment_id = f"PAYMOCK-{uuid.uuid4().hex[:14].upper()}"
        if not gateway.verify(payment_id=payment_id, order_id=txn.order_id, amount=txn.amount):
            txn.status = PaymentStatus.FAILED
            txn.failure_reason = "Payment could not be verified."
            txn.completed_at = timezone.now()
            txn.save(update_fields=["status", "failure_reason", "completed_at"])
            messages.error(request, "Payment verification failed. No amount was charged.")
            return redirect("fees:my_fees")

        txn.payment_id = payment_id
        txn.status = PaymentStatus.SUCCESS
        txn.signature_verified = True
        txn.completed_at = timezone.now()
        txn.save(update_fields=["payment_id", "status", "signature_verified", "completed_at"])
        txn.fee_record.recalculate_paid()
        messages.success(request, "Payment successful. Your receipt is ready.")
        return redirect("fees:receipt", pk=txn.pk)

    txn.status = PaymentStatus.FAILED
    txn.failure_reason = "Payment was cancelled at the gateway (simulated failure)."
    txn.completed_at = timezone.now()
    txn.save(update_fields=["status", "failure_reason", "completed_at"])
    messages.error(request, "Payment failed. No amount has been charged.")
    return redirect("fees:my_fees")


@login_required
def receipt(request, pk):
    """Printable receipt, visible only to the owning student or an administrator."""
    txn = get_object_or_404(
        PaymentTransaction.objects.select_related("student", "fee_record"), pk=pk
    )

    user = request.user
    is_admin = user.is_superuser or getattr(user, "role", None) == "admin"
    is_owner = (
        getattr(user, "role", None) == "student"
        and hasattr(user, "student_profile")
        and txn.student_id == user.student_profile.pk
    )
    if not (is_admin or is_owner):
        raise PermissionDenied("You may only view your own payment receipts.")

    if txn.status != PaymentStatus.SUCCESS:
        raise Http404("A receipt is only available for successful payments.")

    return render(request, "fees/receipt.html", {"txn": txn})


@admin_required
def manage(request):
    """Administrator list of fee records and payment transactions."""
    query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()

    fee_records = FeeRecord.objects.select_related("student")
    transactions = PaymentTransaction.objects.select_related("student", "fee_record")

    if query:
        name_filter = Q(student__usn__icontains=query) | Q(student__full_name__icontains=query)
        fee_records = fee_records.filter(name_filter)
        transactions = transactions.filter(name_filter)
    if status_filter in dict(PaymentStatus.choices):
        transactions = transactions.filter(status=status_filter)

    totals = fee_records.aggregate(total=Sum("total_fees"), paid=Sum("paid_fees"))

    return render(
        request,
        "fees/manage.html",
        {
            "fee_records": fee_records,
            "transactions": transactions,
            "query": query,
            "status_filter": status_filter,
            "statuses": PaymentStatus.choices,
            "total_fees": totals["total"] or Decimal("0.00"),
            "total_paid": totals["paid"] or Decimal("0.00"),
        },
    )


@admin_required
def record_offline(request):
    """Record a counter/offline payment and refresh the student's paid total."""
    form = OfflinePaymentForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        student = form.cleaned_data["student"]
        amount = form.cleaned_data["amount"]
        method = form.cleaned_data["method"]
        notes = form.cleaned_data.get("notes", "")

        fee_record, _ = FeeRecord.objects.get_or_create(student=student)
        PaymentTransaction.objects.create(
            student=student,
            fee_record=fee_record,
            amount=amount,
            method=method,
            provider="offline",
            status=PaymentStatus.SUCCESS,
            order_id=f"OFFLINE-{uuid.uuid4().hex[:16].upper()}",
            payment_id=f"OFFLINE-{uuid.uuid4().hex[:10].upper()}",
            signature_verified=True,
            is_offline=True,
            recorded_by=getattr(request.user, "teacher_profile", None),
            notes=notes,
            completed_at=timezone.now(),
        )
        fee_record.recalculate_paid()
        messages.success(request, f"Offline payment of ₹{amount} recorded for {student.usn}.")
        return redirect("fees:manage")

    return render(request, "fees/record_offline.html", {"form": form})
