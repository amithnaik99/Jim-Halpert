"""QR code generation helpers (offline, no external service required)."""

from io import BytesIO

import qrcode
from django.core.files.base import ContentFile


def build_qr_content(name, token):
    """Return a stable URL-style payload encoded into the QR image."""
    return f"XYZCE-CAMPUS-LOCATION:{token}"


def generate_qr_png(data, box_size=8, border=2):
    """Generate a PNG QR code and return it as Django ``ContentFile``."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=border,
    )
    qr.add_data(data)
    qr.make(fit=True)
    image = qr.make_image(fill_color="#0b2545", back_color="white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    buffer.seek(0)
    return ContentFile(buffer.read(), name="qr.png")


def qr_png_bytes(data, box_size=8, border=2):
    """Return raw PNG bytes for inline streaming responses."""
    return generate_qr_png(data, box_size=box_size, border=border).read()
