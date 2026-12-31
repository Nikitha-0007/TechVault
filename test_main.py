import secrets
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import main as m
import storage


class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.enterClassContext(
            patch.object(
                m, "db", m.os.getenv("TV_TEST_PG", m.Path(tmp.name) / "test.db")
            )
        )
        cls.enterClassContext(
            patch.dict(
                m.os.environ,
                TV_SMTP_HOST="",
                TV_S3_BUCKET="",
                TV_LOCAL_MODEL="",
                TV_SCAN_ENGINE="",
                TECHVAULT_KEY=m.Fernet.generate_key().decode(),
            )
        )
        cls.password = secrets.token_urlsafe()
        for role in [*m.roles, "Other"]:
            m.provision(
                "second" if role == "Other" else "first",
                role + "@example.org",
                cls.password,
                "Admin" if role == "Other" else role,
            )

    def client(self):
        return TestClient(
            m.app, base_url="http://127.0.0.1", headers={"x-techvault": "1"}
        )

    def challenge(self, c, user):
        email = user + "@example.org"
        with patch.object(m, "deliver") as send:
            self.assertEqual(
                c.post(
                    "/v1/login", json=dict(email=email, password=self.password)
                ).status_code,
                200,
            )
            return dict(email=email, code=send.call_args.args[0])

    def session(self, user="Recruiter"):
        c = self.client()
        data = self.challenge(c, user)
        self.assertEqual(c.post("/v1/verify", json=data).status_code, 200)
        self.assertEqual(c.post("/v1/verify", json=data).status_code, 401)
        return c

    def test_gate(self):
        c = self.client()
        self.assertNotIn("Candidate bank", c.get("/").text)
        self.assertEqual(c.get("/v1/candidates").status_code, 401)
        c.headers.clear()
        self.assertEqual(c.post("/v1/login", json={}).status_code, 403)

    def test_expiry(self):
        c = self.client()
        data = self.challenge(c, "Admin")
        with patch.object(m, "now", return_value=m.now() + 301):
            self.assertEqual(c.post("/v1/verify", json=data).status_code, 401)

    def test_roles(self):
        for role in m.roles:
            c = self.session(role)
            self.assertEqual(
                c.get("/v1/candidates").status_code, 403 if role == "Vendor" else 200
            )
            self.assertEqual(
                c.post(
                    "/v1/candidates",
                    json=dict(
                        name="Test", email=role + "@example.org", source="Synthetic"
                    ),
                ).status_code,
                201 if role in ("Admin", "Recruiter") else 403,
            )

    def test_removal(self):
        admin = self.session("Admin")
        recruiter = self.session()
        key = recruiter.post(
            "/v1/candidates",
            json=dict(
                name="Removal Example", email="removal@example.org", source="Test"
            ),
        ).json()["id"]
        path = "/v1/candidates/" + key
        target = "/v1/admin/candidates/" + key + "/delete"
        payload = dict(revision=1, confirmation="DELETE Removal Example")
        self.assertEqual(admin.post(target, json=payload).status_code, 409)
        self.assertEqual(
            recruiter.post(path, json=dict(state="Archived", revision=0)).status_code,
            200,
        )
        self.assertEqual(recruiter.post(target, json=payload).status_code, 403)
        self.assertEqual(
            self.session("Other").post(target, json=payload).status_code, 404
        )
        self.assertEqual(
            admin.post(target, json=dict(payload, revision=2)).status_code, 409
        )
        self.assertEqual(
            admin.post(target, json=dict(payload, confirmation="DELETE")).status_code,
            422,
        )
        query = dict(query="Removal", filters={"state": "Archived"})
        self.assertEqual(admin.post("/v1/discover", json=query).json()["total"], 1)
        self.assertEqual(admin.post(target, json=payload).status_code, 200)
        self.assertEqual(admin.get(path).status_code, 404)
        self.assertEqual(admin.post("/v1/discover", json=query).json()["total"], 0)

    def test_team_access(self):
        clients = {role: self.session(role) for role in m.roles}
        admin = clients["Admin"]
        recruiter = clients["Recruiter"]
        vendor = clients["Vendor"]
        bench = clients["Bench"]
        self.assertIn("Partner workspace", vendor.get("/").text)
        m.provision("first", "Teammate@example.org", self.password, "Recruiter")
        m.provision("first", "PartnerTwo@example.org", self.password, "Vendor")
        peer = self.session("Teammate")
        partner = self.session("PartnerTwo")
        directory = admin.get("/v1/admin/team").json()
        team_job = peer.post("/v1/jobs?title=TeamJob").json()["id"]

        def visible():
            return team_job in [
                j["id"] for j in recruiter.get("/v1/desk").json()["jobs"]
            ]

        self.assertFalse(visible())
        for r in directory:
            self.assertEqual(
                admin.post(
                    "/v1/admin/team/" + r["id"], json={"team": "Shared"}
                ).status_code,
                200,
            )
        self.assertTrue(visible())
        admin.post("/v1/admin/team/" + directory[0]["id"], json={"team": ""})
        self.assertFalse(visible())
        self.assertEqual(len(vendor.get("/v1/vendors").json()), 1)
        self.assertEqual(len(admin.get("/v1/vendors").json()), 2)
        vid = vendor.get("/v1/vendors").json()[0]["id"]
        job = admin.post("/v1/jobs?title=Reviewer").json()["id"]
        self.assertNotIn(
            job, [j["id"] for j in recruiter.get("/v1/desk").json()["jobs"]]
        )
        self.assertEqual(
            vendor.post(
                "/v1/partner/upload?name=test.txt", content=b"Demo"
            ).status_code,
            403,
        )
        path = "/v1/vendors/" + vid
        assignment = path + "/jobs/" + job
        agreement = dict(company="Partner Test", agreement="Active")
        key = admin.post(
            "/v1/candidates",
            json=dict(
                name="Assigned Example", email="assigned@example.org", source="Test"
            ),
        ).json()["id"]
        self.assertEqual(
            admin.post(
                "/v1/candidates/" + key + "/controls",
                json=dict(bench=True, blocked=False, reason="Test", revision=0),
            ).status_code,
            200,
        )
        link = "/v1/bench/" + key
        for role, c in clients.items():
            self.assertEqual(
                c.get("/v1/admin/team").status_code, 200 if role == "Admin" else 403
            )
            self.assertEqual(
                c.get("/v1/bench").status_code, 403 if role == "Vendor" else 200
            )
            self.assertEqual(
                c.get("/v1/partner/export").status_code,
                200 if role == "Vendor" else 403,
            )
            self.assertEqual(c.get("/v1/vendors").status_code, 200)
            if role != "Admin":
                self.assertEqual(c.post(path, json=agreement).status_code, 403)
            if role not in ("Admin", "Recruiter"):
                self.assertEqual(c.post(assignment).status_code, 403)
            if role not in ("Admin", "Bench"):
                self.assertEqual(
                    c.post(link, json=dict(job=job, stage="Accepted")).status_code, 403
                )
        self.assertEqual(admin.post(path, json=agreement).status_code, 200)
        self.assertEqual(recruiter.post(assignment).status_code, 200)
        self.assertEqual(vendor.get("/v1/partner").json()["jobs"][0]["id"], job)
        self.assertEqual(
            vendor.post(
                "/v1/partner/" + key + "/name", json=dict(name="Other")
            ).status_code,
            404,
        )
        self.assertEqual(
            vendor.post(
                "/v1/partner/upload?name=partner.txt", content=b"Example Vendor"
            ).status_code,
            202,
        )
        import worker

        with patch.object(m.intake, "scan") as scan:
            self.assertTrue(worker.process())
            scan.assert_called_once_with(b"Example Vendor")
        row = next(
            r for r in admin.get("/v1/uploads").json() if r["filename"] == "partner.txt"
        )
        person = admin.post(
            "/v1/uploads/" + row["id"] + "/approve",
            json=dict(name="Partner Person", email="own@example.org"),
        ).json()["id"]
        self.assertEqual(
            [x["id"] for x in vendor.get("/v1/partner").json()["candidates"]], [person]
        )
        self.assertEqual(
            vendor.post(
                "/v1/partner/" + person + "/name", json=dict(name="Edited")
            ).status_code,
            200,
        )
        self.assertEqual(
            recruiter.post(link, json=dict(job=job, stage="Submitted")).status_code, 200
        )
        self.assertEqual(
            bench.post(link, json=dict(job=job, stage="Accepted")).status_code, 200
        )
        self.assertEqual(
            recruiter.post(link, json=dict(job=job, stage="Submitted")).status_code, 409
        )
        self.assertEqual(
            vendor.post(
                "/v1/partner/upload?name=lapsed.txt", content=b"Later"
            ).status_code,
            202,
        )
        self.assertEqual(
            admin.post(path, json=dict(agreement, agreement="Expired")).status_code, 200
        )
        with patch.object(m.intake, "scan") as scan:
            self.assertTrue(worker.process())
            scan.assert_not_called()
        self.assertEqual(
            next(
                x
                for x in admin.get("/v1/uploads").json()
                if x["filename"] == "lapsed.txt"
            )["status"],
            "rejected",
        )
        self.assertEqual(vendor.get("/v1/partner").json()["jobs"], [])
        self.assertEqual(
            vendor.post(
                "/v1/partner/" + person + "/name", json=dict(name="Expired")
            ).status_code,
            403,
        )
        self.assertEqual(
            partner.get("/v1/partner").json(), dict(candidates=[], jobs=[])
        )
        for role, c in clients.items():
            for ext in ("xlsx", "csv"):
                self.assertEqual(
                    c.post("/v1/selection/" + ext, json={"ids": [key]}).status_code,
                    200 if role in ("Admin", "Recruiter", "Bench") else 403,
                )

    def test_scoped_access(self):
        import io

        import openpyxl

        clients = {role: self.session(role) for role in m.roles}
        admin = clients["Admin"]
        bench = clients["Bench"]
        rec = clients["Recruiter"]
        key = admin.post(
            "/v1/candidates",
            json=dict(name="Scoped Person", email="scoped@example.org", source="Test"),
        ).json()["id"]
        path = "/v1/candidates/" + key
        control = path + "/controls"
        assign = dict(
            bench=True, blocked=False, revision=0, reason="Internal assignment"
        )
        update = dict(state="Available", revision=0)
        selection = dict(ids=[key])
        for role, c in clients.items():
            self.assertEqual(
                c.get("/v1/admin/activity").status_code, 200 if role == "Admin" else 403
            )
            self.assertEqual(
                c.get("/v1/report.xlsx").status_code,
                200 if role in ("Admin", "Management") else 403,
            )
            if role != "Admin":
                self.assertEqual(c.post(control, json=assign).status_code, 403)
        book = openpyxl.load_workbook(
            io.BytesIO(clients["Management"].get("/v1/report.xlsx").content)
        )
        self.assertEqual(list(book.active.values)[0], ("state", "count"))
        self.assertTrue(
            all(isinstance(n, int) for _, n in list(book.active.values)[1:])
        )
        self.assertEqual(bench.post(path, json=update).status_code, 403)
        self.assertEqual(
            bench.post("/v1/selection/xlsx", json=selection).status_code, 403
        )
        self.assertEqual(admin.post(control, json=assign).status_code, 200)
        self.assertEqual(admin.post(control, json=assign).status_code, 409)
        self.assertEqual(bench.post(path, json=update).status_code, 200)
        self.assertEqual(
            bench.post(path, json=dict(state="Archived", revision=1)).status_code, 403
        )
        self.assertEqual(bench.get("/v1/desk").json()["states"]["Available"], 1)
        self.assertEqual(
            bench.post("/v1/selection/xlsx", json=selection).status_code, 200
        )
        self.assertEqual(
            admin.post(control, json=dict(assign, bench=False, revision=1)).status_code,
            200,
        )
        self.assertEqual(bench.post(path, json=update).status_code, 403)
        self.assertEqual(
            bench.post("/v1/selection/xlsx", json=selection).status_code, 403
        )
        self.assertEqual(
            admin.post(
                control, json=dict(assign, blocked=True, revision=2)
            ).status_code,
            200,
        )
        self.assertEqual(rec.post(path, json=dict(update, revision=1)).status_code, 403)
        self.assertEqual(rec.post("/v1/selection/csv", json=selection).status_code, 404)
        self.assertEqual(
            admin.post(control, json=dict(assign, bench=False, revision=3)).status_code,
            200,
        )
        self.assertEqual(
            rec.post(path, json=dict(state="Archived", revision=1)).status_code, 200
        )

    def test_bench_intake(self):
        bench = self.session("Bench")
        recruiter = self.session()
        path = "/v1/uploads"
        for client, label in [(bench, "benchfile"), (recruiter, "teamfile")]:
            self.assertEqual(
                client.post(
                    path + "?name=" + label + ".txt", content=label.encode()
                ).status_code,
                202,
            )
            import worker

            with patch.object(m.intake, "scan") as scan:
                self.assertTrue(worker.process())
                scan.assert_called_once_with(label.encode())
        rows = {r["filename"]: r["id"] for r in recruiter.get(path).json()}
        self.assertNotIn(
            "teamfile.txt", [r["filename"] for r in bench.get(path).json()]
        )
        data = dict(name="Bench Sample", email="bfixture@example.org")
        self.assertEqual(
            bench.post(
                path + "/" + rows["teamfile.txt"] + "/approve", json=data
            ).status_code,
            409,
        )
        res = bench.post(path + "/" + rows["benchfile.txt"] + "/approve", json=data)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertTrue(
            bench.get("/v1/candidates/" + res.json()["id"]).json()["can_update"]
        )

    def test_records(self):
        c = self.session()
        self.assertIn("Candidate bank", c.get("/").text)
        p = dict(name="Synthetic", email="Unique@example.org", source="Fixture")
        url = "/v1/candidates"
        self.assertEqual(c.post(url, json=p).status_code, 201)
        p["email"] = p["email"].lower()
        self.assertEqual(c.post(url, json=p).status_code, 409)
        self.assertEqual(len(c.get(url + "?q=unique").json()), 1)
        self.assertEqual(self.session("Other").get(url).json(), [])
        self.assertEqual(c.post(url, json=dict(p, org="second")).status_code, 422)
        with m.transaction() as db:
            self.assertTrue(
                db.execute(
                    "SELECT 1 FROM audit WHERE action='candidate.create'"
                ).fetchone()
            )

    def test_revoke(self):
        a, b = self.session(), self.session()
        self.assertEqual(a.post("/v1/logout-all").status_code, 200)
        for c in (a, b):
            self.assertEqual(c.get("/v1/candidates").status_code, 401)

    def test_session_timeout(self):
        c = self.session()
        with patch.object(m, "now", return_value=m.now() + 901):
            self.assertEqual(c.get("/v1/candidates").status_code, 401)

    def test_lock(self):
        c = self.client()
        for i in range(5):
            self.assertEqual(
                c.post(
                    "/v1/login", json=dict(email="Bench@example.org", password="wrong")
                ).status_code,
                401,
            )
        self.assertEqual(
            c.post(
                "/v1/login",
                json=dict(email="Bench@example.org", password=self.password),
            ).status_code,
            401,
        )
        with m.transaction() as db:
            db.execute("UPDATE users SET locked=0,failures=0")

    def test_browser_binding(self):
        c = self.client()
        data = self.challenge(c, "Admin")
        self.assertEqual(self.client().post("/v1/verify", json=data).status_code, 401)
        self.assertEqual(c.post("/v1/verify", json=data).status_code, 200)

    def test_totp(self):
        email = "factor@example.org"
        m.provision("first", email, self.password, "Recruiter")
        seed = m.enroll(email)
        c = self.client()
        with (
            patch.object(m, "now", return_value=1800000000),
            patch.object(m, "deliver") as send,
        ):
            for expected in (200, 401):
                response = c.post(
                    "/v1/login", json=dict(email=email, password=self.password)
                )
                self.assertEqual(response.json()["method"], "authenticator")
                data = dict(email=email, code=m.pyotp.TOTP(seed).at(m.now()))
                self.assertEqual(c.post("/v1/verify", json=data).status_code, expected)
            send.assert_not_called()

    def test_migrate_rollback(self):
        m.initialize()
        m.initialize()
        with self.assertRaises(RuntimeError):
            with m.transaction() as c:
                c.execute("INSERT INTO audit(id,action) VALUES('rollback','test')")
                raise RuntimeError()
        with m.transaction() as c:
            self.assertFalse(
                c.execute("SELECT id FROM audit WHERE id='rollback'").fetchone()
            )
            self.assertEqual(
                len(c.execute("SELECT version FROM schema_history").fetchall()),
                storage.LATEST,
            )

    def test_uploads(self):
        import io
        import zipfile

        import worker

        c = self.session()
        url = "/v1/uploads"
        data = b"Test Person\nuser@example.org Python"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("resume.txt", data)
            z.writestr("../bad.txt", data)
            z.writestr("nested.zip", data)
            z.writestr("bad.pdf", b"bad")
        self.assertEqual(self.client().get(url).status_code, 401)
        self.assertEqual(
            self.session("Vendor")
            .post(url + "?name=x.zip", content=buf.getvalue())
            .status_code,
            403,
        )
        for status in ("queued", "duplicate"):
            self.assertEqual(
                c.post(url + "?name=x.zip", content=buf.getvalue()).json()["status"],
                status,
            )
        with patch.object(m.intake, "scan", side_effect=OSError):
            worker.process()
        r = next(x for x in c.get(url).json() if x["filename"] == "x.zip")
        self.assertEqual(r["status"], "scanner unavailable")
        self.assertEqual(c.post(url + "/" + r["id"] + "/retry").status_code, 200)
        with patch.object(m.intake, "scan"):
            for _ in range(3):
                self.assertTrue(worker.process())
        rows = {r["filename"]: r for r in c.get(url).json()}
        self.assertEqual(rows["x.zip"]["result"]["rejected"], 2)
        self.assertEqual(rows["bad.pdf"]["status"], "failed")
        self.assertEqual(
            rows["resume.txt"]["result"]["fields"][0]["value"], "user@example.org"
        )
        self.assertEqual(self.session("Other").get(url).json(), [])
        with m.transaction() as db:
            for row in db.execute("SELECT payload FROM uploads").fetchall():
                self.assertNotIn(data, row["payload"])

    def test_grounding(self):
        with patch.object(
            m.intake,
            "propose",
            return_value={"name": "Example", "company": "Invented", "command": "run"},
        ):
            fields = m.intake.parse("Example")["fields"]
            self.assertEqual([f["value"] for f in fields], ["Example"])

    def test_zip_limits(self):
        import io
        import zipfile

        b = io.BytesIO()
        with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("too.txt", b"A" * 200000)
            for i in range(100):
                z.writestr(str(i) + ".txt", b"Test")
        rows = list(m.intake.unpack(b.getvalue()))
        self.assertEqual(sum(data is not None for _, data in rows), 100)
        self.assertIsNone(rows[0][1])

    def test_refresh(self):
        c = self.session()
        old = c.cookies["refresh"]
        self.assertEqual(c.post("/v1/refresh").status_code, 200)
        self.assertNotEqual(old, c.cookies["refresh"])
        replay = self.client()
        replay.cookies.set("refresh", old)
        self.assertEqual(replay.post("/v1/refresh").status_code, 401)
        with patch.object(m, "now", return_value=m.now() + 1801):
            self.assertEqual(c.post("/v1/refresh").status_code, 401)

    def test_invite_reset(self):
        admin = self.session("Admin")
        restricted = self.session("Recruiter")
        body = dict(role="Observer", rights="r")
        self.assertEqual(restricted.post("/v1/roles", json=body).status_code, 403)
        self.assertEqual(admin.post("/v1/roles", json=body).status_code, 200)
        email = "observer@example.org"
        c = self.client()
        with patch.object(m, "deliver") as send:
            self.assertEqual(
                admin.post(
                    "/v1/invite", json=dict(email=email, role="Observer")
                ).status_code,
                200,
            )
            data = dict(ticket=send.call_args.args[0], password=self.password)
        self.assertEqual(c.post("/v1/activate", json=data).status_code, 200)
        self.assertEqual(c.post("/v1/activate", json=data).status_code, 400)
        signed = self.session("observer")
        self.assertEqual(signed.get("/v1/candidates").status_code, 200)
        self.assertEqual(signed.get("/v1/uploads").status_code, 403)
        with patch.object(m, "deliver") as send:
            c.post("/v1/forgot", json=dict(email=email))
            data = dict(ticket=send.call_args.args[0], password=secrets.token_urlsafe())
        self.assertEqual(c.post("/v1/activate", json=data).status_code, 200)
        self.assertEqual(signed.get("/v1/candidates").status_code, 401)
        self.assertEqual(
            c.post(
                "/v1/login", json=dict(email=email, password=self.password)
            ).status_code,
            401,
        )

    def test_attributes(self):
        from attributes import FIELDS

        values = {k: "Example" for k in FIELDS}
        values.update(
            email="a@example.org",
            alternate_email="b@example.org",
            phone="1234567890",
            alternate_phone="1234567891",
            linkedin="linkedin.com/in/example",
            github="github.com/example",
            portfolio="example.org",
            graduation_year="2020",
        )
        text = "\n".join(k.replace("_", " ") + ": " + v for k, v in values.items())
        with patch.object(m.intake, "propose", return_value={}):
            result = m.intake.parse(text)
        self.assertGreaterEqual(len(FIELDS), 60)
        self.assertEqual(result["unknown"], [])
        for f in result["fields"]:
            self.assertEqual(text[f["start"] : f["end"]], f["value"])
        with patch.object(
            m.intake,
            "propose",
            return_value={
                "current_ctc": "Example",
                "degree": "Invented",
                "institution": "Example",
            },
        ):
            self.assertEqual(
                [f["field"] for f in m.intake.parse("Example")["fields"]],
                ["institution"],
            )

    def test_throttle(self):
        for _ in range(5):
            self.assertTrue(m.rate_allowed("synthetic", "/v1/forgot"))
        self.assertFalse(m.rate_allowed("synthetic", "/v1/forgot"))

    def test_signed_audit(self):
        with patch.dict(m.os.environ, TV_AUDIT_KEY=secrets.token_urlsafe()):
            with m.transaction() as c:
                m.audit(c, None, "integrity.example")
                self.assertGreaterEqual(m.audit_check(c)["valid"], 1)
                c.execute(
                    "UPDATE audit SET action='modified' WHERE action='integrity.example'"
                )
                self.assertEqual(m.audit_check(c)["invalid"], 1)

    @unittest.skipUnless(m.os.getenv("TV_TEST_PG"), "PostgreSQL only")
    def test_pg_runtime(self):
        import deploy_roles
        import worker

        password = secrets.token_hex(24)
        processor = secrets.token_hex(24)
        with m.transaction() as db:
            deploy_roles.setup(db.conn, password, processor)
            deploy_roles.setup(db.conn, password, processor)
        url = "postgresql://tv_service:" + password + "@" + m.db.rsplit("@", 1)[1]
        worker_url = (
            "postgresql://tv_processor:" + processor + "@" + m.db.rsplit("@", 1)[1]
        )
        with patch.object(m, "db", url):
            operator = self.session("Recruiter")
            self.assertEqual(
                operator.post(
                    "/v1/uploads?name=runtime.txt",
                    content=b"Example Person\nSkills: Python",
                ).status_code,
                202,
            )
        with patch.object(m, "db", worker_url):
            with (
                self.assertRaises(m.psycopg.errors.InsufficientPrivilege),
                m.transaction() as restricted,
            ):
                restricted.execute("SELECT secret FROM users")
            with (
                self.assertRaises(m.psycopg.errors.InsufficientPrivilege),
                m.transaction() as restricted,
            ):
                restricted.execute("SELECT * FROM candidates")
            with patch.object(m.intake, "scan"):
                self.assertTrue(worker.process())
        with patch.object(m, "db", url):
            self.assertEqual(
                next(
                    r
                    for r in operator.get("/v1/uploads").json()
                    if r["filename"] == "runtime.txt"
                )["status"],
                "review",
            )
        with patch.object(m, "db", url):
            client = self.session("Admin")
            key = client.post(
                "/v1/candidates",
                json=dict(
                    name="Runtime Example",
                    email="runtime@example.org",
                    source="Fixture",
                ),
            ).json()["id"]
            path = "/v1/candidates/" + key
            self.assertEqual(
                client.post(
                    path + "/controls",
                    json=dict(bench=True, blocked=False, revision=0, reason="Test"),
                ).status_code,
                200,
            )
            self.assertEqual(
                client.post(
                    path + "/applications", json=dict(job="Test", stage="Offer")
                ).status_code,
                200,
            )
            self.assertEqual(
                client.get(path).json()["applications"][0]["stage"], "Offer"
            )
            self.assertEqual(client.get("/v1/admin/activity").status_code, 200)
            self.assertEqual(self.session("Other").get(path).status_code, 404)
            with m.transaction() as db:
                self.assertEqual(
                    db.execute("SELECT current_user AS who").fetchone()["who"],
                    "tv_service",
                )
                for table in ["candidates", "application_stages", "candidate_controls"]:
                    self.assertFalse(db.execute(f"SELECT 1 FROM {table}").fetchone())

    @unittest.skipUnless(m.os.getenv("TV_TEST_PG"), "PostgreSQL only")
    def test_pg_policy(self):
        with m.transaction() as c:
            c.execute(
                "INSERT INTO candidates(id,org,name,email,source) VALUES('policy','first','Private','policy@example.org','synthetic')"
            )
            c.execute("CREATE ROLE tv_test_reader NOLOGIN")
            c.execute("GRANT SELECT ON candidates,uploads TO tv_test_reader")
            c.execute("SET LOCAL ROLE tv_test_reader")
            self.assertFalse(c.execute("SELECT id FROM candidates").fetchone())
            c.execute("SELECT set_config('techvault.org','first',true)")
            self.assertTrue(
                c.execute("SELECT id FROM candidates WHERE id='policy'").fetchone()
            )
            c.execute("SELECT set_config('techvault.org','second',true)")
            self.assertFalse(
                c.execute("SELECT id FROM candidates WHERE id='policy'").fetchone()
            )

    def test_profile(self):
        import worker

        c = self.session()
        url = "/v1/uploads"
        email = "profile@example.org"
        data = dict(name="Dana Reid", email=email)
        cid = None
        for i in (1, 2):
            raw = f"Name: Dana Reid\nEmail: {email}\nSkills: FastAPI Python SQL\nProjects: {i}".encode()
            self.assertEqual(c.post(url + "?name=cv.txt", content=raw).status_code, 202)
            with patch.object(m.intake, "scan"):
                self.assertTrue(worker.process())
            row = next(x for x in c.get(url).json() if x["status"] == "review")
            approve = url + "/" + row["id"] + "/approve"
            if i == 2:
                self.assertEqual(c.post(approve, json=data).status_code, 409)
                data["candidate"] = cid
            res = c.post(approve, json=data)
            self.assertEqual(res.status_code, 200)
            cid = res.json()["id"]
            self.assertEqual(res.json()["version"], i)
        path = "/v1/candidates/" + cid
        for job in ("Job-A", "Job-B"):
            self.assertEqual(
                c.post(
                    path + "/applications", json=dict(job=job, stage="Interview")
                ).status_code,
                200,
            )
        self.assertEqual(
            c.post(
                path + "/applications", json=dict(job="job-a", stage="Offer")
            ).status_code,
            200,
        )
        r = c.get(path).json()
        self.assertEqual(
            {item["job"]: item["stage"] for item in r["applications"]},
            {"Job-A": "Offer", "Job-B": "Interview"},
        )
        self.assertEqual(
            c.get("/v1/candidates?q=FastAPI&minimum=1").json()[0]["score"],
            r["resume"]["quality"]["total"],
        )
        self.assertEqual(
            len([e for e in r["events"] if e["event"] == "application.Interview"]), 2
        )
        self.assertEqual(r["state"], "New")
        self.assertIn("Dana Reid", r["resume"]["preview"])
        self.assertEqual(len(r["versions"]), 2)
        self.assertEqual(r["resume"]["stack"]["primary"], "Python development")
        self.assertEqual(c.get(path + "/documents/2").content, raw)
        import io

        from pypdf import PdfReader

        pdf = c.get(path + "/documents/2?preview_pdf=true")
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        self.assertIn(
            "Dana Reid", PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()
        )
        self.assertEqual(self.session("Other").get(path).status_code, 404)
        change = dict(
            revision=0,
            state="Archived",
            note="Reviewed",
            corrections={"location": "Paris"},
        )
        self.assertEqual(
            self.session("Management").post(path, json=change).status_code, 403
        )
        self.assertEqual(c.post(path, json=change).status_code, 200)
        self.assertEqual(c.post(path, json=change).status_code, 409)
        self.assertEqual(c.get("/v1/candidates?q=profile").json(), [])
        self.assertEqual(
            c.get("/v1/candidates?archived=true&q=profile").json()[0]["id"], cid
        )
        self.assertEqual(
            c.post(path, json=dict(change, revision=1, state="Available")).status_code,
            200,
        )
        self.assertEqual(
            c.get(path).json()["details"]["corrections"]["location"], "Paris"
        )

    def test_quality(self):
        import intelligence

        text = "Name: Test Person\nEmail: a@example.org\nSkills: Java, SpringBoot, Hibernate, JavaScript, k8s"
        r = m.intake.parse(text)
        self.assertEqual(r["quality"], m.intake.parse(text, use_model=False)["quality"])
        self.assertEqual(r["stack"]["primary"], "Java backend")
        self.assertIn("Kubernetes", r["stack"]["evidence"])
        self.assertNotIn("Java", intelligence.classify("JavaScript")["evidence"])
        admin = self.session("Admin")
        self.assertEqual(
            admin.post("/v1/quality-weights", json={"x": 2}).status_code, 422
        )
        self.assertEqual(
            admin.post("/v1/quality-weights", json=intelligence.WEIGHTS).status_code,
            200,
        )

    def test_workbench(self):
        c = self.session()
        ids = []
        for mail in ("one", "two"):
            ids.append(
                c.post(
                    "/v1/candidates",
                    json=dict(
                        name="Shared Example",
                        email=mail + "@test.local",
                        source="Passive",
                    ),
                ).json()["id"]
            )
        query = {
            "query": '("Shared Example" AND (Passive OR Unknown)) NOT Intern',
            "filters": {"source": "passive"},
        }
        r = c.post("/v1/discover", json=query)
        self.assertEqual(r.json()["total"], 2)
        self.assertEqual(c.post("/v1/discover", json={"query": "("}).status_code, 422)
        self.assertEqual(
            c.post(
                "/v1/save", json=dict(kind="shortlist", label="Example", ids=ids)
            ).status_code,
            200,
        )
        self.assertTrue(c.get("/v1/desk").json()["items"])
        self.assertEqual(
            self.session("Other")
            .post("/v1/selection/compare", json=dict(ids=ids))
            .status_code,
            404,
        )
        self.assertEqual(
            self.session("Management")
            .post("/v1/selection/csv", json=dict(ids=ids))
            .status_code,
            403,
        )
        self.assertEqual(
            len(c.post("/v1/selection/compare", json=dict(ids=ids)).json()), 2
        )
        self.assertTrue(
            c.post("/v1/selection/xlsx", json=dict(ids=ids)).content.startswith(b"PK")
        )
        self.assertEqual(c.get("/v1/admin/activity").status_code, 403)
        self.assertEqual(
            self.session("Admin").get("/v1/admin/activity").status_code, 200
        )
        self.assertTrue(c.get("/v1/duplicates").json()["matches"])
        self.assertEqual(
            c.post(
                "/v1/merges", json=dict(keep=ids[0], origin=ids[1], confirm=True)
            ).status_code,
            200,
        )
        self.assertEqual(c.post("/v1/discover", json=query).json()["total"], 1)
        self.assertEqual(
            c.get("/v1/candidates/" + ids[0]).json()["linked"][0]["id"], ids[1]
        )
        self.assertEqual(c.post("/v1/unmerge/" + ids[1]).status_code, 200)
        self.assertEqual(c.post("/v1/discover", json=query).json()["total"], 2)
        job = c.post("/v1/jobs?title=Developer").json()["id"]
        self.assertEqual(c.post("/v1/jobs?close=" + job).status_code, 200)

    def test_tracker(self):
        from openpyxl.styles import Font

        import tracker

        c = self.session()
        w = tracker.Workbook()
        w.create_sheet("Keep")["A1"] = "Unchanged"
        s = w.active
        s.append(["Candidates"])
        s.append(["Full name", "Email ID", "Company", "Manual", "Formula", "Skills"])
        s.append(
            ["Workbook Test", "sheet@example.org", "Acme", "Keep me", "=A3", "Python"]
        )
        s["A3"].font = Font(bold=True)
        raw = tracker.dump(w)

        def upload(blob):
            with patch.object(m.intake, "scan"):
                res = c.post("/v1/workbooks", content=blob)
            self.assertEqual(res.status_code, 200, res.text)
            key = res.json()["id"]
            meta = res.json()["sheets"][0]
            self.assertEqual(meta["header"], 2)
            return "/v1/workbooks/" + key, {
                k: meta[k] for k in ("sheet", "mapping", "header")
            }

        path, config = upload(raw)
        config["direction"] = "import"
        preview = c.post(path + "/preview", json=config).json()
        other, _ = upload(raw)
        second = c.post(other + "/preview", json=config).json()
        self.assertNotEqual(second["token"], preview["token"])
        self.assertEqual(
            c.post(other + "/commit?token=" + preview["token"]).status_code, 409
        )
        self.assertEqual(preview["counts"]["create"], 1)
        self.assertEqual(c.get("/v1/candidates?q=sheet").json(), [])
        c.post(
            "/v1/candidates",
            json=dict(name="Another", email="new@local.org", source="Test"),
        )

        def commit(p, t):
            return c.post(p + "/commit?token=" + t)

        self.assertEqual(commit(path, preview["token"]).status_code, 409)
        t = c.post(path + "/preview", json=config).json()["token"]
        self.assertEqual(commit(path, t).status_code, 200)
        self.assertEqual(commit(path, t).status_code, 409)
        self.assertEqual(c.get(path + "/source").content, raw)
        self.assertEqual(self.session("Other").get(path + "/source").status_code, 404)
        s["C3"] = "Edited"
        path, config = upload(tracker.dump(w))
        config["direction"] = "sync"
        preview = c.post(path + "/preview", json=config).json()
        self.assertEqual(preview["counts"]["conflict"], 1)
        self.assertEqual(commit(path, preview["token"]).status_code, 200)
        out = tracker.read(c.get(path + "/output").content)
        self.assertEqual(out["Keep"]["A1"].value, "Unchanged")
        self.assertEqual(out.active["C3"].value, "Edited")
        self.assertEqual(out.active["D3"].value, "Keep me")
        self.assertEqual(out.active["E4"].value, "=A4")
        self.assertTrue(out.active["A4"].font.bold)
        config["resolutions"] = {"3:company": "replace"}
        actions, output = tracker.plan(
            tracker.dump(w),
            [
                dict(
                    name="Workbook Test",
                    email="sheet@example.org",
                    company="Acme",
                    id="one",
                )
            ],
            **config,
        )
        self.assertEqual(tracker.read(output).active["C3"].value, "Acme")
        self.assertTrue(tracker.safe("=1+1").startswith("'"))


