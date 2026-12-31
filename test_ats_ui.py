"""Static checks for the ATS front end: assets are served and wired, and the script avoids unsafe DOM APIs."""
import re
import unittest
from pathlib import Path

from ats_testkit import AtsCase

ROOT = Path(__file__).parent


class UiAssets(AtsCase):
    def test_script_served_and_wired(self):
        c = self.client()
        r = c.get("/ats.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("javascript", r.headers["content-type"])
        self.assertEqual(r.content, (ROOT / "ats.js").read_bytes())
        self.assertIn("/ats.js", (ROOT / "shell.html").read_text(encoding="utf8"))
        self.assertIn('id=atsHost', (ROOT / "bank.html").read_text(encoding="utf8"))

    def test_no_unsafe_dom_sinks(self):
        src = (ROOT / "ats.js").read_text(encoding="utf8")
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(sink, src, sink)

    def test_every_nav_link_has_a_view(self):
        html = (ROOT / "bank.html").read_text(encoding="utf8")
        keys = re.findall(r'data-ats="(\w+)"', html)
        js = (ROOT / "ats.js").read_text(encoding="utf8")
        views = re.search(r"const VIEWS=\{([^}]*)\}", js).group(1)
        for k in keys:
            self.assertRegex(views, rf"\b{k}\b")
        self.assertGreaterEqual(len(keys), 9)

    def test_session_endpoint_by_role(self):
        self.assertEqual(self.client().get("/v1/ats/session").status_code, 401)
        s = self.session("Recruiter").get("/v1/ats/session").json()
        self.assertTrue(s["read"] and s["write"] and not s["admin"])


class Health(AtsCase):
    def test_ready_reports_only_critical_components(self):
        r = self.client().get("/ready")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(set(r.json()["components"]), {"database", "storage_key"})
        self.assertEqual(r.json()["components"]["database"]["schema_version"], __import__("storage").LATEST)

    def test_system_status_is_admin_only_and_leaks_no_secrets(self):
        self.assertEqual(self.session("Recruiter").get("/v1/system/status").status_code, 403)
        body = self.session("Admin").get("/v1/system/status")
        self.assertEqual(body.status_code, 200)
        text = body.text
        self.assertNotIn(self.password, text)
        self.assertNotIn(__import__("os").environ["TECHVAULT_KEY"], text)


if __name__ == "__main__":
    unittest.main()
