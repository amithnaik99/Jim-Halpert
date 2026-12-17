"""Payment gateway refund abstraction for CampusFlow.

Supports:
1. ``MockRefundGateway`` (``PAYMENT_PROVIDER=mock``, default for hackathon demos):
   Simulates refund initiation, pending, success, and failure responses locally without
   transferring real money or touching real bank/card/UPI credentials.
2. ``RazorpayRefundGateway`` (``PAYMENT_PROVIDER=razorpay``, production mode):
   Uses Razorpay's official REST Refund API and HMAC-SHA256 webhook verification with
   credentials read strictly from environment variables (never hardcoded).
"""

import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass

from django.conf import settings


class RefundGatewayError(Exception):
    """Base error raised for payment gateway refund configuration/transport issues."""


class RefundGatewayNotConfigured(RefundGatewayError):
    """Raised when a real gateway is selected without required environment credentials."""


@dataclass
class RefundGatewayResult:
    """Normalized gateway response for initiating or verifying a refund."""

    provider: str
    gateway_status: str  # "processed" | "pending" | "failed"
    gateway_refund_id: str
    message: str
    is_simulated: bool
    raw_payload: dict


class BaseRefundGateway:
    name = "base"
    is_simulated = False

    def initiate_refund(self, payment, refund_request, simulate_outcome="processed"):
        raise NotImplementedError

    def fetch_refund_status(self, gateway_refund_id):
        raise NotImplementedError

    def verify_webhook_signature(self, body_bytes, signature):
        raise NotImplementedError


class MockRefundGateway(BaseRefundGateway):
    """Deterministic local refund simulator for demo & test environments.

    IMPORTANT: Strictly simulated for hackathon/academic demonstrations.
    No real money is transferred and no real banking credentials are used.
    """

    name = "mock"
    is_simulated = True

    def initiate_refund(self, payment, refund_request, simulate_outcome="processed"):
        source_payment_id = payment.gateway_payment_id or payment.transaction_id
        outcome = (simulate_outcome or "processed").strip().lower()
        gw_refund_id = refund_request.gateway_refund_id or f"RFND-MOCK-{uuid.uuid4().hex[:10].upper()}"

        if outcome == "failed":
            return RefundGatewayResult(
                provider=self.name,
                gateway_status="failed",
                gateway_refund_id=gw_refund_id,
                message=(
                    f"Simulated gateway refund FAILED for original transaction {source_payment_id} "
                    f"(Demo mode — no real money transferred)."
                ),
                is_simulated=True,
                raw_payload={
                    "simulated": True,
                    "original_payment_id": source_payment_id,
                    "payment_method": payment.payment_method,
                    "refund_id": gw_refund_id,
                    "status": "failed",
                    "error": "Simulated bank/UPI settlement failure",
                },
            )

        if outcome == "pending":
            return RefundGatewayResult(
                provider=self.name,
                gateway_status="pending",
                gateway_refund_id=gw_refund_id,
                message=(
                    f"Simulated gateway refund is PENDING confirmation for {source_payment_id} "
                    f"(Demo mode — awaiting webhook/gateway confirmation)."
                ),
                is_simulated=True,
                raw_payload={
                    "simulated": True,
                    "original_payment_id": source_payment_id,
                    "payment_method": payment.payment_method,
                    "refund_id": gw_refund_id,
                    "status": "pending",
                },
            )

        return RefundGatewayResult(
            provider=self.name,
            gateway_status="processed",
            gateway_refund_id=gw_refund_id,
            message=(
                f"Simulated refund PROCESSED back to original {payment.get_payment_method_display()} "
                f"source ({source_payment_id}). Demo mode — no real money was transferred."
            ),
            is_simulated=True,
            raw_payload={
                "simulated": True,
                "original_payment_id": source_payment_id,
                "payment_method": payment.payment_method,
                "refund_id": gw_refund_id,
                "amount_inr": str(refund_request.amount),
                "status": "processed",
            },
        )

    def fetch_refund_status(self, gateway_refund_id):
        return RefundGatewayResult(
            provider=self.name,
            gateway_status="processed",
            gateway_refund_id=gateway_refund_id,
            message="Simulated gateway confirmed refund processed (Demo mode — no real money transferred).",
            is_simulated=True,
            raw_payload={"simulated": True, "refund_id": gateway_refund_id, "status": "processed"},
        )

    def verify_webhook_signature(self, body_bytes, signature):
        # In mock mode allow local webhook tests when signed with configured secret or mock test token
        secret = (getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "") or "mock-webhook-secret").encode("utf-8")
        expected = hmac.new(secret, body_bytes, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, (signature or "").strip())


