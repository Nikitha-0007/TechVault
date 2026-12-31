"""Shared fixtures for ATS tests. All data is synthetic."""

import logging
import secrets
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import main as m

ROLES = ["Admin", "Recruiter", "Management", "Bench", "Vendor"]

PEOPLE = {
    "Asha Verma": dict(title="Senior Python Developer", company="Acme Soft", location="Bengaluru", total_experience="6 years",
                       primary_skills="Python, Django, PostgreSQL, AWS, Docker, Kubernetes", degree="B.Tech", notice_period="30 days",
                       certifications="AWS Certified Solutions Architect", summary="Built REST APIs and data platforms on AWS"),
    "Ravi Kumar": dict(title="Python Engineer", company="Beta Labs", location="Hyderabad", total_experience="4 years",
                       primary_skills="Python, Flask, MySQL, Docker", degree="B.E.", notice_period="Immediate",
                       summary="Backend services and automation"),
    "Meera Nair": dict(title="Java Developer", company="Gamma Tech", location="Pune", total_experience="7 years",
                       primary_skills="Java, Spring Boot, Oracle, Jenkins", degree="M.Tech", notice_period="60 days",
                       summary="Enterprise banking applications"),
    "Sanjay Rao": dict(title="Frontend Developer", company="Delta Web", location="Chennai", total_experience="3 years",
                       primary_skills="JavaScript, React, HTML, CSS", degree="BCA"),
    "Divya Iyer": dict(title="Senior Backend Engineer", company="Epsilon", location="Bengaluru", total_experience="9 years",
                       primary_skills="Python, Django, PostgreSQL, AWS, Kafka, Docker", degree="M.Tech",
                       summary="Led platform engineering; mentoring juniors"),
    "Kiran Das": dict(title="", company="", location="", total_experience="", primary_skills=""),  # almost empty profile
}

JD = """Senior Python Developer
Location: Bangalore
Full-time role, 5-8 years of experience.
Requirements:
- Strong Python, Django and PostgreSQL
- AWS and Docker experience
- B.Tech or equivalent
Nice to have:
- Kubernetes, Kafka
Notice period up to 45 days.
"""


class AtsCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = tmp.name
        cls.enterClassContext(patch.object(m, "db", m.os.getenv("TV_TEST_PG", m.Path(tmp.name) / "ats.db")))
        cls.enterClassContext(patch.dict(m.os.environ, TV_SMTP_HOST="", TV_S3_BUCKET="", TV_LOCAL_MODEL="", TV_SCAN_ENGINE="",
                                         TV_EMBEDDER="hash", TV_LLM_PROVIDER="none", TV_DATA_DIR=tmp.name + "/var",
                                         TECHVAULT_KEY=m.Fernet.generate_key().decode()))
        cls.password = secrets.token_urlsafe()
        if m.os.getenv("TV_TEST_PG"):  # scratch PostgreSQL cluster only: start every class from empty tables (keeps schema_history)
            m.initialize()
            with m.transaction() as c:
                names = [r["tablename"] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'schema_history'").fetchall()]
                c.execute("TRUNCATE " + ",".join(names) + " CASCADE")
        for role in ROLES:
            m.provision("first", role + "@example.org", cls.password, role)
        m.provision("second", "Other@example.org", cls.password, "Admin")
        import ai_provider
        ai_provider.reset_embedder()
        logging.getLogger("techvault").setLevel(logging.WARNING)

    def client(self):
        return TestClient(m.app, base_url="http://127.0.0.1", headers={"x-techvault": "1"})

    def session(self, user="Recruiter"):
        c = self.client()
        email = user + "@example.org"
        with patch.object(m, "deliver") as send:
            self.assertEqual(c.post("/v1/login", json=dict(email=email, password=self.password)).status_code, 200)
            code = send.call_args.args[0]
        self.assertEqual(c.post("/v1/verify", json=dict(email=email, code=code)).status_code, 200)
        return c

    def add_candidate(self, c, name, fields=None, email=None):
        email = email or name.lower().replace(" ", ".") + "@example.org"
        r = c.post("/v1/candidates", json=dict(name=name, email=email, source="Synthetic"))
        self.assertEqual(r.status_code, 201, r.text)
        key = r.json()["id"]
        corrections = {k: v for k, v in (fields or {}).items() if v}
        r = c.post(f"/v1/candidates/{key}", json=dict(revision=0, state="Available", corrections=corrections, consent="Granted"))
        self.assertEqual(r.status_code, 200, r.text)
        return key

    def seed_people(self, c):
        cls = type(self)
        if getattr(cls, "_people", None) is None:  # one synthetic corpus per test class
            cls._people = {name: self.add_candidate(c, name, fields) for name, fields in PEOPLE.items()}
        return cls._people

    def create_job(self, c, text=JD, status="Open"):
        parsed = c.post("/v1/ats/jobs/parse", json=dict(text=text))
        self.assertEqual(parsed.status_code, 200, parsed.text)
        r = c.post("/v1/ats/jobs", json=dict(spec=parsed.json()["spec"], status=status))
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()
