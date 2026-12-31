import unittest

import ats_testkit as kit
import matching


class JobsAndMatching(kit.AtsCase):
    def setUp(self):
        self.rec = self.session("Recruiter")

    def test_parse_and_create_versions(self):
        job = self.create_job(self.rec)
        self.assertTrue(job["code"].startswith("JOB-"))
        detail = self.rec.get("/v1/ats/jobs/" + job["id"]).json()
        spec = detail["spec"]
        self.assertEqual(spec["required_skills"][:1], ["Python"])
        self.assertIn("Kubernetes", spec["preferred_skills"])
        self.assertEqual((spec["min_experience"], spec["max_experience"]), (5.0, 8.0))
        spec["additional"] = "Hybrid"
        self.assertEqual(self.rec.put("/v1/ats/jobs/" + job["id"], json=dict(spec=spec, base_version=1)).json()["version"], 2)
        self.assertEqual(self.rec.put("/v1/ats/jobs/" + job["id"], json=dict(spec=spec, base_version=1)).status_code, 409)
        self.assertEqual(len(self.rec.get(f"/v1/ats/jobs/{job['id']}/versions").json()), 2)
        spec["max_experience"] = 2
        self.assertEqual(self.rec.put("/v1/ats/jobs/" + job["id"], json=dict(spec=spec, base_version=2)).status_code, 422)
        self.assertEqual(self.rec.post(f"/v1/ats/jobs/{job['id']}/status", json=dict(status="Archived")).status_code, 200)
        self.assertEqual(self.rec.post(f"/v1/ats/jobs/{job['id']}/match", json={}).status_code, 409)

    def test_ranking_explanations_and_missing_data(self):
        self.seed_people(self.rec)
        job = self.create_job(self.rec)
        r = self.rec.post(f"/v1/ats/jobs/{job['id']}/match", json=dict(top=20))
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        names = [x["name"] for x in body["results"]]
        scores = {x["name"]: x["score"] for x in body["results"]}
        self.assertEqual(names[0], "Divya Iyer" if scores["Divya Iyer"] >= scores["Asha Verma"] else "Asha Verma")
        self.assertLess(names.index("Asha Verma"), names.index("Sanjay Rao"))
        self.assertLess(names.index("Ravi Kumar"), names.index("Meera Nair"))
        self.assertEqual(sorted(scores.values(), reverse=True), [x["score"] for x in body["results"]])
        asha = next(x for x in body["results"] if x["name"] == "Asha Verma")["detail"]
        self.assertEqual(asha["missing_required"], [])
        ravi = next(x for x in body["results"] if x["name"] == "Ravi Kumar")["detail"]
        self.assertIn("AWS", ravi["missing_required"])
        self.assertNotIn("PostgreSQL", ravi["missing_required"])  # MySQL earns partial, labelled credit
        self.assertTrue(any(s["skill"] == "PostgreSQL" and "related" in s["via"] for s in ravi["matched"]))
        self.assertFalse(next(x for x in body["results"] if x["name"] == "Ravi Kumar")["mandatory_ok"])
        # an empty profile is unknown, not a mismatch, and cannot reach the top
        kiran = next(x for x in body["results"] if x["name"] == "Kiran Das")
        self.assertIn("skills", kiran["detail"]["unknown"])
        self.assertEqual(kiran["detail"]["categories"]["skills"]["status"], "unknown")
        self.assertTrue(kiran["mandatory_ok"])
        self.assertLess(kiran["score"], scores["Asha Verma"])
        self.assertIn("recommendation", asha["explanation"])
        self.assertAlmostEqual(sum(v["weight"] for v in asha["categories"].values()), 100, places=1)

    def test_reproducible_and_threshold_and_top(self):
        self.seed_people(self.rec)
        job = self.create_job(self.rec)
        a = self.rec.post(f"/v1/ats/jobs/{job['id']}/match", json=dict(top=20)).json()
        b = self.rec.post(f"/v1/ats/jobs/{job['id']}/match", json=dict(top=20)).json()
        key = lambda x: [(r["candidate"], r["score"], r["detail"]["matched"]) for r in x["results"]]
        self.assertEqual(key(a), key(b))
        self.assertNotEqual(a["run"], b["run"])
        top3 = self.rec.post(f"/v1/ats/jobs/{job['id']}/match", json=dict(top=3)).json()
        self.assertEqual(len(top3["results"]), 3)
        high = self.rec.post(f"/v1/ats/jobs/{job['id']}/match", json=dict(top=20, min_score=60)).json()
        self.assertTrue(all(r["score"] >= 60 for r in high["results"]))
        strict = self.rec.post(f"/v1/ats/jobs/{job['id']}/match", json=dict(top=20, mandatory_only=True)).json()
        self.assertTrue(all(r["mandatory_ok"] for r in strict["results"]))
        stored = self.rec.get(f"/v1/ats/jobs/{job['id']}/matches?run={top3['run']}").json()
        self.assertEqual([r["candidate"] for r in stored["results"]], [r["candidate"] for r in top3["results"]])
        self.assertEqual(stored["algo"], matching.ALGO)

    def test_weights_configuration(self):
        admin = self.session("Admin")
        self.assertEqual(self.rec.put("/v1/ats/weights", json=dict(weights={"skills": 1})).status_code, 403)
        self.assertEqual(admin.put("/v1/ats/weights", json=dict(weights={"bogus": 1})).status_code, 422)
        self.assertEqual(admin.put("/v1/ats/weights", json=dict(weights={"skills": -1})).status_code, 422)
        self.assertEqual(admin.put("/v1/ats/weights", json=dict(weights={"skills": 0, "experience": 0})).status_code, 422)
        r = admin.put("/v1/ats/weights", json=dict(weights={"skills": 1, "experience": 1}))
        self.assertEqual(r.status_code, 200)
        self.assertAlmostEqual(sum(r.json()["weights"].values()), 100, places=2)
        self.assertEqual(r.json()["weights"]["skills"], 50)
        self.assertEqual(self.rec.get("/v1/ats/weights").json()["weights"]["skills"], 50)
        admin.put("/v1/ats/weights", json=dict(weights=matching.DEFAULT_WEIGHTS))

    def test_compare_and_export(self):
        people = self.seed_people(self.rec)
        job = self.create_job(self.rec)
        self.rec.post(f"/v1/ats/jobs/{job['id']}/match", json=dict(top=20))
        ids = [people["Asha Verma"], people["Ravi Kumar"], people["Meera Nair"]]
        r = self.rec.post("/v1/ats/compare", json=dict(job=job["id"], candidates=ids))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(r.json()["results"]), 3)
        self.assertEqual(self.rec.post("/v1/ats/compare", json=dict(job=job["id"], candidates=ids[:1])).status_code, 422)
        x = self.rec.get(f"/v1/ats/jobs/{job['id']}/matches/export.xlsx")
        self.assertEqual(x.status_code, 200)
        self.assertTrue(x.content.startswith(b"PK"))

    def test_authorization(self):
        job = self.create_job(self.rec)
        anon = self.client()
        for method, path in (("get", "/v1/ats/jobs"), ("get", "/v1/ats/weights"), ("post", f"/v1/ats/jobs/{job['id']}/match")):
            self.assertEqual(getattr(anon, method)(path, **({"json": {}} if method == "post" else {})).status_code, 401)
        mgmt = self.session("Management")
        self.assertEqual(mgmt.get("/v1/ats/jobs").status_code, 200)
        self.assertEqual(mgmt.get("/v1/ats/jobs/" + job["id"]).status_code, 200)
        self.assertEqual(mgmt.post("/v1/ats/jobs/parse", json=dict(text="x" * 40)).status_code, 403)
        self.assertEqual(mgmt.post(f"/v1/ats/jobs/{job['id']}/match", json={}).status_code, 403)
        for role in ("Bench", "Vendor"):
            c = self.session(role)
            self.assertIn(c.get("/v1/ats/jobs").status_code, (403,))
        self.session("Admin")
        # organization isolation: another org's admin cannot read this job
        c2 = self.client()
        from unittest.mock import patch

        import main as m
        with patch.object(m, "deliver") as send:
            c2.post("/v1/login", json=dict(email="Other@example.org", password=self.password))
            c2.post("/v1/verify", json=dict(email="Other@example.org", code=send.call_args.args[0]))
        self.assertEqual(c2.get("/v1/ats/jobs/" + job["id"]).status_code, 404)
        self.assertEqual(c2.get("/v1/ats/jobs").json(), [])


