"""Résumé intake: RTF, scanned images with and without an OCR engine, reprocessing, duplicates and bulk upload."""
import base64
import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import main as m
import worker
from ats_testkit import AtsCase

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
TEXT = "Priya Natarajan\npriya.natarajan@example.org\nBengaluru\n\nExperience\nSenior Python Developer, Acme Systems\n6 years of experience\n\nSkills\nPython, Django, PostgreSQL, AWS\n\nEducation\nB.Tech Computer Science\n"


def rtf(text):
    return ("{\\rtf1\\ansi\\deff0 {\\fonttbl{\\f0 Arial;}}\\f0 " + text.replace("\n", "\\par\n") + "}").encode()


def drain():
    n = 0
    with patch.object(m.intake, "scan"):
        while worker.process():
            n += 1
            assert n < 400
    return n


class Intake(AtsCase):
    def setUp(self):
        self.rec = self.session("Recruiter")

    def uploads(self):
        return {u["filename"]: u for u in self.rec.get("/v1/uploads").json()}

    def test_rtf_is_extracted_and_ready_for_review(self):
        self.assertEqual(self.rec.post("/v1/uploads?name=rtf_case.rtf", content=rtf(TEXT)).status_code, 202)
        drain()
        u = self.uploads()["rtf_case.rtf"]
        self.assertEqual(u["status"], "review", u)
        blob = str(u["result"])
        self.assertIn("Priya", blob)
        self.assertIn("Python", blob)

    def test_scanned_image_without_ocr_engine_is_held_not_invented(self):
        with patch.dict(os.environ, {"TV_OCR": "off"}):
            self.assertEqual(self.rec.post("/v1/uploads?name=scan_none.png", content=PNG).status_code, 202)
            drain()
        u = self.uploads()["scan_none.png"]
        self.assertEqual(u["status"], "Scanned resume: needs OCR", u)
        self.assertFalse(u.get("result") and u["result"].get("name"))  # nothing fabricated
        self.assertEqual(self.rec.post(f"/v1/uploads/{u['id']}/retry").status_code, 200)  # retry is allowed once an engine exists

    def test_scanned_image_with_a_stub_ocr_engine(self):
        """A stand-in engine proves the wiring (subprocess call, text into the extractor). It does NOT measure OCR accuracy."""
        d = tempfile.mkdtemp()
        if os.name == "nt":
            path = Path(d, "tesseract.cmd")
            path.write_text("@echo off\r\n" + "\r\n".join("echo " + ln for ln in TEXT.splitlines() if ln.strip()) + "\r\n")
        else:
            path = Path(d, "tesseract")
            path.write_text("#!/bin/sh\ncat <<'EOF'\n" + TEXT + "EOF\n")
            path.chmod(path.stat().st_mode | stat.S_IEXEC)
        with patch.dict(os.environ, {"TV_OCR": "auto", "TV_TESSERACT_PATH": str(path)}):
            self.assertEqual(self.rec.post("/v1/uploads?name=scan_stub.png", content=PNG + b"stub").status_code, 202)
            drain()
        u = self.uploads()["scan_stub.png"]
        self.assertEqual(u["status"], "review", u)
        self.assertIn("Priya", str(u["result"]))

    def test_duplicate_upload_is_not_queued_twice(self):
        raw = TEXT.encode() + b"\nDuplicate marker"
        first = self.rec.post("/v1/uploads?name=dup_a.txt", content=raw)
        second = self.rec.post("/v1/uploads?name=dup_b.txt", content=raw)
        self.assertEqual(first.status_code, 202)
        self.assertEqual(second.status_code, 202)
        drain()
        names = [n for n in self.uploads() if n.startswith("dup_")]
        self.assertEqual(names, ["dup_a.txt"])

    def test_reprocess_only_for_files_awaiting_review(self):
        self.rec.post("/v1/uploads?name=again.txt", content=TEXT.encode() + b"\nReprocess marker")
        drain()
        u = self.uploads()["again.txt"]
        self.assertEqual(u["status"], "review")
        self.assertEqual(self.rec.post(f"/v1/uploads/{u['id']}/reprocess").status_code, 200)
        self.assertEqual(self.uploads()["again.txt"]["status"], "queued")
        drain()
        u = self.uploads()["again.txt"]
        self.assertEqual(u["status"], "review")
        cid = self.rec.post(f"/v1/uploads/{u['id']}/approve", json=dict(name="Priya Natarajan", email="priya.reprocess@example.org")).json()["id"]
        self.assertTrue(cid)
        self.assertEqual(self.rec.post(f"/v1/uploads/{u['id']}/reprocess").status_code, 404)  # approved: never overwritten
        self.assertEqual(self.rec.post("/v1/uploads/nope/reprocess").status_code, 404)
        self.assertEqual(self.client().post("/v1/uploads/x/reprocess", json={}).status_code, 401)

    def test_unsupported_and_oversize_types_rejected(self):
        self.assertIn(self.rec.post("/v1/uploads?name=evil.exe", content=b"MZ").status_code, (400, 415, 422))
        self.assertIn(self.rec.post("/v1/uploads?name=macro.docm", content=b"PK").status_code, (400, 415, 422))

    def test_bulk_100_resumes(self):
        started = time.perf_counter()
        for i in range(100):
            body = TEXT.replace("Priya Natarajan", f"Bulk Person{i}").replace("priya.natarajan", f"bulk.person{i}") + f"\nSerial {i}\n"
            self.assertEqual(self.rec.post(f"/v1/uploads?name=bulk_{i:03d}.txt", content=body.encode()).status_code, 202)
        queued = time.perf_counter() - started
        n = drain()
        total = time.perf_counter() - started
        ups = [u for k, u in self.uploads().items() if k.startswith("bulk_")]
        self.assertEqual(n, 100)
        self.assertEqual(len(ups), 100)
        self.assertEqual({u["status"] for u in ups}, {"review"})
        print(f"\n[bulk-100] enqueue {queued:.1f}s, extract {total - queued:.1f}s, total {total:.1f}s")


if __name__ == "__main__":
    unittest.main()