class ScannerProtocol(unittest.TestCase):
    def test_transport(self):
        with (
            patch.dict(m.os.environ, TV_SCAN_ENGINE=""),
            patch.object(m.intake.socket, "create_connection") as connect,
        ):
            sock = connect.return_value.__enter__.return_value
            sock.recv.side_effect = [
                b"stream: ",
                b"OK\0",
                b"stream: blocked FOUND\0",
                b"",
            ]
            m.intake.scan(b"test")
            with self.assertRaises(ValueError):
                m.intake.scan(b"blocked")
            with self.assertRaises(OSError):
                m.intake.scan(b"unknown")

    def test_smtp(self):
        with (
            patch.dict(
                m.os.environ,
                TV_SMTP_HOST="mail.invalid",
                TV_MAIL_FROM="noreply@example.org",
                TV_SMTP_USER="",
            ),
            patch.object(m.smtplib, "SMTP") as server,
        ):
            m.dispatch("demo@example.org", "test", "synthetic")
            smtp = server.return_value.__enter__.return_value
            smtp.starttls.assert_called_once()
            self.assertEqual(
                smtp.send_message.call_args.args[0]["To"], "demo@example.org"
            )
            smtp.starttls.side_effect = OSError()
            with self.assertRaises(m.HTTPException):
                m.dispatch("demo@example.org", "test", "synthetic")
            smtp.send_message.assert_called_once()

    def test_model_contract(self):
        with (
            patch.dict(m.os.environ, TV_LOCAL_MODEL="fixture"),
            patch.object(m.intake.http.client, "HTTPConnection") as conn,
        ):
            client = conn.return_value
            res = client.getresponse.return_value
            res.status = 200
            res.read.return_value = m.json.dumps(
                {
                    "response": m.json.dumps(
                        {
                            "frameworks": "FastAPI",
                            "company": "Invented",
                            "notice_period": "Python",
                            "arbitrary": "FastAPI",
                        }
                    )
                }
            ).encode()
            parsed = m.intake.parse("Python and FastAPI")
            body = m.json.loads(client.request.call_args.args[2])
            self.assertEqual(len(body["format"]["properties"]), 66)
            self.assertEqual(
                [f["field"] for f in parsed["fields"] if f["method"] == "local-v2"],
                ["frameworks"],
            )
            self.assertIn("notice_period", parsed["unknown"])
