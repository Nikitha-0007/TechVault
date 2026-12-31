import unittest
from unittest.mock import patch

import table_preview
import test_sync
import tracker


class Preview(unittest.TestCase):
    @patch("table_preview.intake.scan")
    def test_preview_links(self, scan):
        w = test_sync.Tables().fixture()
        w.active["A1"] = "RName"
        w.active["A2"].hyperlink = "https://example.invalid"
        raw = tracker.dump(w)
        report = table_preview.preview(raw)
        scan.assert_called_once_with(raw)
        self.assertEqual(report[0]["mapped"][1], "name")
        self.assertNotIn("example", str(report))
        with self.assertRaises(ValueError):
            tracker.read(raw)

    @patch("table_preview.intake.scan", side_effect=ValueError)
    def test_preview_scan(self, scan):
        with self.assertRaises(ValueError):
            table_preview.preview(b"blocked")
        scan.assert_called_once()

