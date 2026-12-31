import io
import unittest
import zipfile

import preserve
import tracker
from test_preserve import fixture


class Review(unittest.TestCase):
    def setUp(self):
        self.record = dict(
            id="1",
            name="Demo",
            email="demo@example.org",
            skills="Python, SQL",
            current_ctc="15",
            source="New",
        )
        self.options = dict(
            sheet="Leads",
            header=1,
            mapping={"K": "current_ctc", "M": "skills", "H": "source"},
            review_existing=True,
        )
        out = io.BytesIO()
        with (
            zipfile.ZipFile(io.BytesIO(fixture())) as src,
            zipfile.ZipFile(out, "w") as target,
        ):
            for n in src.namelist():
                data = src.read(n)
                if n.endswith("sheet1.xml"):
                    data = (
                        data.replace(
                            b'<c r="K2" s="5"/>', b'<c r="K2" s="5"><v>10</v></c>'
                        )
                        .replace(
                            b'<c r="M2" s="5"/>',
                            b'<c r="M2" s="5" t="inlineStr"><is><t>Java, python</t></is></c>',
                        )
                        .replace(
                            b'<c r="H2" s="5"/>',
                            b'<c r="H2" s="5" t="inlineStr"><is><t>Manual</t></is></c>',
                        )
                    )
                target.writestr(n, data)
        self.raw = out.getvalue()

    def test_explicit_review(self):
        self.assertEqual(
            preserve.plan(
                self.raw, [self.record], dict(self.options, review_existing=False)
            )[1],
            self.raw,
        )
        actions, original = preserve.plan(self.raw, [self.record], self.options)
        self.assertEqual(original, self.raw)
        choices = {d["token"]: "replace" for d in actions[0]["proposals"]}
        self.assertEqual(len(choices), 2)
        opt = dict(self.options, resolutions=choices)
        with self.assertRaises(ValueError):
            preserve.plan(original, [dict(self.record, current_ctc="20")], opt)
        actions, copy = preserve.plan(original, [self.record], opt)
        self.assertEqual(
            actions[0]["values"], dict(current_ctc="15", skills="Java, python, SQL")
        )
        with zipfile.ZipFile(io.BytesIO(copy)) as z:
            xml = z.read("xl/worksheets/sheet1.xml")
            self.assertIn(b'<c r="K2" s="5"><v>15</v></c>', xml)
            self.assertIn(b"<t>Manual</t>", xml)
        a, second = preserve.plan(copy, [self.record], self.options)
        self.assertEqual(second, copy)
        self.assertNotIn("proposals", a[0])

    def test_companion(self):
        old = dict(
            self.record,
            name="Demo Example",
            phone="2025550145",
            skills="SQL",
            company="Old",
            stack="Data",
            score=40,
        )
        raw = tracker.companion([old])
        config = tracker.inspect(raw)["sheets"][0]
        self.assertEqual(
            set(config["mapping"].values()), set(tracker.MAPPED) - {"name"}
        )
        new = dict(
            old,
            phone="2025550134",
            company="New",
            skills="SQL, Python",
            stack="Data, Backend",
            score=75,
            upload_date="2026-12-01",
            resume_file="new.pdf",
            location="City",
            degree="BSc",
            graduation_year="2014",
            institution="College",
            relevant_experience="2",
            preferred_location="Other",
            title="Analyst",
            alternate_email="alt@example.org",
            github="github.com/test",
            linkedin="linkedin.com/in/test",
        )
        rows = [
            new,
            dict(id="2", name="Unrelated Person", email="unrelated@example.org"),
        ]

        def sync(blob, choices=None):
            return tracker.plan(
                blob, rows, config["sheet"], 1, config["mapping"], "sync", choices
            )

        self.assertEqual(sync(raw)[0][0]["status"], "conflict")
        a, out = sync(raw, {"2:company": "replace"})
        sheet = tracker.read(out).active
        self.assertEqual(sheet.max_row, 2)
        self.assertEqual(sheet.freeze_panes, "C2")
        renamed = tracker.read(out)
        renamed.active.title = "Reviewed"
        new_blob = tracker.dump(renamed)
        report = tracker.inspect(new_blob)["sheets"][0]
        self.assertTrue(report["details"])
        _, guarded = tracker.plan(
            new_blob, rows, "Reviewed", 1, report["mapping"], "sync"
        )
        self.assertEqual(tracker.read(guarded).active.max_row, 2)
        with self.assertRaises(ValueError):
            tracker.plan(new_blob, rows, "Reviewed", 1, report["mapping"], "import")
        header, values = list(sheet.values)
        result = dict(zip(header, values))
        self.assertEqual(result["phone"], old["phone"])
        self.assertEqual(result["alternate_phone"], new["phone"])
        self.assertEqual(result["first_name"], "Demo")
        self.assertEqual(result["last_name"], "Example")
        for key in set(new) - {"id", "name", "phone"}:
            self.assertEqual(str(result[key]), str(new[key]), key)
        self.assertEqual(sync(out)[0][0]["status"], "unchanged")
