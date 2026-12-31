import os
import secrets
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import laptop_audit
import main as m
import worker


class LaptopAudit(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = folder / "audit-backup.db"
        self.enterContext(patch.object(m, "db", folder / "laptop.db"))
        self.enterContext(
            patch.dict(
                os.environ,
                TECHVAULT_KEY=m.Fernet.generate_key().decode(),
                TV_AUDIT_KEY=secrets.token_hex(32),
            )
        )
        m.initialize()
        self.assertEqual(laptop_audit.backup()["events"], 0)
        for n in range(2):
            with m.transaction() as c:
                m.audit(c, None, "fictional.event", str(n))
            self.assertEqual(laptop_audit.backup()["added"], 1)

    def test_repeat_and_live_deletion(self):
        self.assertEqual(laptop_audit.backup(), dict(events=2, added=0))
        self.assertNotIn(b"fictional.event", self.store.read_bytes())
        with m.transaction() as c:
            c.execute("DELETE FROM audit_signatures")
            c.execute("DELETE FROM audit")
        with self.assertRaises(ValueError):
            laptop_audit.backup()
        with closing(sqlite3.connect(self.store)) as db:
            self.assertEqual(len(laptop_audit.read_batches(db)[0]), 2)

    def test_chain_gap(self):
        with closing(sqlite3.connect(self.store)) as db, db:
            db.execute("DELETE FROM batches WHERE seq=1")
        with self.assertRaises(ValueError):
            laptop_audit.backup()

    def test_lost_file(self):
        self.store.rename(self.store.with_suffix(".saved"))
        with self.assertRaisesRegex(ValueError, "missing"):
            laptop_audit.backup()
        self.assertFalse(self.store.exists())

    def test_lost_tail(self):
        with closing(sqlite3.connect(self.store)) as db, db:
            db.execute("DELETE FROM batches WHERE seq=2")
        with self.assertRaisesRegex(ValueError, "truncated"):
            laptop_audit.backup()

    def test_previous_marker_recovery(self):
        with m.transaction() as c:
            token = c.execute("SELECT token FROM laptop_audit_marker").fetchone()[
                "token"
            ]
            m.audit(c, None, "next")
        laptop_audit.backup()
        with m.transaction() as c:
            c.execute("UPDATE laptop_audit_marker SET token=?", (token,))
        self.assertEqual(laptop_audit.backup(), dict(events=3, added=0))

    def test_read_only(self):
        original = self.store.read_bytes()
        with patch.object(m, "transaction", side_effect=AssertionError):
            self.assertEqual(laptop_audit.verify_archive(self.store)["events"], 2)
        self.assertEqual(original, self.store.read_bytes())

    def test_periodic_worker(self):
        with (
            patch.dict(os.environ, TV_LAPTOP_BACKUP="1"),
            patch.object(worker.time, "monotonic", side_effect=[0, 299, 300, 305, 500]),
            patch.object(worker, "process", side_effect=[True, True, StopIteration]),
            patch.object(laptop_audit, "backup") as save,
        ):
            with self.assertRaises(StopIteration):
                worker.run_worker()
            save.assert_called_once()
