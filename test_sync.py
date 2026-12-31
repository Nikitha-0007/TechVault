"""Round trips for the eleven workbook rule groups."""

import unittest

from openpyxl.styles import Font

import tracker


class Sync(unittest.TestCase):
    def plan(self, old, new, choices=None, direction="sync"):
        wb = tracker.Workbook()
        sheet = wb.active
        sheet.append([*old, "Manual", "Formula"])
        sheet.append([*old.values(), 0, "=1+1"])
        sheet["A2"].font = Font(bold=True)
        raw = tracker.dump(wb)
        config = tracker.inspect(raw)["sheets"][0]
        acts, out = tracker.plan(
            raw,
            [dict(id="record", **new)],
            sheet.title,
            1,
            config["mapping"],
            direction,
            choices,
        )
        if direction == "import":
            return acts, None
        target = tracker.read(out).active
        self.assertTrue(target["A2"].font.bold)
        row = list(target.values)[1]
        self.assertEqual(row[-2:], (0, "=1+1"))
        return acts, dict(zip(old, row))

    def test_sync(self):
        old = {
            "First Name": "Sam",
            "Last Name": None,
            "Email": "test@example.org",
            "Phone": "2025550199",
            "Alternate phone": None,
            "Skills": "Python",
            "Tech Stack": "Data",
            "ATS score": 1,
            "Resume file": "before.doc",
            "Upload date": "2020-01-01",
        }
        new = dict(
            name="Sam Example",
            email=old["Email"],
            phone="2025550100",
            skills="python, SQL",
            stack="DATA, Cloud",
            score=87,
            resume_file="after.docx",
            upload_date="2026-01-01",
        )
        actions, row = self.plan(old, new)
        self.assertEqual(actions[0]["status"], "update")
        self.assertEqual(
            list(row.values()),
            [
                "Sam",
                "Example",
                old["Email"],
                old["Phone"],
                new["phone"],
                "Python, SQL",
                "Data, Cloud",
                "87",
                "after.docx",
                "2026-01-01",
            ],
        )
        actions, again = self.plan(row, new)
        self.assertEqual(again, row)
        self.assertEqual(actions[0]["status"], "unchanged")

    def test_match(self):
        old = {
            "Name": "Example Person",
            "Email": "old@example.org",
            "Alternate email": None,
            "Phone": "2025550199",
        }
        new = dict(name=old["Name"], email="new@example.org", phone=old["Phone"])
        actions, row = self.plan(old, new)
        self.assertEqual(actions[0]["status"], "conflict")
        self.assertEqual(row, old)
        for primary in [None, old["Email"]]:
            actions, row = self.plan(
                dict(old, Email=primary), new, {"2:match_email": "replace"}
            )
            self.assertEqual(row["Email"], primary or new["email"])
            self.assertEqual(row["Alternate email"], new["email"] if primary else None)
            self.assertEqual(self.plan(row, new)[0][0]["status"], "unchanged")
        _, row = self.plan(
            dict(old, Phone="2025550123"), new, {"2:match_email": "replace"}
        )
        self.assertIsNone(row["Alternate email"])

    def test_protected(self):
        base = dict(name="Existing Example", email="demo@example.org")
        for field, initial, proposed in [
            ("degree", "BA", "MA"),
            ("institution", "Old", "New"),
            ("graduation_year", "2002", "2010"),
            ("linkedin", "linkedin.com/old", "linkedin.com/new"),
            ("github", "github.com/old", "github.com/new"),
        ]:
            with self.subTest(field=field):
                actions, row = self.plan(
                    dict(base, **{field: initial}),
                    dict(base, **{field: proposed}),
                    {"2:" + field: "replace"},
                )
                self.assertEqual(actions[0]["status"], "conflict")
                self.assertEqual(row[field], initial)
                _, row = self.plan(
                    dict(base, **{field: None}), dict(base, **{field: proposed})
                )
                self.assertEqual(row[field], proposed)

    def test_manual(self):
        base = dict(name="Existing Example", email="demo@example.org")
        for field in "location preferred_location total_experience relevant_experience company title current_ctc expected_ctc notice_period".split():
            with self.subTest(field=field):
                old = dict(base, **{field: "Manual"})
                new = dict(base, **{field: "Updated"})
                actions, row = self.plan(old, new)
                self.assertEqual(actions[0]["status"], "conflict")
                self.assertEqual(row, old)
                _, row = self.plan(old, new, {"2:" + field: "replace"})
                self.assertEqual(row, new)


class Tables(unittest.TestCase):
    def fixture(self):
        from openpyxl.worksheet.table import Table, TableStyleInfo

        w = tracker.Workbook()
        sheet = w.active
        sheet.append(["Name", "Email", "Score", "Manual", "Formula"])
        sheet.append(["First Example", "first@example.org", 55, "retain", "=C2+1"])
        sheet.freeze_panes = "B2"
        sheet.column_dimensions["D"].width = 37
        sheet["C2"].number_format = "0.00"
        table = Table(displayName="Candidates", ref="A1:E2")
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium9", showRowStripes=True
        )
        sheet.add_table(table)
        return w

    def test_table_sync(self):
        raw = tracker.dump(self.fixture())
        config = tracker.inspect(raw)["sheets"][0]
        rows = [
            dict(id="1", name="First Example", email="first@example.org", score=65),
            dict(id="2", name="Second Person", email="two@example.org", score=50),
        ]

        def run(blob):
            return tracker.plan(
                blob, rows, config["sheet"], 1, config["mapping"], "sync"
            )

        actions, out = run(raw)
        self.assertEqual([a["status"] for a in actions], ["update", "append"])
        s = tracker.read(out).active
        table = s.tables["Candidates"]
        self.assertEqual((table.ref, table.autoFilter.ref), ("A1:E3", "A1:E3"))
        self.assertTrue(table.tableStyleInfo.showRowStripes)
        self.assertEqual(s.freeze_panes, "B2")
        self.assertEqual(s.column_dimensions["D"].width, 37)
        self.assertEqual(s["E3"].value, "=C3+1")
        self.assertEqual(s["C3"].number_format, "0.00")
        self.assertEqual(s["D2"].value, "retain")
        self.assertEqual([a["status"] for a in run(out)[0]], ["unchanged", "unchanged"])
        self.assertEqual(tracker.read(raw).active.tables["Candidates"].ref, "A1:E2")

    def test_table_guards(self):
        w = self.fixture()
        w.active["A3"] = "Footer"
        with self.assertRaises(ValueError):
            tracker.plan(
                tracker.dump(w),
                [],
                w.active.title,
                1,
                {"1": "name", "2": "email"},
                "sync",
            )
        w = self.fixture()
        w.active["A2"].hyperlink = "https://example.invalid"
        with self.assertRaises(ValueError):
            tracker.read(tracker.dump(w))
