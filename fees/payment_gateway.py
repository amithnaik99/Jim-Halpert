"""Payment gateway abstraction.

Only a fully-offline ``MockGateway`` is functional here so the app can be
demonstrated without any external service. ``RazorpayGateway`` is a stub that
refuses to operate until ``RAZORPAY_KEY_ID`` is configured; it never makes a
network call in this build.
"""

import uuid

from django.conf import settings


class GatewayError(Exception):
    """Base class for gateway problems."""


class GatewayNotConfigured(GatewayError):
    """Raised when a provider is selected but not usable."""


class BaseGateway:
    name = "base"

    def create_order(self, amount, student=None, **kwargs):
        """Return an order id for the given amount."""
        raise NotImplementedError

    def verify(self, payment_id, order_id, **kwargs):
        """Return True when the payment should be treated as settled."""
        raise NotImplementedError


class MockGateway(BaseGateway):
    """Deterministic, network-free gateway used for demos and tests."""

    name = "mock"

    def create_order(self, amount, student=None, **kwargs):
        return f"MOCK-{uuid.uuid4().hex[:16].upper()}"

    def verify(self, payment_id, order_id, **kwargs):
        # The mock provider trusts the caller's server-side decision.
        return bool(payment_id and order_id)


class RazorpayGateway(BaseGateway):
    """Stub for the real provider. Requires configured keys and the SDK."""

    name = "razorpay"

    def __init__(self):
        if not getattr(settings, "RAZORPAY_KEY_ID", ""):
            raise GatewayNotConfigured(
                "Razorpay is not configured. Set RAZORPAY_KEY_ID (and RAZORPAY_KEY_SECRET) "
                "to enable this provider."
            )

    def create_order(self, amount, student=None, **kwargs):
        raise GatewayNotConfigured(
            "Razorpay order creation is not implemented in this build."
        )

    def verify(self, payment_id, order_id, **kwargs):
        raise GatewayNotConfigured(
            "Razorpay signature verification is not implemented in this build."
        )


def get_gateway(provider=None):
    """Return the gateway instance for the configured (or supplied) provider."""
    provider = (provider or getattr(settings, "PAYMENT_PROVIDER", "mock")).strip().lower()
    if provider == "razorpay":
        return RazorpayGateway()
    return MockGateway()
