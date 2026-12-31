"""Real-browser smoke test of the ATS pages (Edge, headless) against a throw-away database with synthetic data.

Drives: sign in -> seed via the real API -> open every Recruitment page, create a job from a pasted JD, run matching, open the
explanation, shortlist, compare, open sourcing and Excel pages, and fail on any uncaught page error or console error.
Run:  .local\\release-env\\Scripts\\python.exe check_ats_browser.py   (needs `pip install playwright==1.66.1`; uses installed Edge)
"""
import os
import secrets
import socket
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import sync_playwright

import main as m
from ats_testkit import JD, PEOPLE

with (
    tempfile.TemporaryDirectory() as folder,
    patch.object(m, "db", Path(folder) / "ui.db"),
    patch.dict(os.environ, TV_SMTP_HOST="", TECHVAULT_KEY=m.Fernet.generate_key().decode(), TV_DATA_DIR=str(Path(folder) / "data"),
               TV_EMBEDDER="hash", TV_LLM_PROVIDER="none"),
    patch.object(m, "deliver") as send,
):
    password = secrets.token_urlsafe()
    m.provision("demo", "demo@example.org", password, "Admin")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(m.app, log_level="error"))
        threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True).start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page(viewport=dict(width=1400, height=900))
                page.set_default_timeout(20000)
                problems = []
                page.on("pageerror", lambda e: problems.append("pageerror: " + str(e)))
                # the browser's automatic /favicon.ico request 404s on the existing app (no icon is served); everything else is a failure
                page.on("console", lambda msg: msg.type == "error" and not msg.location.get("url", "").endswith("/favicon.ico") and problems.append("console: " + msg.text + " " + msg.location.get("url", "")))
                page.on("response", lambda r: r.status >= 400 and problems.append(f"http {r.status} {r.request.method} {r.url}"))
                page.goto(f"http://127.0.0.1:{port}/")
                page.fill("#login [name=email]", "demo@example.org")
                page.fill("#login [name=password]", password)
                page.click("#login button")
                page.wait_for_selector("#verify input")
                page.fill("#verify input", send.call_args.args[0])
                page.click("#verify button")
                page.wait_for_selector("#metrics button")

                # seed synthetic candidates through the real API using the browser's own session
                for name, fields in list(PEOPLE.items())[:5]:
                    r = page.request.post(f"http://127.0.0.1:{port}/v1/candidates", data=dict(name=name, email=name.lower().replace(" ", ".") + "@example.org", source="Synthetic"),
                                          headers={"x-techvault": "1"})
                    assert r.status == 201, r.text()
                    cid = r.json()["id"]
                    r = page.request.post(f"http://127.0.0.1:{port}/v1/candidates/{cid}", data=dict(revision=0, state="Available", corrections={k: v for k, v in fields.items() if v}, consent="Granted"),
                                          headers={"x-techvault": "1"})
                    assert r.status == 200, r.text()

                nav = page.locator("#nav a[data-ats]")
                page.locator("#nav a[data-ats]:not([hidden])").nth(8).wait_for()
                assert page.locator("#nav a[data-ats]:not([hidden])").count() == 9

                page.click("a[data-ats=dash]")
                page.wait_for_selector("#atsHost .ats-metric")
                assert "Total candidates" in page.inner_text("#atsHost")

                page.click("a[data-ats=atsdb]")
                page.wait_for_selector("#atsHost .ats-table")
                assert "Asha Verma" in page.inner_text("#atsHost")
                page.fill("#atsHost [name=skill]", "Django")
                page.click("#atsHost .ats-filters button:text('Search')")
                page.wait_for_selector("#atsHost .ats-count:text-is('2 candidates')")
                page.get_by_role("button", name="Open", exact=True).first.click()
                page.wait_for_selector("#atsDrawer[open]")
                assert "Recruitment record" in page.inner_text("#atsDrawer")
                page.keyboard.press("Escape")

                page.click("a[data-ats=jobs]")
                page.get_by_role("button", name="New job requirement").click()
                page.fill("#atsHost textarea[aria-label='Job description text']", JD)
                page.get_by_role("button", name="Extract requirements").click()
                page.wait_for_selector("#atsHost .ats-note:has-text('Extracted with')")
                page.get_by_role("button", name="Create job").click()
                page.wait_for_selector("#atsHost .ats-table td:has-text('JOB-0001')")

                page.click("a[data-ats=matching]")
                page.wait_for_selector("#atsHost select")
                page.get_by_role("button", name="Run matching").click()
                page.wait_for_selector("#atsHost .ats-table .ats-bar")
                assert "Asha Verma" in page.inner_text("#atsHost")
                page.get_by_role("button", name="Why this score").first.click()
                page.wait_for_selector("#atsWhy[open]")
                assert "Strengths" in page.inner_text("#atsWhy")
                page.keyboard.press("Escape")
                page.get_by_role("button", name="Shortlist").first.click()
                boxes = page.locator("#atsHost .ats-table input[type=checkbox]")
                boxes.nth(0).check()
                boxes.nth(1).check()
                page.get_by_role("button", name="Compare selected").click()
                page.wait_for_selector("#atsHost h3:text('Comparison')")

                page.click("a[data-ats=shortlist]")
                page.wait_for_selector("#atsHost .ats-table")
                page.click("a[data-ats=pipeline]")
                page.wait_for_selector("#atsHost .ats-board")
                assert "Shortlisted" in page.inner_text("#atsHost")

                page.click("a[data-ats=sourcing]")
                page.wait_for_selector("#atsHost :text('Partner Access Required')")
                assert "not supported" in page.inner_text("#atsHost").lower(), page.inner_text("#atsHost")[:1500]

                page.click("a[data-ats=excel]")
                page.get_by_role("button", name="Create synthetic test workbook").click()
                page.wait_for_selector("#atsHost .ats-note.warn:has-text('SYNTHETIC')")
                page.get_by_role("button", name="Sync now").click()
                page.wait_for_selector("#atsHost .ats-metric:has-text('Synced') strong:not(:text-is('0'))")

                page.click("a[data-ats=system]")
                page.wait_for_selector("#atsHost .ats-card")
                assert "database" in page.inner_text("#atsHost").lower()

                page.set_viewport_size(dict(width=390, height=800))
                page.click("a[data-ats=dash]", force=True) if page.locator("#rail").is_visible() else None
                assert not problems, problems
                print("ATS browser smoke test passed:", len(nav.all()), "nav links; no page errors")
                browser.close()
        finally:
            server.should_exit = True
