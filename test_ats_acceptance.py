"""End-to-end acceptance scenario on synthetic data only.

Recruiter uploads 10 synthetic resumes (txt, docx, rtf) -> worker extracts -> approved into the database ->
master workbook sync -> search -> job created from a JD -> AI/rule parse -> match and rank -> compare ->
shortlist -> external sourcing links + manual import -> activity recorded -> admin monitors.
Runs against the real HTTP app and the real worker; only the antivirus scan is stubbed (no scanner in CI).
"""
import io
import unittest
from unittest.mock import patch

import openpyxl

import main as m
import worker
from ats_testkit import AtsCase

ROLES = {
    "Asha Verma": ("Senior Python Developer", "Acme Systems", 6, "Python, Django, PostgreSQL, AWS, Docker, REST API", "Bengaluru", "B.Tech Computer Science"),
    "Divya Iyer": ("Backend Engineer", "Northwind Labs", 8, "Python, FastAPI, PostgreSQL, AWS, Kubernetes, Docker", "Bengaluru", "M.Tech Computer Science"),
    "Ravi Kumar": ("Software Engineer", "Globex", 4, "Python, Flask, MySQL, Docker, Git", "Hyderabad", "B.E. Information Technology"),
    "Meera Nair": ("Java Developer", "Initech", 5, "Java, Spring Boot, MySQL, Hibernate, Maven", "Pune", "B.Tech Computer Science"),
    "Sanjay Rao": ("Frontend Developer", "Umbrella Web", 3, "JavaScript, React, HTML, CSS, TypeScript", "Chennai", "B.Sc Computer Science"),
    "Kavya Menon": ("Data Engineer", "Vandelay Data", 5, "Python, SQL, Spark, Airflow, AWS", "Bengaluru", "M.Sc Statistics"),
    "Arjun Das": ("DevOps Engineer", "Hooli Cloud", 7, "AWS, Terraform, Kubernetes, Docker, Jenkins, Linux", "Pune", "B.E. Electronics"),
    "Nisha Pillai": ("QA Engineer", "Stark Testing", 4, "Selenium, Java, TestNG, JIRA, SQL", "Kochi", "B.Tech Information Technology"),
    "Rohit Sharma": ("Python Developer", "Wayne Digital", 2, "Python, Django, SQL, Git", "Bengaluru", "B.Tech Computer Science"),
    "Tara Joseph": ("Project Manager", "Soylent Corp", 10, "Agile, Scrum, JIRA, Stakeholder Management", "Mumbai", "MBA"),
}
JD = """Senior Python Backend Developer
We need a backend developer with 5-8 years of experience.
Required skills: Python, Django, PostgreSQL, REST API.
Preferred: AWS, Docker.
Location: Bengaluru. Education: B.Tech / B.E. in Computer Science.
Notice period up to 60 days. Full-time."""


def resume(name, title, company, years, skills, city, edu):
    return (f"{name}\n{name.split()[0].lower()}.{name.split()[1].lower()}@example.org\n{city}\n\n"
            f"Summary\n{title} with {years} years of experience.\n\nExperience\n{title}, {company}\n2019 - Present\n"
            f"Built and maintained services using {skills}.\n\nSkills\n{skills}\n\nEducation\n{edu}\n")


def as_docx(text):
    import docx
    d = docx.Document()
    for line in text.split("\n"):
        d.add_paragraph(line)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def as_rtf(text):
    return ("{\\rtf1\\ansi\\deff0 {\\fonttbl{\\f0 Arial;}}\\f0\\fs22 " + text.replace("\n", "\\par\n") + "}").encode()


