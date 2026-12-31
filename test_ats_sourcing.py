import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import ats_testkit as kit
import sourcing

STATE = dict(mode="ok", calls=0, key="secret-key")
RESULTS = [
    dict(id="p1", name="Nisha Patel", headline="Senior Python Developer", skills=["Python", "Django", "PostgreSQL", "AWS", "Docker"],
         location="Bengaluru", experience_years=6, profile_url="https://provider.example/p/p1", contact=dict(email="nisha.p@example.org")),
    dict(id="p2", name="Omar Ali", headline="Java Developer", skills=["Java", "Spring Boot"], location="Pune", experience_years=5,
         profile_url="https://provider.example/p/p2"),
    dict(id="p3", name="No Source", headline="Python Developer", skills=["Python"]),  # no profile_url: must be dropped
]


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        STATE["calls"] += 1
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.headers.get("Authorization") != "Bearer " + STATE["key"]:
            return self.reply(401, {})
        mode = STATE["mode"]
        if mode == "down":
            return self.reply(500, {})
        if mode == "flaky" and STATE["calls"] % 2 == 1:
            self.send_response(429)
            self.send_header("Retry-After", "0")
            self.end_headers()
            return
        self.reply(200, {"results": RESULTS})

    def reply(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class Sourcing(kit.AtsCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server = HTTPServer(("127.0.0.1", 0), Provider)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/api"
        cls.enterClassContext(patch.dict("os.environ", TV_SOURCING_ALLOW_PRIVATE="1", TV_SOURCING_ALLOW_INSECURE="1"))

    def setUp(self):
        self.admin, self.rec = self.session("Admin"), self.session("Recruiter")
        sourcing._buckets.clear()
        STATE.update(mode="ok", calls=0)

    def connect(self, allow_save=False):
        r = self.admin.put("/v1/ats/sourcing/platforms/licensed_api", json=dict(enabled=True, label="Test provider", base_url=self.url,
                                                                             api_key="secret-key", allow_save=allow_save))
        self.assertEqual(r.status_code, 200, r.text)
        t = self.admin.post("/v1/ats/sourcing/platforms/licensed_api/test")
        self.assertEqual(t.json()["status"], "Connected", t.text)

    def test_platform_statuses_are_honest(self):
        # a fresh organization: nothing is claimed to work
        self.admin.put("/v1/ats/sourcing/platforms/licensed_api", json=dict(enabled=False))
        info = {p["id"]: p for p in self.rec.get("/v1/ats/sourcing/platforms").json()["platforms"]}
        self.assertEqual(info["linkedin"]["status"], "Partner Access Required")
        self.assertEqual(info["naukri"]["status"], "Partner Access Required")
        self.assertEqual(info["internshala"]["status"], "Not Supported")
        self.assertEqual(info["wellfound"]["status"], "Not Supported")
        self.assertEqual(info["licensed_api"]["status"], "Available")
        self.assertFalse(any(p["functional"] for p in info.values()))
        job = self.create_job(self.rec)
        r = self.rec.post(f"/v1/ats/jobs/{job['id']}/external/search", json={}).json()
        self.assertEqual(r["results"], [])  # never fabricated
        self.assertIn("linkedin.com/search/results/people", next(p for p in r["platforms"] if p["id"] == "linkedin")["links"][0]["url"])
        self.assertIn("Python", r["criteria"]["boolean"])
        self.assertEqual(self.session("Management").post(f"/v1/ats/jobs/{job['id']}/external/search", json={}).status_code, 403)
        self.assertEqual(self.session("Management").get("/v1/ats/sourcing/platforms").status_code, 200)

    def test_configuration_rules(self):
        body = dict(enabled=True, base_url=self.url, api_key="k")
        self.assertEqual(self.rec.put("/v1/ats/sourcing/platforms/licensed_api", json=body).status_code, 403)
        self.assertEqual(self.admin.put("/v1/ats/sourcing/platforms/linkedin", json=body).status_code, 422)
        self.assertEqual(self.admin.put("/v1/ats/sourcing/platforms/licensed_api", json=dict(enabled=True, base_url="ftp://x")).status_code, 422)
        self.assertEqual(self.admin.put("/v1/ats/sourcing/platforms/licensed_api", json=dict(enabled=True, base_url="http://169.254.169.254/latest")).status_code, 422)
        with patch.dict("os.environ", TV_SOURCING_ALLOW_PRIVATE="0"):
            self.assertEqual(self.admin.put("/v1/ats/sourcing/platforms/licensed_api", json=body).status_code, 422)
        r = self.admin.put("/v1/ats/sourcing/platforms/licensed_api", json=dict(enabled=True, base_url=self.url))
        self.assertEqual(r.json()["status"], "Authentication Required")
        STATE["key"], bad = "secret-key", self.admin.put("/v1/ats/sourcing/platforms/licensed_api", json=dict(enabled=True, base_url=self.url, api_key="wrong"))
        self.assertEqual(bad.status_code, 200)
        self.assertNotEqual(self.admin.post("/v1/ats/sourcing/platforms/licensed_api/test").json()["status"], "Connected")
        self.assertNotIn("wrong", json.dumps(self.rec.get("/v1/ats/sourcing/platforms").json()))  # secrets never returned

    def test_search_scores_stages_and_drops_unsourced(self):
        self.connect()
        job = self.create_job(self.rec)
        r = self.rec.post(f"/v1/ats/jobs/{job['id']}/external/search", json=dict(limit=10)).json()
        self.assertEqual({x["name"] for x in r["results"]}, {"Nisha Patel", "Omar Ali"})
        r["results"].sort(key=lambda x: -x["score"])
        self.assertTrue(all(x["profile_url"].startswith("https://provider.example/") and x["source"] == "licensed_api" for x in r["results"]))
        self.assertGreater(r["results"][0]["score"], r["results"][1]["score"])
        self.assertEqual(r["results"][0]["contact"]["email"], "nisha.p@example.org")
        self.assertTrue(any("ignored" in e["message"] for e in r["errors"]))
        self.assertIn("Django", [s["skill"] for s in r["results"][0]["detail"]["matched"]])
        listed = self.rec.get(f"/v1/ats/jobs/{job['id']}/external").json()
        self.assertGreaterEqual(len(listed["results"]), 1)
        self.assertEqual(listed["origin"], "external")
        fresh = next(x for x in r["results"] if not x["already_saved"])
        self.assertEqual(self.rec.post(f"/v1/ats/external/{fresh['id']}/save").status_code, 403)  # licence flag off

    def test_retry_failure_and_rate_limit(self):
        self.connect()
        job = self.create_job(self.rec)
        STATE.update(mode="flaky", calls=0)
        r = self.rec.post(f"/v1/ats/jobs/{job['id']}/external/search", json={}).json()
        self.assertEqual(len(r["results"]), 2)  # first call was 429, retried
        STATE.update(mode="down")
        r = self.rec.post(f"/v1/ats/jobs/{job['id']}/external/search", json={}).json()
        self.assertEqual(r["results"], [])
        self.assertIn("unavailable", r["errors"][0]["message"].lower())
        STATE.update(mode="ok")
        sourcing._buckets.clear()
        for _ in range(10):
            self.rec.post(f"/v1/ats/jobs/{job['id']}/external/search", json={})
        limited = self.rec.post(f"/v1/ats/jobs/{job['id']}/external/search", json={}).json()
        self.assertIn("Rate limit", limited["errors"][0]["message"])

    def test_save_to_internal_database(self):
        self.connect(allow_save=True)
        job = self.create_job(self.rec)
        r = self.rec.post(f"/v1/ats/jobs/{job['id']}/external/search", json={}).json()
        top = r["results"][0]
        saved = self.rec.post(f"/v1/ats/external/{top['id']}/save")
        self.assertEqual(saved.status_code, 200, saved.text)
        profile = self.rec.get("/v1/candidates/" + saved.json()["candidate"]).json()
        self.assertEqual(profile["name"], "Nisha Patel")
        self.assertTrue(profile["source"].startswith("External: licensed_api"))
        self.assertEqual(self.rec.post(f"/v1/ats/external/{top['id']}/save").status_code, 409)
        listing = self.rec.get("/v1/ats/candidates", params=dict(q="nisha", refresh=True)).json()
        self.assertEqual(listing["items"][0]["name"], "Nisha Patel")
        self.assertEqual(self.rec.delete(f"/v1/ats/external/{top['id']}").status_code, 404)  # saved ones are not purgeable here

    def test_manual_import(self):
        job = self.create_job(self.rec)
        good = dict(job=job["id"], platform="linkedin", profile_url="https://www.linkedin.com/in/example-person", name="Example Person",
                    headline="Python Developer", skills=["python", "django"], location="Pune", experience_years=5, basis="Candidate shared this profile with me by email")
        self.assertEqual(self.rec.post("/v1/ats/external/import", json=dict(good, profile_url="https://evil.example/in/x")).status_code, 422)
        self.assertEqual(self.rec.post("/v1/ats/external/import", json=dict(good, profile_url="http://www.linkedin.com/in/x")).status_code, 422)
        self.assertEqual(self.rec.post("/v1/ats/external/import", json=dict(good, basis="short")).status_code, 422)
        self.assertEqual(self.rec.post("/v1/ats/external/import", json=dict(good, platform="mystery")).status_code, 422)
        r = self.rec.post("/v1/ats/external/import", json=good)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertGreater(r.json()["score"], 0)
        self.assertEqual(self.rec.post("/v1/ats/external/import", json=good).status_code, 409)
        self.assertEqual(self.session("Management").post("/v1/ats/external/import", json=good).status_code, 403)
        saved = self.rec.post(f"/v1/ats/external/{r.json()['id']}/save")
        self.assertEqual(saved.status_code, 200, saved.text)


if __name__ == "__main__":
    unittest.main()
