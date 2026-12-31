import os
import secrets
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main as m
import tracker
import worker


class Match(unittest.TestCase):
    def test_stack_match(self):
        from discovery import duplicates

        a = dict(id="a", name="Alina Example", skills="Kubernetes, PostgreSQL, AWS")
        b = dict(id="b", name="A Example", skills="k8s, Postgres, Amazon Web Services")
        (pair,) = duplicates([a, b])
        self.assertEqual(pair["strength"], "Possible")
        self.assertIn("technology similarity 100%", pair["signals"])
        self.assertEqual(duplicates([a, dict(b, skills="Java, Azure, SQL")]), [])
        self.assertEqual(duplicates([a, dict(b, name="Another Person")]), [])

    def test_soft(self):
        from discovery import duplicates

        a = dict(id="1", name="Andrea Example", company="Example", skills="SQL, Python")
        b = dict(a, id="2", name="Andera Example", skills="python; SQL")
        self.assertEqual(duplicates([a, dict(b, company="Different")]), [])
        (pair,) = duplicates([a, b])
        self.assertEqual(pair["strength"], "Possible")
        self.assertEqual(
            set(pair["signals"]), {"similar name", "company", "shared skills"}
        )


class Release(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(m, "db", Path(tmp.name) / "dev.db"))
        self.enterContext(
            patch.dict(
                os.environ,
                TV_LOCAL_MODEL="",
                TV_SMTP_HOST="",
                TV_S3_BUCKET="",
                TECHVAULT_KEY=m.Fernet.generate_key().decode(),
            )
        )
        self.c = TestClient(
            m.app, base_url="http://127.0.0.1", headers={"x-techvault": "1"}
        )
        pw = secrets.token_urlsafe()
        email = "test@example.org"
        m.provision("Example", email, pw, "Admin")
        with patch.object(m, "deliver") as deliver:
            self.assertEqual(
                self.c.post(
                    "/v1/login", json=dict(email=email, password=pw)
                ).status_code,
                200,
            )
            self.assertEqual(
                self.c.post(
                    "/v1/verify", json=dict(email=email, code=deliver.call_args.args[0])
                ).status_code,
                200,
            )

    def test_index(self):
        c = self.c
        with m.transaction() as db:
            db.executemany(
                "INSERT INTO candidates(id,org,name,email,source,created) VALUES(?,?,?,?,?,?)",
                [
                    (
                        str(i),
                        "Example" if i < 121 else "example",
                        "Straße Example " + str(i),
                        str(i) + "@test.invalid",
                        "Direct" if i % 2 else "Vendor",
                        i // 4,
                    )
                    for i in range(140)
                ],
            )

        def find(q, offset=0, **other):
            response = c.post(
                "/v1/discover", json=dict(query=q, offset=offset, **other)
            )
            self.assertEqual(response.status_code, 200, response.text[:150])
            return response.json()

        self.assertEqual(find("STRASSE")["total"], 121)
        path = "/v1/candidates/"
        self.assertEqual(
            c.post(
                path + "2", json=dict(revision=0, state="Available", tags="Kotlin")
            ).status_code,
            200,
        )
        self.assertEqual(
            c.post(
                path + "3/controls",
                json=dict(revision=0, blocked=True, bench=False, reason="Test"),
            ).status_code,
            200,
        )
        self.assertEqual(
            c.post(
                "/v1/merges", json=dict(keep="4", origin="5", confirm=True)
            ).status_code,
            200,
        )
        self.assertEqual(find("STRASSE")["total"], 119)
        self.assertEqual(find("Kotlin")["total"], 1)
        for query in [
            "",
            "NOT Vendor",
            "STRASSE AND (Vendor OR Direct)",
            "(Direct OR Kotlin) NOT 120",
            "example AND NOT (Direct OR 4)",
            "Unknown",
            "New",
        ]:
            for offset in (0, 50, 100):
                self.assertEqual(
                    find(query, offset), find(query, offset, filters={"name": ""})
                )
        with m.transaction() as db:
            db.execute(
                "UPDATE merges SET created=? WHERE origin='5'", (m.now() - 30 * 86400,)
            )
        self.assertEqual(c.post("/v1/unmerge/5").status_code, 200)
        for key, action in (
            ("2", "profile.update"),
            ("3", "profile.update.bench"),
            ("4", "duplicate.link"),
            ("5", "duplicate.restore"),
        ):
            events = c.get(path + key).json()["events"]
            self.assertTrue(
                any(
                    e["actor"] and e["created"] and e["event"].startswith(action)
                    for e in events
                )
            )
        self.assertEqual(find("STRASSE")["total"], 120)

    def test_profile_audit(self):
        with patch.dict(os.environ, TV_AUDIT_KEY=secrets.token_urlsafe(32)):
            c = self.c
            start = m.now()
            key = c.post(
                "/v1/candidates",
                json=dict(
                    name="Audit Example", email="audit@example.org", source="Synthetic"
                ),
            ).json()["id"]
            path = "/v1/candidates/" + key
            actor = c.get(path).json()["actor"]
            for revision, state in enumerate(m.STATES + ["Available"]):
                data = dict(
                    revision=revision,
                    state=state,
                    note="Review " + str(revision),
                    tags="tag" + str(revision),
                    consent="Granted",
                    corrections={"location": "Site " + str(revision)},
                )
                self.assertEqual(c.post(path, json=data).status_code, 200)
                self.assertEqual(c.post(path, json=data).status_code, 409)
            self.assertEqual(
                c.post(
                    path + "/applications", json=dict(job="Role", stage="Submitted")
                ).status_code,
                200,
            )
            for revision in range(2):
                self.assertEqual(
                    c.post(
                        path + "/controls",
                        json=dict(
                            bench=True,
                            blocked=revision == 0,
                            revision=revision,
                            reason="Review",
                        ),
                    ).status_code,
                    200,
                )
            profile = c.get(path).json()
            # Each of the len(STATES)+1 saves changes corrections, so it logs one extra
            # "profile.update.corrections" event besides the state event.
            self.assertEqual(len(profile["events"]), len(m.STATES) + 4 + len(m.STATES) + 1)
            self.assertEqual(profile["state"], "Available")
            self.assertEqual(profile["details"]["corrections"]["location"], "Site 13")
            with m.transaction() as db:
                changes = [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM audit WHERE resource=? AND action<>'profile.view'",
                        (key,),
                    ).fetchall()
                ]
                self.assertEqual(len(changes), len(profile["events"]) + 1)
                self.assertEqual(m.audit_check(db)["invalid"], 0)
                for r in changes:
                    self.assertEqual(r["actor"], actor)
                    self.assertTrue(start <= r["at"] <= m.now())
                for event in profile["events"]:
                    self.assertEqual(event["actor"], actor)
                    self.assertTrue(start <= event["created"] <= m.now())
                    self.assertIn(event["event"], [r["action"] for r in changes])

    def test_contact_and_taxonomy(self):
        c = self.c
        settings = c.get("/v1/taxonomy").json()
        settings["stacks"]["Custom"] = ["WidgetPlatform"]
        settings["aliases"]["widgetplatform2"] = "WidgetPlatform"
        self.assertEqual(c.post("/v1/taxonomy", json=settings).status_code, 200)
        self.assertEqual(c.post("/v1/taxonomy", json=settings).status_code, 409)
        raw = b"Name: Synthetic Example\nSkills: WidgetPlatform2"
        self.assertEqual(
            c.post("/v1/uploads?name=test.txt", content=raw).status_code, 202
        )
        with patch.object(m.intake, "scan"):
            self.assertTrue(worker.process())
        item = c.get("/v1/uploads").json()[0]
        self.assertEqual(item["result"]["stack"]["primary"], "Custom")
        url = "/v1/uploads/" + item["id"] + "/approve"
        data = dict(name="Synthetic Example")
        self.assertEqual(c.post(url, json=data).status_code, 422)
        cid = c.post(url, json=dict(data, incomplete=True)).json()["id"]
        path = "/v1/candidates/" + cid
        self.assertIsNone(c.get(path).json()["email"])
        self.assertEqual(
            c.get("/v1/candidates?q=Synthetic").json()[0]["state"], "Pending Review"
        )
        self.assertEqual(
            c.post(path + "/contact", json={"email": "test@example.org"}).status_code,
            200,
        )
        self.assertEqual(
            c.post(path + "/contact", json={"email": "extra@example.org"}).status_code,
            409,
        )

    def test_upgrade(self):
        other = m.db.with_name("old.db")
        db = sqlite3.connect(other)
        db.execute("CREATE TABLE schema_history(version INTEGER PRIMARY KEY)")
        for n in range(1, 9):
            db.executescript(Path(f"{n:03}.sql").read_text())
            db.execute("INSERT INTO schema_history VALUES(?)", (n,))
        db.execute(
            "INSERT INTO candidates(id,org,name,email,source) VALUES('one','test','Example','one@example.org','test')"
        )
        db.execute(
            "INSERT INTO uploads(id,org,filename,status,created) VALUES('two','test','file.txt','linked',1)"
        )
        db.execute(
            "INSERT INTO resume_links(upload,candidate,org,linked,version) VALUES('two','one','test',1,1)"
        )
        db.commit()
        db.close()
        with patch.object(m, "db", other):
            m.initialize()
            m.initialize()
            with m.transaction() as c:
                self.assertEqual(
                    c.execute(
                        "SELECT email FROM candidates JOIN resume_links ON candidate=id"
                    ).fetchone()[0],
                    "one@example.org",
                )
                self.assertFalse(c.execute("PRAGMA foreign_key_check").fetchall())

    def test_excel_fields(self):
        values = dict(
            name="Synthetic Person",
            email="example@example.org",
            company="Test",
            phone="2025550199",
            alternate_phone="2025550198",
            alternate_email="alternate@example.org",
            location="London",
            preferred_location="Paris",
            total_experience="6 years",
            relevant_experience="4 years",
            degree="MSc",
            graduation_year="2020",
            institution="College",
            current_ctc="100",
            expected_ctc="120",
            notice_period="30 days",
            github="github.com/example",
            linkedin="linkedin.com/in/example",
            skills="Python, Kubernetes",
            stack="Python development",
            title="Developer",
            resume_file="cv.pdf",
            upload_date="2026-01-01",
            source="Direct",
            score=90,
            id="demo",
        )
        self.assertFalse(set(tracker.COLUMNS) - values.keys())
        raw = tracker.export(
            [dict(name=values["name"], email=values["email"], skills="SQL")],
            tracker.COLUMNS,
        )
        sheet = tracker.inspect(raw)["sheets"][0]
        actions, output = tracker.plan(
            raw, [values], sheet["sheet"], sheet["header"], sheet["mapping"], "sync"
        )
        self.assertEqual(actions[0]["status"], "update")
        new = tracker.read(output).active
        for i, k in enumerate(tracker.COLUMNS, 1):
            self.assertEqual(
                new.cell(2, i).value,
                ("SQL, " if k == "skills" else "") + str(values[k]),
                k,
            )

    def test_versions(self):
        try:
            import boto3
            import moto
        except ImportError:
            self.skipTest("install test dependencies")
        import archive_store

        with (
            moto.mock_aws(),
            patch.dict(
                os.environ,
                TV_S3_ENDPOINT="",
                TV_S3_BUCKET="synthetic-archive",
                AWS_DEFAULT_REGION="us-east-1",
            ),
        ):
            s3 = boto3.client("s3")
            s3.create_bucket(Bucket="synthetic-archive")
            row = dict(org="sample", id="one", payload=m.vault().encrypt(b"private"))
            with self.assertRaises(RuntimeError):
                archive_store.store(row)
            s3.put_bucket_versioning(
                Bucket="synthetic-archive",
                VersioningConfiguration={"Status": "Enabled"},
            )
            import hashlib
            import urllib.parse

            os.environ["TV_S3_QUARANTINE"] = "synthetic-incoming"
            s3.create_bucket(Bucket="synthetic-incoming")
            raw = b"Example transfer"
            ticket = self.c.post(
                "/v1/transfers",
                json=dict(
                    name="cv.txt", size=len(raw), sha256=hashlib.sha256(raw).hexdigest()
                ),
            ).json()
            parsed = urllib.parse.urlsplit(ticket["url"])
            self.assertEqual(
                urllib.parse.parse_qs(parsed.query)["X-Amz-Expires"], ["300"]
            )
            key = "incoming/" + parsed.path.split("/")[-1]
            request = dict(ticket=ticket["ticket"])
            url = "/v1/transfers/complete"
            for body in (b"x" * len(raw), raw):
                s3.put_object(
                    Bucket="synthetic-incoming",
                    Key=key,
                    Body=body,
                    ServerSideEncryption="AES256",
                )
                res = self.c.post(url, json=request)
                self.assertEqual(res.status_code, 202 if body == raw else 422)
            self.assertEqual(
                self.c.post(url, json=request).json()["status"], "duplicate"
            )
            self.assertEqual(self.c.post(url, json=dict(ticket="bad")).status_code, 400)
            first = archive_store.store(row)
            second = archive_store.store(dict(row, payload=m.vault().encrypt(b"new")))
            self.assertNotEqual(first[1], second[1])
            self.assertEqual(m.vault().decrypt(archive_store.fetch(*first)), b"private")
            with self.assertRaises(RuntimeError):
                archive_store.fetch(*first[:2], "invalid")
