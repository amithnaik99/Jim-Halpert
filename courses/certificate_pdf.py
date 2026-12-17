"""Lightweight pure-Python PDF generator for CampusFlow Course Completion Certificates."""

from io import BytesIO


def _pdf_escape(text):
    """Escape parentheses and backslashes for PDF literal strings."""
    cleaned = str(text or "").encode("latin-1", errors="replace").decode("latin-1")
    return cleaned.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _approx_text_width(text, font_size, bold=False):
    """Approximate width in PDF points for centering Helvetica/Times text cleanly."""
    factor = 0.54 if bold else 0.48
    return len(str(text)) * font_size * factor


def build_certificate_pdf(
    *,
    college_name,
    student_name,
    usn,
    course_title,
    course_code,
    completion_date_str,
    certificate_id,
):
    """Generate a formal A4-landscape PDF certificate and return raw PDF bytes.

    Uses standard PDF Type 1 built-in fonts and vector borders/signature curves
    with no external binary dependencies.
    """
    width = 841.89
    height = 595.28
    cx = width / 2.0

    cmds = []

    def add_line(x1, y1, x2, y2, lw=1.0, rgb=(0.06, 0.09, 0.16)):
        cmds.append(f"{lw:.2f} w {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} RG {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S")

    def add_rect(x, y, w, h, lw=1.0, rgb=(0.06, 0.09, 0.16), fill_rgb=None):
        if fill_rgb is not None:
            cmds.append(f"{fill_rgb[0]:.3f} {fill_rgb[1]:.3f} {fill_rgb[2]:.3f} rg {x:.2f} {y:.2f} {w:.2f} {h:.2f} re f")
        cmds.append(f"{lw:.2f} w {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} RG {x:.2f} {y:.2f} {w:.2f} {h:.2f} re S")

    def add_text(text, x, y, font="F1", size=12, rgb=(0.06, 0.09, 0.16)):
        esc = _pdf_escape(text)
        cmds.append(f"BT /{font} {size:.1f} Tf {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg 1 0 0 1 {x:.2f} {y:.2f} Tm ({esc}) Tj ET")

    def add_centered(text, y, font="F1", size=12, rgb=(0.06, 0.09, 0.16), bold=False):
        w = _approx_text_width(text, size, bold=bold)
        x = max(54.0, cx - (w / 2.0))
        add_text(text, x, y, font=font, size=size, rgb=rgb)

    # Background & formal academic double border
    add_rect(24, 24, width - 48, height - 48, lw=3.0, rgb=(0.06, 0.09, 0.16), fill_rgb=(0.992, 0.994, 0.998))
    add_rect(34, 34, width - 68, height - 68, lw=1.0, rgb=(0.31, 0.275, 0.898))

    # Top subtle accent bar inside frame
    cmds.append(f"0.310 0.275 0.898 rg 34.00 {height - 46:.2f} {width - 68:.2f} 12.00 re f")

    # Corner accents
    for bx, by, dx, dy in [
        (42, 42, 18, 18),
        (width - 42, 42, -18, 18),
        (42, height - 54, 18, -18),
        (width - 42, height - 54, -18, -18),
    ]:
        add_line(bx, by, bx + dx, by, lw=1.6, rgb=(0.85, 0.65, 0.13))
        add_line(bx, by, bx, by + dy, lw=1.6, rgb=(0.85, 0.65, 0.13))

    # College Header
    add_centered(college_name.upper(), 502, font="F2", size=20, rgb=(0.06, 0.09, 0.16), bold=True)
    add_centered("CampusFlow Academic & Learning Platform", 480, font="F1", size=10, rgb=(0.39, 0.45, 0.55))

    # Heading
    add_centered("CERTIFICATE OF COMPLETION", 426, font="F4", size=28, rgb=(0.31, 0.275, 0.898), bold=True)
    add_line(cx - 170, 412, cx + 170, 412, lw=1.5, rgb=(0.85, 0.65, 0.13))

    # Recipient block
    add_centered("This is to certify that", 374, font="F3", size=13, rgb=(0.28, 0.33, 0.41))
    add_centered(student_name, 334, font="F2", size=24, rgb=(0.06, 0.09, 0.16), bold=True)
    add_centered(f"University Seat Number (USN): {usn}", 308, font="F1", size=12, rgb=(0.28, 0.33, 0.41))

    # Course completion block
    add_centered(
        "has successfully completed all sequential modules and passed all required assessments for",
        270,
        font="F3",
        size=12.5,
        rgb=(0.28, 0.33, 0.41),
    )
    add_centered(course_title, 236, font="F2", size=18, rgb=(0.06, 0.09, 0.16), bold=True)
    add_centered(f"Course Code: {course_code}", 214, font="F1", size=11, rgb=(0.39, 0.45, 0.55))

    # Bottom Left: Actual Completion Date & Unique Certificate ID
    add_text(f"Completion Date: {completion_date_str}", 78, 128, font="F2", size=11, rgb=(0.06, 0.09, 0.16))
    add_text(f"Certificate ID: {certificate_id}", 78, 108, font="F1", size=10.5, rgb=(0.28, 0.33, 0.41))

    # Bottom Right: Decorative Dummy/Fictional Signature + Course Coordinator
    sig_x = width - 270
    sig_y = 148
    cmds.append(
        f"1.60 w 0.120 0.180 0.420 RG "
        f"{sig_x:.2f} {sig_y:.2f} m "
        f"{sig_x + 22:.2f} {sig_y + 28:.2f} {sig_x + 38:.2f} {sig_y - 12:.2f} {sig_x + 58:.2f} {sig_y + 12:.2f} c "
        f"{sig_x + 76:.2f} {sig_y + 26:.2f} {sig_x + 92:.2f} {sig_y - 6:.2f} {sig_x + 114:.2f} {sig_y + 14:.2f} c "
        f"{sig_x + 126:.2f} {sig_y + 20:.2f} {sig_x + 144:.2f} {sig_y + 4:.2f} {sig_x + 165:.2f} {sig_y + 10:.2f} c S"
    )
    add_line(sig_x - 10, 134, sig_x + 185, 134, lw=1.0, rgb=(0.28, 0.33, 0.41))
    add_text("A. Kumar (Dummy Signature)", sig_x + 6, 118, font="F3", size=10.5, rgb=(0.28, 0.33, 0.41))
    add_text("Course Coordinator", sig_x + 32, 102, font="F2", size=11, rgb=(0.06, 0.09, 0.16))

    # Disclaimer footer
    add_centered(
        "Demonstration Certificate with Fictional Signatory — Generated by CampusFlow (Not an Official Institutional Transcript)",
        56,
        font="F1",
        size=8.5,
        rgb=(0.45, 0.50, 0.58),
    )

    content_bytes = "\n".join(cmds).encode("latin-1")

    # Assemble PDF 1.4 objects with exact xref offsets
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            f"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width:.2f} {height:.2f}] "
            f"/Resources << /Font << /F1 4 0 R /F2 5 0 R /F3 6 0 R /F4 7 0 R >> >> "
            f"/Contents 8 0 R >>\nendobj\n"
        ).encode("latin-1"),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        b"6 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique >>\nendobj\n",
        b"7 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Times-Bold >>\nendobj\n",
        (
            f"8 0 obj\n<< /Length {len(content_bytes)} >>\nstream\n".encode("latin-1")
            + content_bytes
            + b"\nendstream\nendobj\n"
        ),
    ]

    buf = BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)

    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("latin-1"))

    buf.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return buf.getvalue()
