import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import check_evidence as evidence
import tracker


class Evidence(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.raw = b"Name: Anonymous Person\nEmail: person@example.org\nSkills: Python"
        (self.directory / "profile.txt").write_bytes(self.raw)
        self.profile = dict(
            file="profile.txt",
            consented=True,
            expected=dict(
                name="Anonymous Person",
                email="person@example.org",
                company=None,
                phone=None,
                skills=["Python"],
            ),
        )
        self.scanner = self.enterContext(patch.object(evidence.intake, "scan"))

    def test_read_only(self):
        raw = tracker.export(
            [dict(name="Anonymous Person", email="person@example.org")],
            ["name", "email"],
        )
        path = self.directory / "original.xlsx"
        path.write_bytes(raw)
        manifest = self.directory / "labels.json"
        manifest.write_text(
            json.dumps(dict(approved=True, tracker=path.name, resumes=[self.profile]))
        )
        report = evidence.inspect_manifest(manifest)
        self.assertEqual(path.read_bytes(), raw)
        self.assertTrue(report["tracker"]["roundtrip"])
        self.assertFalse(report["resumes"]["thresholds_met"])
        self.assertEqual(report["resumes"]["fields"]["email"]["accuracy"], 1)
        self.assertFalse(report["release_signoff"])
        self.assertNotIn("Anonymous Person", json.dumps(report))
        self.assertNotIn("person@example.org", json.dumps(report))
        self.assertEqual(self.scanner.call_count, 2)

    def test_refusal(self):
        for changes in (
            dict(consented=False),
            dict(file="../other.txt"),
            dict(expected={}),
        ):
            with self.assertRaises((ValueError, FileNotFoundError)):
                evidence.corpus(self.directory, [dict(self.profile, **changes)])
        self.scanner.assert_not_called()
        self.scanner.side_effect = OSError()
        with self.assertRaises(OSError):
            evidence.corpus(self.directory, [self.profile])
