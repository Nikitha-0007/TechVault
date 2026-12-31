import csv
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import check_labels as labels


class Labels(unittest.TestCase):
    def test_template(self):
        with Path("docs/resume-labels.csv").open(newline="") as f:
            reader = csv.DictReader(f)
            self.assertEqual(reader.fieldnames, labels.COLUMNS)
            rows = list(reader)
            self.assertEqual(len(rows), 100)
            self.assertFalse(any(row[k] for row in rows for k in reader.fieldnames[1:]))

    def test_consent(self):
        for answer in ("no", "", "yes"):
            raw = (
                ",".join(labels.COLUMNS)
                + "\n1,x.txt,"
                + answer
                + ",Demo,person@example.org,,Company,SQL\n"
            )
            with self.assertRaises(ValueError):
                labels.labels(io.StringIO(raw))

    def test_zip(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        sheet = root / "labels.csv"
        sheet.write_text(
            ",".join(labels.COLUMNS)
            + "\n1,x.txt,yes,Demo Example,demo@example.org,[absent],[absent],Python|SQL\n"
        )
        path = root / "samples.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(
                "x.txt",
                "Name: Demo Example\nEmail: demo@example.org\nSkills: Python, SQL",
            )
        with patch.object(labels.intake, "scan") as scan:
            report = labels.run(sheet, [path])
            self.assertEqual(scan.call_count, 2)
            self.assertFalse(report["at_least_100"])
            self.assertEqual(report["skills"]["micro_f1"], 1)
            self.assertNotIn("demo@example.org", str(report))
            with self.assertRaises(ValueError):
                labels.run(sheet, [path, path])
            with self.assertRaises(ValueError):
                labels.run(sheet, [])
