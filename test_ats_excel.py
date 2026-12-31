import io
import threading
import unittest
from unittest.mock import patch

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.table import Table

import ats_testkit as kit
import config
import excel_master as xm
import intake


def rows_of(raw, sheet=None, min_row=1):
    wb = load_workbook(io.BytesIO(raw), data_only=False)
    ws = wb[sheet] if sheet else wb.active
    return [[c.value for c in r] for r in ws.iter_rows(min_row=min_row)]


class MasterWorkbook(kit.AtsCase):
    def setUp(self):
        self.admin = self.session("Admin")
        self.rec = self.session("Recruiter")
        self.seed_people(self.rec)
        patcher = patch.object(intake, "scan", lambda raw: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(config, "flag", lambda name, default=False: False if name == "TV_EXCEL_AUTOSYNC" else default)
        patcher.start()
        self.addCleanup(patcher.stop)

    def synthetic(self):
        r = self.admin.post("/v1/ats/excel/master/synthetic")
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def download(self):
        r = self.rec.get("/v1/ats/excel/download")
        self.assertEqual(r.status_code, 200)
        return r.content

    def test_synthetic_append_dedupe_and_preservation(self):
        info = self.synthetic()
        self.assertTrue(info["synthetic"])
        self.assertEqual(info["mapping"]["Email"], "email")
        self.assertEqual(self.rec.post("/v1/ats/excel/master/synthetic").status_code, 403)
        self.assertEqual(self.session("Management").post("/v1/ats/excel/sync").status_code, 403)
        first = self.rec.post("/v1/ats/excel/sync").json()
        n = first["appended"]
        self.assertEqual((first["failed"], n >= 6), (0, True))
        rows = rows_of(self.download())
        self.assertEqual(rows[0][0].split(".")[0], "SYNTHETIC TEST WORKBOOK")  # original structure untouched
        self.assertEqual(rows[2][1], "Sample Existing Person")  # existing record preserved
        names = {r[1] for r in rows[3:]}
        self.assertIn("Asha Verma", names)
        asha = next(r for r in rows if r[1] == "Asha Verma")
        self.assertEqual(asha[2], "asha.verma@example.org")
        self.assertIn("Python", asha[7])
        self.assertEqual(asha[6], 6)
        self.assertEqual(self.rec.post("/v1/ats/excel/sync").json()["appended"], 0)  # idempotent
        self.assertEqual(len(rows) - 3, n)
        status = self.rec.get("/v1/ats/excel").json()
        self.assertEqual((status["counts"]["synced"], status["counts"]["failed"]), (n, 0))
        # a candidate whose email already exists in the workbook is a duplicate, never a second row
        self.add_candidate(self.rec, "Duplicate Person", {"title": "QA"}, email="sample.existing@example.org")
        out = self.rec.post("/v1/ats/excel/sync").json()
        self.assertEqual((out["appended"], out["duplicates"]), (0, 1))
        self.assertEqual(len(rows_of(self.download())), len(rows))
        self.assertGreaterEqual(len(self.admin.get("/v1/ats/excel/versions").json()), 2)

    def test_formula_text_is_not_executed(self):
        self.synthetic()
        self.add_candidate(self.rec, "=HYPERLINK(\"http://bad\")", {"title": "Tester"}, email="inject@example.org")
        self.rec.post("/v1/ats/excel/sync")
        wb = load_workbook(io.BytesIO(self.download()))
        cell = next(c for row in wb.active.iter_rows() for c in row if isinstance(c.value, str) and "HYPERLINK" in c.value)
        self.assertEqual(cell.data_type, "s")

    def test_custom_workbook_table_formula_and_xls(self):
        wb = Workbook()
        ws = wb.active
        ws.title = "Leads"
        ws.append(["S.No", "RName", "Contact", "Email", "Designation", "Skills", "Exp", "Remarks"])
        ws.append(["=ROW()-1", "Old Person", "9811122233", "old@example.org", "Dev", "Java", 2, "keep me"])
        ws.add_table(Table(displayName="Leads", ref="A1:H2"))
        buf = io.BytesIO()
        wb.save(buf)
        r = self.admin.post("/v1/ats/excel/master?name=leads.xlsx", content=buf.getvalue())
        self.assertEqual(r.status_code, 201, r.text)
        mp = r.json()["mapping"]
        self.assertEqual((mp["RName"], mp["Contact"], mp["Exp"], mp["S.No"], mp["Remarks"]), ("name", "phone", "total_experience", None, None))
        bad = dict(mp, Skills="nonsense")
        self.assertEqual(self.admin.put("/v1/ats/excel/mapping", json=dict(mapping=bad)).status_code, 422)
        noid = {k: (v if v not in ("email", "phone") else None) for k, v in mp.items()}
        self.assertEqual(self.admin.put("/v1/ats/excel/mapping", json=dict(mapping=noid)).status_code, 422)
        twice = dict(mp, Remarks="name")
        self.assertEqual(self.admin.put("/v1/ats/excel/mapping", json=dict(mapping=twice)).status_code, 422)
        self.assertEqual(self.admin.put("/v1/ats/excel/mapping", json=dict(mapping=dict(mp, Remarks="source"))).status_code, 200)
        out = self.rec.post("/v1/ats/excel/sync").json()
        self.assertEqual(out["failed"], 0)
        wb2 = load_workbook(io.BytesIO(self.download()))
        ws2 = wb2["Leads"]
        self.assertEqual(ws2["H2"].value, "keep me")
        self.assertEqual(ws2["A3"].value, "=ROW()-1")  # formula in an unmapped column carried to the new row
        self.assertEqual(ws2["H3"].value, "Synthetic")
        self.assertTrue(ws2.tables["Leads"].ref.endswith(str(ws2.max_row)))
        self.assertEqual(ws2.max_row, 2 + out["appended"])
        # legacy .xls masters are converted once; values survive
        import xlwt

        x = xlwt.Workbook()
        s = x.add_sheet("Master")
        for i, v in enumerate(["Name", "Email", "Mobile", "Skills"]):
            s.write(0, i, v)
        for i, v in enumerate(["Legacy Person", "legacy@example.org", "9000011111", "COBOL"]):
            s.write(1, i, v)
        b = io.BytesIO()
        x.save(b)
        r = self.admin.post("/v1/ats/excel/master?name=old.xls", content=b.getvalue())
        self.assertEqual(r.status_code, 201, r.text)
        self.assertTrue(r.json()["converted_from_xls"])
        self.rec.post("/v1/ats/excel/sync")
        rows = rows_of(self.download())
        self.assertEqual(rows[1][0], "Legacy Person")
        self.assertGreater(len(rows), 5)
        # unsafe uploads
        self.assertEqual(self.admin.post("/v1/ats/excel/master", content=b"not a workbook at all" * 20).status_code, 422)
        self.assertEqual(self.rec.post("/v1/ats/excel/master", content=buf.getvalue()).status_code, 403)

    def test_external_edit_is_preserved_and_versions_restore(self):
        self.synthetic()
        self.rec.post("/v1/ats/excel/sync")
        d = xm.org_dir("first") / "master.xlsx"
        wb = load_workbook(d)
        ws = wb.active
        ws.append(["MANUAL", "Hand Typed", "hand@example.org", "9777700000"])
        wb.save(d)
        self.assertTrue(self.rec.get("/v1/ats/excel").json()["externally_modified"])
        self.add_candidate(self.rec, "After Edit", {"title": "Dev"}, email="after.edit@example.org")
        self.assertEqual(self.rec.post("/v1/ats/excel/sync").json()["appended"], 1)
        names = {r[1] for r in rows_of(self.download())}
        self.assertTrue({"Hand Typed", "After Edit", "Sample Existing Person"} <= names)
        versions = self.admin.get("/v1/ats/excel/versions").json()
        self.assertTrue(any(v["reason"] == "external edit detected" for v in versions))
        oldest = versions[-1]["version"]
        self.assertEqual(self.admin.post(f"/v1/ats/excel/restore/{oldest}").status_code, 200)
        self.assertNotIn("Hand Typed", {r[1] for r in rows_of(self.download())})
        self.assertEqual(self.admin.post("/v1/ats/excel/restore/9999").status_code, 404)

    def test_failure_is_recorded_and_retried(self):
        self.synthetic()
        self.add_candidate(self.rec, "Retry Person", {"title": "Dev"}, email="retry@example.org")
        with patch.object(xm, "atomic_write", side_effect=PermissionError("locked")):
            out = self.rec.post("/v1/ats/excel/sync").json()
        self.assertGreater(out["failed"], 0)
        self.assertIn("open in another program", out["error"])
        self.assertEqual(self.rec.get("/v1/ats/excel").json()["counts"]["failed"], out["failed"])
        before = rows_of(self.download())
        self.assertEqual(len(before), 3)  # nothing half-written
        ok = self.rec.post("/v1/ats/excel/sync").json()
        self.assertEqual((ok["failed"], ok["appended"] > 0), (0, True))

    def test_concurrent_syncs_never_duplicate_or_overwrite(self):
        self.synthetic()
        for i in range(12):
            self.add_candidate(self.rec, f"Parallel Person {i}", {"title": "Dev", "primary_skills": "Python"}, email=f"parallel{i}@example.org")
        results, errors = [], []

        clients = [self.session("Recruiter") for _ in range(4)]

        def go(client):
            try:
                results.append(client.post("/v1/ats/excel/sync").json())
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=go, args=(cl,)) for cl in clients]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        rows = rows_of(self.download())
        emails = [r[2] for r in rows[3:]]
        self.assertEqual(len(emails), len(set(emails)))
        self.assertEqual(sum(1 for e in emails if e and e.startswith("parallel")), 12)
        self.assertEqual(rows[2][1], "Sample Existing Person")
        self.assertEqual(self.rec.get("/v1/ats/excel").json()["counts"]["failed"], 0)

    def test_bulk_100_candidates(self):
        self.synthetic()
        for i in range(100):
            self.add_candidate(self.rec, f"Bulk Person {i:03}", {"title": "Engineer", "primary_skills": "Python, SQL", "total_experience": f"{i % 10} years"},
                               email=f"bulk{i:03}@example.org")
        out = self.rec.post("/v1/ats/excel/sync").json()
        self.assertEqual(out["failed"], 0)
        rows = rows_of(self.download())
        self.assertEqual(sum(1 for r in rows if r[1] and r[1].startswith("Bulk Person")), 100)
        self.assertEqual(self.rec.post("/v1/ats/excel/sync").json()["appended"], 0)


if __name__ == "__main__":
    unittest.main()


def _append_worker(path, lock, tag, count):
    """Runs in a separate process: read-modify-write under the shared lock, like a sync would."""
    for i in range(count):
        with xm.exclusive(lock, timeout=60):
            wb = load_workbook(path)
            wb.active.append([f"{tag}-{i}"])
            xm.atomic_write(path, _bytes(wb))


def _bytes(wb):
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class CrossProcessLock(unittest.TestCase):
    def test_three_processes_lose_no_rows(self):
        import multiprocessing
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            path, lock = Path(tmp) / "book.xlsx", Path(tmp) / "book.lock"
            wb = Workbook()
            wb.active.append(["header"])
            path.write_bytes(_bytes(wb))
            ctx = multiprocessing.get_context("spawn")
            procs = [ctx.Process(target=_append_worker, args=(str(path), str(lock), t, 8)) for t in "abc"]
            [p.start() for p in procs]
            [p.join(120) for p in procs]
            self.assertTrue(all(p.exitcode == 0 for p in procs))
            values = [r[0] for r in load_workbook(path).active.iter_rows(values_only=True)]
            self.assertEqual(len(values), 1 + 24)
            self.assertEqual(len(set(values)), 25)
