import io
import os
from pathlib import Path
from unittest.mock import patch

import xlwt

import intake
import tracker
import worker

with patch.dict(os.environ, TV_SCAN_ENGINE="defender", TV_LOCAL_MODEL=""):
    x = xlwt.Workbook()
    sheet = x.add_sheet("Profile")
    target = io.BytesIO()
    for i, (label, v) in enumerate(
        [
            ("Name", "Example Fixture"),
            ("Email", "fixture@example.org"),
            ("Skills", "Java, Spring Boot"),
        ]
    ):
        sheet.write(i, 0, label)
        sheet.write(i, 1, v)
    x.save(target)
    for ext, raw in [
        ("doc", Path(".local/synthetic-legacy.doc").read_bytes()),
        ("xls", target.getvalue()),
        ("xlsx", tracker.dump(tracker.read(target.getvalue()))),
    ]:
        intake.scan(raw)
        result = worker.isolated("synthetic." + ext, raw)
        assert any(
            f["value"] == "fixture@example.org" and f["field"] == "email"
            for f in result["fields"]
        )
        print(ext, "scanned and parsed")