class RazorpayRefundGateway(BaseRefundGateway):
    """Production Razorpay Refund API client using standard library HTTP + Basic Auth."""

    name = "razorpay"
    is_simulated = False
    API_BASE = "https://api.razorpay.com/v1"

    def __init__(self):
        self.key_id = (getattr(settings, "RAZORPAY_KEY_ID", "") or "").strip()
        self.key_secret = (getattr(settings, "RAZORPAY_KEY_SECRET", "") or "").strip()
        self.webhook_secret = (getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "") or "").strip()
        if not self.key_id or not self.key_secret:
            raise RefundGatewayNotConfigured(
                "Razorpay credentials are not configured. Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET "
                "in environment variables."
            )

    def _request(self, method, path, payload=None):
        token = base64.b64encode(f"{self.key_id}:{self.key_secret}".encode("utf-8")).decode("ascii")
        url = f"{self.API_BASE}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={
                "Authorization": f"Basic {token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            try:
                err_json = json.loads(err_body)
                desc = err_json.get("error", {}).get("description") or err_body
            except json.JSONDecodeError:
                desc = err_body
            return {"status": "failed", "error": {"description": desc, "http_status": exc.code}}
        except urllib.error.URLError as exc:
            return {"status": "failed", "error": {"description": f"Network error: {exc.reason}"}}

    @staticmethod
    def _normalize_status(rzp_status):
        status = (rzp_status or "").strip().lower()
        if status == "processed":
            return "processed"
        if status in {"pending", "created"}:
            return "pending"
        return "failed"

    def initiate_refund(self, payment, refund_request, simulate_outcome="processed"):
        source_payment_id = payment.gateway_payment_id or payment.transaction_id
        amount_paise = int(round(float(refund_request.amount) * 100))
        payload = {
            "amount": amount_paise,
            "receipt": refund_request.refund_id,
            "notes": {
                "refund_id": refund_request.refund_id,
                "course_code": refund_request.course.code,
                "student_usn": refund_request.student.usn,
            },
        }
        resp = self._request("POST", f"/payments/{source_payment_id}/refund", payload=payload)
        gw_status = self._normalize_status(resp.get("status"))
        gw_refund_id = resp.get("id", "")
        if "error" in resp and gw_status == "failed":
            msg = resp["error"].get("description", "Razorpay refund failed.")
        elif gw_status == "processed":
            msg = f"Razorpay confirmed refund {gw_refund_id} back to original payment source."
        else:
            msg = f"Razorpay refund {gw_refund_id} initiated ({resp.get('status', 'pending')}). Awaiting settlement."

        return RefundGatewayResult(
            provider=self.name,
            gateway_status=gw_status,
            gateway_refund_id=gw_refund_id,
            message=msg,
            is_simulated=False,
            raw_payload=resp,
        )

    def fetch_refund_status(self, gateway_refund_id):
        if not gateway_refund_id:
            raise RefundGatewayError("Gateway refund ID is required to query Razorpay status.")
        resp = self._request("GET", f"/refunds/{gateway_refund_id}")
        gw_status = self._normalize_status(resp.get("status"))
        msg = (
            resp.get("error", {}).get("description")
            if gw_status == "failed" and "error" in resp
            else f"Razorpay status for {gateway_refund_id}: {resp.get('status', gw_status)}"
        )
        return RefundGatewayResult(
            provider=self.name,
            gateway_status=gw_status,
            gateway_refund_id=resp.get("id", gateway_refund_id),
            message=msg,
            is_simulated=False,
            raw_payload=resp,
        )

    def verify_webhook_signature(self, body_bytes, signature):
        if not self.webhook_secret or not signature:
            return False
        expected = hmac.new(
            self.webhook_secret.encode("utf-8"),
            body_bytes,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature.strip())


def get_refund_gateway(provider=None):
    """Return configured refund gateway (mock for demo or razorpay for production)."""
    selected = (provider or getattr(settings, "PAYMENT_PROVIDER", "mock")).strip().lower()
    if selected == "razorpay":
        return RazorpayRefundGateway()
    return MockRefundGateway()
