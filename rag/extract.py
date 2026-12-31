"""Run only after antivirus clearance, in a short-lived worker subprocess."""

import io
import json
import re
import sys

from defusedxml import ElementTree
from pypdf import PdfReader

import intake

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def docx_text(data: bytes) -> str:
    parts = dict(intake.unpack(data, docx=True))
    if "[Content_Types].xml" not in parts or any(
        p.lower().endswith((".bin", ".exe", ".dll")) for p in parts
    ):
        raise ValueError("Invalid or embedded DOCX content")
    root = ElementTree.fromstring(parts["word/document.xml"])
    lines = []
    for paragraph in root.iter(W + "p"):
        pieces = []
        for item in paragraph.iter():
            if item.tag == W + "t":
                pieces.append(item.text or "")
            elif item.tag in (W + "br", W + "cr", W + "tab"):
                pieces.append("\t" if item.tag == W + "tab" else "\n")
        lines.append("".join(pieces))
    return "\n".join(lines)


def extract(data: bytes, kind: str) -> dict:
    if not 0 < len(data) <= intake.FILE:
        raise ValueError("Invalid size")
    if kind == "pdf" and data.startswith(b"%PDF-"):
        pdf = PdfReader(io.BytesIO(data), strict=True)
        if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 30:
            raise ValueError("Encrypted or oversized PDF")
        pages = [page.extract_text() or "" for page in pdf.pages]
    elif kind == "docx" and data.startswith(b"PK\x03\x04"):
        pages = [docx_text(data)]
    else:
        raise ValueError("File signature mismatch")
    pages = [
        p.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "") for p in pages
    ]
    text = "\n".join(pages)
    if not text.strip() or len(text) > 100_000:
        raise ValueError("Missing or excessive text")
    parsed = intake.parse(text, use_model=False)
    if parsed["instruction_warning"]:
        raise ValueError("Suspicious document requires review")
    fields = {}
    for f in parsed["fields"]:
        fields.setdefault(f["field"], f["value"])
    years = re.fullmatch(
        r"(\d{1,2}(?:\.\d{1,2})?)\s*(?:years?|yrs?)?",
        fields.get("total_experience", "").strip(),
        re.I,
    )
    skills = list(parsed["stack"].get("evidence", {}))
    for k in ("primary_skills", "secondary_skills"):
        skills.extend(
            x.strip() for x in re.split(r"[,;|]", fields.get(k, "")) if x.strip()
        )
    return {
        "pages": pages,
        "parsed": parsed,
        "skills": skills,
        "years": years[1] if years else None,
        "location": fields.get("location"),
        "designation": fields.get("title"),
        "current_company": fields.get("company"),
    }


if __name__ == "__main__":
    result = extract(sys.stdin.buffer.read(intake.FILE + 1), sys.argv[1])
    sys.stdout.buffer.write(json.dumps(result).encode())
