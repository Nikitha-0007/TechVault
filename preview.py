"""Safe text-only previews use the stored extraction, never the active document."""

import io
import textwrap

from reportlab.pdfgen.canvas import Canvas


def render(text, version):
    target = io.BytesIO()
    pdf = Canvas(target, pagesize=(595, 842), pageCompression=1)
    pdf.setTitle("TechVault resume preview")

    def page():
        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawString(
            38, 803, f"TechVault    /    Extracted text    /    Version {version}"
        )
        pdf.setFont("Helvetica", 9)
        pdf.drawString(
            38,
            784,
            "First 12,000 characters. Original formatting and unsupported characters may be omitted.",
        )
        pdf.setFont("Courier", 9)
        return 755

    y = page()
    for raw in text[:12000].splitlines():
        safe = (
            "".join(ch if ch.isprintable() else " " for ch in raw)
            .encode("cp1252", "replace")
            .decode("cp1252")
        )
        for line in textwrap.wrap(safe, 94) or [""]:
            if y < 42:
                pdf.showPage()
                y = page()
            pdf.drawString(38, y, line)
            y -= 13
    pdf.save()
    return target.getvalue()
