import os
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import audit_retention as archive
import main as m


class Retention(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(m, "db", Path(root) / "demo.db"))
        self.enterContext(
            patch.dict(
                os.environ,
                TV_AUDIT_KEY=secrets.token_urlsafe(32),
                TECHVAULT_KEY=m.Fernet.generate_key().decode(),
                TV_AUDIT_BUCKET="tv-evidence-test",
                TV_S3_ENDPOINT="",
                AWS_DEFAULT_REGION="us-east-1",
            )
        )
        m.initialize()
        with m.transaction() as c:
            m.audit(c, None, "synthetic.created")

    def test_missing(self):
        saved = archive.snapshot()
        self.assertNotIn(b"synthetic.created", saved)
        with m.transaction() as c:
            m.audit(c, None, "synthetic.new")
        self.assertEqual(archive.verify(saved), 1)
        with m.transaction() as c:
            c.execute(
                "DELETE FROM audit_signatures WHERE event_id IN (SELECT id FROM audit WHERE action='synthetic.created')"
            )
            c.execute("DELETE FROM audit WHERE action='synthetic.created'")
        with self.assertRaises(ValueError):
            archive.verify(saved)

    def test_lock(self):
        try:
            import boto3
            import moto
        except ImportError:
            self.skipTest("S3 simulator unavailable")
        with moto.mock_aws():
            client = boto3.client("s3")
            bucket = os.environ["TV_AUDIT_BUCKET"]
            client.create_bucket(Bucket=bucket, ObjectLockEnabledForBucket=True)
            with self.assertRaises(ValueError):
                archive.retain()
            client.put_object_lock_configuration(
                Bucket=bucket,
                ObjectLockConfiguration=dict(
                    ObjectLockEnabled="Enabled",
                    Rule=dict(DefaultRetention=dict(Mode="GOVERNANCE", Days=5)),
                ),
            )
            with self.assertRaises(ValueError):
                archive.retain()
            client.put_object_lock_configuration(
                Bucket=bucket,
                ObjectLockConfiguration=dict(
                    ObjectLockEnabled="Enabled",
                    Rule=dict(DefaultRetention=dict(Mode="GOVERNANCE", Days=365)),
                ),
            )
            self.assertFalse(archive.preflight()["write_verified"])
            self.assertEqual(client.list_objects_v2(Bucket=bucket)["KeyCount"], 0)
            record = archive.retain()
            self.assertEqual(record["mode"], "GOVERNANCE")
            self.assertEqual(record["events"], 1)
            self.assertTrue(archive.verify_receipt(record)["verified"])
            for change in (
                dict(sha256="0" * 64),
                dict(mode="COMPLIANCE"),
                dict(events=2),
                dict(version="null"),
            ):
                with self.assertRaises(ValueError):
                    archive.verify_receipt(dict(record, **change))
            with m.transaction() as c:
                c.execute("DELETE FROM audit_signatures")
                c.execute("DELETE FROM audit")
            with self.assertRaises(ValueError):
                archive.verify_receipt(record)
