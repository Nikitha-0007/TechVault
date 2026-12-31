"""Optional OCR for scanned PDFs and image resumes using a local Tesseract binary.

OCR is never required: when no engine exists the caller reports "needs OCR" and the file stays retryable.
"""

import io
import os
import shutil
import subprocess

MAX_PAGES = 8
WINDOWS_DEFAULT = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def engine():
    if os.getenv("TV_OCR", "auto").lower() == "off":
        return None
    explicit = os.getenv("TV_TESSERACT_PATH")
    for candidate in (explicit, shutil.which("tesseract"), WINDOWS_DEFAULT if os.name == "nt" else None):
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def status():
    path = engine()
    if not path:
        return dict(status="unavailable", detail="Tesseract not found; scanned resumes are held for retry")
    try:
        out = subprocess.run([path, "--version"], capture_output=True, timeout=10, text=True)
        return dict(status="ready", engine=(out.stdout or out.stderr).splitlines()[0][:80])
    except Exception:
        return dict(status="unavailable", detail="Tesseract failed to start")


def recognise(image_bytes, timeout=90):
    path = engine()
    if not path:
        raise FileNotFoundError("no OCR engine")
    run = subprocess.run([path, "stdin", "stdout", "-l", os.getenv("TV_OCR_LANG", "eng"), "--psm", "3"],
                         input=image_bytes, capture_output=True, timeout=timeout)
    if run.returncode:
        raise ValueError("OCR failed")
    return run.stdout.decode("utf-8", "replace")


def image_text(data):
    """OCR a PNG/JPEG/TIFF resume. Raises FileNotFoundError when no engine exists."""
    return recognise(data)


def pdf_text(data):
    """OCR the embedded page images of a scanned PDF (no rasteriser needed for typical scans)."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    parts = []
    for page in list(reader.pages)[:MAX_PAGES]:
        for image in page.images:
            parts.append(recognise(image.data))
    return "\n".join(parts)
