"""End-to-end document fidelity check using synthetic records and live Defender."""

import io
import json
import os
import secrets
import tempfile
from pathlib import Path
from unittest.mock import patch

import xlwt
from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

import main as m
import tracker
import worker


def samples():
    text = "Example Fixture\nfixture@example.org\nSkills: Java, Spring Boot"
    yield "txt", text.encode()
    pdf = io.BytesIO()
    canvas = Canvas(pdf)
    for i, line in enumerate(text.splitlines()):
        canvas.drawString(70, 710 - 20 * i, line)
    canvas.save()
    yield "pdf", pdf.getvalue()
    doc = Document()
    for line in text.splitlines():
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    yield "docx", buf.getvalue()
    yield "doc", Path(".local/synthetic-legacy.doc").read_bytes()
    book = xlwt.Workbook()
    sheet = book.add_sheet("Profile")
    for i, (k, v) in enumerate(zip(["Name", "Email", "Skills"], text.splitlines())):
        sheet.write(i, 0, k)
        sheet.write(i, 1, v)
    target = io.BytesIO()
    book.save(target)
    yield "xls", target.getvalue()
    yield "xlsx", tracker.dump(tracker.read(target.getvalue()))


def run():
    password = secrets.token_urlsafe()
    user = "owner@example.org"
    m.provision("demo", user, password, "Admin")
    c = TestClient(m.app, base_url="http://127.0.0.1", headers={"x-techvault": "1"})
    with patch.object(m, "deliver") as send:
        assert (
            c.post("/v1/login", json=dict(email=user, password=password)).status_code
            == 200
        )
        assert (
            c.post(
                "/v1/verify", json=dict(email=user, code=send.call_args.args[0])
            ).status_code
            == 200
        )
    key = None
    originals = {}
    report = {}
    for v, (ext, raw) in enumerate(samples(), 1):
        path = "/v1/uploads"
        assert c.post(path + "?name=fixture." + ext, content=raw).status_code == 202
        assert worker.process()
        (entry,) = [x for x in c.get(path).json() if x["status"] == "review"]
        assert "fixture@example.org" in entry["result"]["preview"]
        result = c.post(
            path + "/" + entry["id"] + "/approve",
            json=dict(
                name="Example Fixture", email="fixture@example.org", candidate=key
            ),
        ).json()
        key = result["id"]
        assert result["version"] == v
        url = "/v1/candidates/" + key + "/documents/" + str(v)
        originals[url] = raw
        assert c.get(url).content == raw
        preview = PdfReader(io.BytesIO(c.get(url + "?preview_pdf=true").content))
        assert "fixture@example.org" in preview.pages[0].extract_text()
        report[ext] = dict(version=v, original_equal=True, preview_text=True)
        print(ext, "passed", flush=True)
    for url, raw in originals.items():
        assert c.get(url).content == raw
    assert len(c.get("/v1/candidates/" + key).json()["versions"]) == 6
    Path("docs/document-roundtrip.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(m, "db", Path(tmp) / "demo.db"),
        patch.dict(
            os.environ,
            TV_SCAN_ENGINE="defender",
            TV_LOCAL_MODEL="",
            TV_S3_BUCKET="",
            TV_SMTP_HOST="",
            TECHVAULT_KEY=m.Fernet.generate_key().decode(),
        ),
    ):
        run()