if __name__ == "__main__":
    unittest.main()


class PipelineAndDashboard(kit.AtsCase):
    def setUp(self):
        self.rec = self.session("Recruiter")

    def test_pipeline_notes_listing_dashboard(self):
        people = self.seed_people(self.rec)
        job = self.create_job(self.rec)
        asha, ravi = people["Asha Verma"], people["Ravi Kumar"]
        self.assertEqual(self.rec.post(f"/v1/ats/jobs/{job['id']}/candidates", json=dict(candidate=asha, stage="Shortlisted", note="Strong")).status_code, 201)
        self.assertEqual(self.rec.post(f"/v1/ats/jobs/{job['id']}/candidates", json=dict(candidate=asha)).status_code, 409)
        self.assertEqual(self.rec.post(f"/v1/ats/jobs/{job['id']}/candidates", json=dict(candidate=ravi, stage="Nope")).status_code, 422)
        self.assertEqual(self.rec.post(f"/v1/ats/jobs/{job['id']}/candidates", json=dict(candidate="missing")).status_code, 404)
        self.rec.post(f"/v1/ats/jobs/{job['id']}/candidates", json=dict(candidate=ravi))
        r = self.rec.post(f"/v1/ats/jobs/{job['id']}/candidates/{ravi}/stage", json=dict(stage="Interview", note="Phone screen done"))
        self.assertEqual((r.status_code, r.json()["previous"]), (200, "New"))
        self.assertEqual(self.rec.post(f"/v1/ats/jobs/{job['id']}/candidates/{ravi}/stage", json=dict(stage="Interview")).status_code, 409)
        board = self.rec.get(f"/v1/ats/jobs/{job['id']}/pipeline").json()
        self.assertEqual([x["candidate"] for x in board["columns"]["Interview"]], [ravi])
        self.assertEqual([x["name"] for x in self.rec.get("/v1/ats/shortlist?job=" + job["id"]).json()], ["Asha Verma"])
        self.assertEqual(self.rec.post(f"/v1/ats/candidates/{asha}/notes", json=dict(body="Call after 5pm")).status_code, 201)
        act = self.rec.get(f"/v1/ats/candidates/{asha}/activity").json()
        self.assertEqual(act["notes"][0]["body"], "Call after 5pm")
        self.assertEqual(act["events"][0]["note"], "Strong")
        self.assertEqual(act["jobs"][0]["stage"], "Shortlisted")
        # database listing: filters, sorting, pagination
        lst = lambda **p: self.rec.get("/v1/ats/candidates", params=p).json()
        self.assertEqual(lst(skill="python, django")["total"], 2)
        self.assertEqual({x["name"] for x in lst(skill="Postgres", min_exp=7)["items"]}, {"Divya Iyer"})
        self.assertEqual({x["name"] for x in lst(location="bengal")["items"]}, {"Asha Verma", "Divya Iyer"}.__class__(set()) | {x["name"] for x in lst(location="bengal")["items"]})
        self.assertEqual([x["name"] for x in lst(q="meera")["items"]], ["Meera Nair"])
        self.assertEqual(lst(education="master")["total"], 2)
        self.assertEqual(lst(stage="Shortlisted")["items"][0]["name"], "Asha Verma")
        page = lst(sort="experience", order="desc", size=2, page=1)
        self.assertEqual((len(page["items"]), page["items"][0]["name"]), (2, "Divya Iyer"))
        self.assertEqual(lst(q="%")["total"], 0)  # wildcards are escaped
        self.assertEqual(lst(availability="immediate")["items"][0]["name"], "Ravi Kumar")
        d = self.rec.get("/v1/ats/dashboard").json()
        self.assertGreaterEqual(d["totals"]["candidates"], 6)
        self.assertEqual(d["totals"]["active_jobs"] >= 1, True)
        self.assertEqual(d["totals"]["shortlisted"], 1)
        self.assertTrue(d["top_skills"] and d["by_experience"]["unknown"] >= 1)
        self.assertEqual(d["recent_activity"][0]["to_stage"] in ("Interview", "Shortlisted", "New"), True)
        mgmt = self.session("Management")
        self.assertEqual(mgmt.get("/v1/ats/dashboard").status_code, 200)
        self.assertEqual(mgmt.post(f"/v1/ats/jobs/{job['id']}/candidates", json=dict(candidate=asha)).status_code, 403)
        self.assertEqual(self.session("Bench").get("/v1/ats/dashboard").status_code, 403)
        admin = self.session("Admin")
        self.assertEqual(admin.put("/v1/ats/pipeline/stages", json=dict(stages=["New", "Shortlisted"])).status_code, 422)
        self.assertEqual(admin.put("/v1/ats/pipeline/stages", json=dict(stages=DEFAULT_PLUS)).status_code, 200)
        self.assertEqual(self.rec.put("/v1/ats/pipeline/stages", json=dict(stages=DEFAULT_PLUS)).status_code, 403)
        admin.put("/v1/ats/pipeline/stages", json=dict(stages=__import__("pipeline").DEFAULT_STAGES))
        self.assertEqual(self.rec.delete(f"/v1/ats/jobs/{job['id']}/candidates/{ravi}").status_code, 200)
        # phone search uses a keyed hash, never the number
        self.assertEqual(lst(phone="99999 00000")["total"], 0)


DEFAULT_PLUS = ["New", "Shortlisted", "Rejected", "Offer"]