class Acceptance(AtsCase):
    def test_full_recruiter_journey(self):
        rec, admin = self.session("Recruiter"), self.session("Admin")

        # 1-2. upload 10 résumés in three formats; worker extracts them
        names = list(ROLES)
        for i, name in enumerate(names):
            text = resume(name, *ROLES[name])
            ext, blob = [("txt", text.encode()), ("docx", as_docx(text)), ("rtf", as_rtf(text))][i % 3]
            r = rec.post(f"/v1/uploads?name={name.replace(' ', '_')}.{ext}", content=blob)
            self.assertEqual(r.status_code, 202, r.text)
        with patch.object(m.intake, "scan"):
            n = 0
            while worker.process():
                n += 1
                self.assertLess(n, 40)
        self.assertEqual(n, 10)
        uploads = {u["filename"]: u for u in rec.get("/v1/uploads").json()}
        self.assertEqual(len(uploads), 10)
        failed = [u["filename"] for u in uploads.values() if u["status"] not in ("review", "processed", "done", "ready")]
        self.assertEqual(failed, [], uploads)

        # 3. master workbook (synthetic) configured by the admin BEFORE approval so auto-sync runs
        self.assertEqual(admin.post("/v1/ats/excel/master/synthetic").status_code, 201)

        # 4. approve into the database
        ids = {}
        for name in names:
            u = uploads[name.replace(" ", "_") + "." + ["txt", "docx", "rtf"][names.index(name) % 3]]
            r = rec.post(f"/v1/uploads/{u['id']}/approve", json=dict(name=name, email=name.lower().replace(" ", ".") + "@example.org"))
            self.assertEqual(r.status_code, 200, r.text)
            ids[name] = r.json()["id"]

        # 5. excel sync (append-only, deduplicated)
        r = rec.post("/v1/ats/excel/sync")
        self.assertEqual(r.status_code, 200, r.text)
        st = admin.get("/v1/ats/excel").json()
        self.assertEqual(st["counts"]["synced"], 10, st)
        self.assertEqual(st["counts"]["failed"], 0)
        self.assertEqual(rec.post("/v1/ats/excel/sync").json()["appended"], 0)  # idempotent
        wb = openpyxl.load_workbook(io.BytesIO(admin.get("/v1/ats/excel/download").content))
        text = "\n".join(str(c.value) for row in wb.active.iter_rows() for c in row if c.value)
        self.assertIn("asha.verma@example.org", text)

        # 6. search the candidate database
        found = rec.get("/v1/ats/candidates?skill=Python&refresh=1").json()
        self.assertGreaterEqual(found["total"], 4, found)
        got = {x["name"] for x in found["items"]}
        self.assertTrue({"Asha Verma", "Divya Iyer"} <= got, got)
        self.assertNotIn("Meera Nair", got)  # a Java developer does not list Python
        self.assertEqual(rec.get("/v1/ats/candidates?q=tara.joseph").json()["total"], 1)

        # 7-9. job from JD, parse, match, rank
        job = self.create_job(rec, JD)
        spec = rec.get(f"/v1/ats/jobs/{job['id']}").json()["spec"]
        self.assertIn("Python", spec["required_skills"])
        run = rec.post(f"/v1/ats/jobs/{job['id']}/match", json=dict(top=10)).json()
        order = [x["name"] for x in run["results"]]
        self.assertEqual(run["evaluated"], 10)
        self.assertIn(order[0], ("Asha Verma", "Divya Iyer"), order)
        self.assertLess(order.index("Asha Verma"), order.index("Meera Nair"))
        self.assertLess(order.index("Asha Verma"), order.index("Tara Joseph"))
        top = run["results"][0]
        self.assertTrue(top["detail"]["matched"] and top["detail"]["explanation"])

        # 10. compare, 11. shortlist
        cmp = rec.post("/v1/ats/compare", json=dict(job=job["id"], candidates=[ids["Asha Verma"], ids["Divya Iyer"], ids["Ravi Kumar"]]))
        self.assertEqual(cmp.status_code, 200, cmp.text)
        self.assertEqual(len(cmp.json()["results"]), 3)
        for who in ("Asha Verma", "Divya Iyer"):
            self.assertEqual(rec.post(f"/v1/ats/jobs/{job['id']}/candidates", json=dict(candidate=ids[who], stage="Shortlisted")).status_code, 201)
        sl = rec.get(f"/v1/ats/shortlist?job={job['id']}").json()
        self.assertEqual({x["name"] for x in sl}, {"Asha Verma", "Divya Iyer"})
        self.assertEqual(rec.post(f"/v1/ats/candidates/{ids['Asha Verma']}/notes", json=dict(body="Synthetic: strong Django depth")).status_code, 201)

        # 12-13. external sourcing: honest status + links, no fabricated results, manual import
        ext = rec.post(f"/v1/ats/jobs/{job['id']}/external/search", json=dict(limit=10)).json()
        self.assertEqual(ext["results"], [])
        by_id = {p["id"]: p for p in ext["platforms"]}
        self.assertFalse(by_id["linkedin"]["functional"])
        self.assertTrue(by_id["linkedin"]["links"])
        imp = rec.post("/v1/ats/external/import", json=dict(job=job["id"], platform="referral", profile_url="https://example.org/profile/synthetic-1",
                                                          name="Synthetic Referral", skills=["Python", "Django"], experience_years=5,
                                                          basis="Synthetic referral shared with consent for the test"))
        self.assertEqual(imp.status_code, 201, imp.text)
        listed = rec.get(f"/v1/ats/jobs/{job['id']}/external").json()
        self.assertEqual(listed["origin"], "external")
        saved = rec.post(f"/v1/ats/external/{imp.json()['id']}/save")
        self.assertEqual(saved.status_code, 200, saved.text)

        # 14. activity recorded
        act = rec.get(f"/v1/ats/candidates/{ids['Asha Verma']}/activity").json()
        self.assertTrue(any(e["to_stage"] == "Shortlisted" for e in act["events"]))
        self.assertEqual(len(act["notes"]), 1)
        self.assertTrue(act["matches"])

        # 15. admin monitoring
        dash = admin.get("/v1/ats/dashboard").json()
        self.assertGreaterEqual(dash["totals"]["candidates"], 11)
        self.assertEqual(dash["totals"]["shortlisted"], 2)
        self.assertEqual(dash["totals"]["active_jobs"], 1)
        status = admin.get("/v1/system/status")
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()["components"]["database"]["status"], "ready")
        self.assertEqual(rec.get("/v1/system/status").status_code, 403)
        self.assertEqual(self.client().get("/health").status_code, 200)


if __name__ == "__main__":
    unittest.main()
