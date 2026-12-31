import os
import secrets
import socket
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import uvicorn
from playwright.sync_api import expect, sync_playwright

import main as m

with (
    tempfile.TemporaryDirectory() as folder,
    patch.object(m, "db", Path(folder) / "testing.db"),
    patch.dict(
        os.environ, TV_SMTP_HOST="", TECHVAULT_KEY=m.Fernet.generate_key().decode()
    ),
    patch.object(m, "deliver") as send,
):
    password = secrets.token_urlsafe()
    m.provision("demo", "demo@example.org", password, "Admin")
    m.provision("demo", "partner@example.org", password, "Vendor")
    with m.transaction() as db:
        owner = db.execute("SELECT id FROM users WHERE role='Admin'").fetchone()["id"]
        for i in range(48):
            name = (
                ["Anika Rao", "Felix Cole", "Maya Patel", "Liam Chen"][i]
                if i < 4
                else "Example Person " + str(i)
            )
            cid = m.uid()
            db.execute(
                "INSERT INTO candidates VALUES(?,?,?,?,?,?,?)",
                (
                    cid,
                    "demo",
                    name,
                    "profile" + str(i) + "@example.org",
                    "Referral",
                    owner,
                    m.now() - i * 100,
                ),
            )
            state = (
                ["Available"] * 17
                + ["New"] * 13
                + ["Interview"] * 9
                + ["Shortlisted"] * 6
                + ["Placed"] * 3
            )[i]
            db.execute(
                "INSERT INTO profiles VALUES(?,?,?,1,?)",
                (cid, "demo", state, m.vault().encrypt(b"{}")),
            )
            status = (
                ["review"] * 7 + ["queued"] * 3 + ["expanded"] * 3 + ["linked"] * 35
            )[i]
            db.execute(
                "INSERT INTO uploads(id,org,actor,filename,status,created) VALUES(?,?,?,?,?,?)",
                (
                    m.uid(),
                    "demo",
                    owner,
                    "profile-" + str(i) + ".pdf",
                    status,
                    m.now() - i,
                ),
            )
        for title in [
            "Cloud engineer",
            "Full stack developer",
            "Data analyst",
            "Product designer",
        ]:
            db.execute(
                "INSERT INTO jobs VALUES(?,?,?,?,?,?)",
                ("demo", m.uid(), title, owner, "Open", m.now()),
            )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(m.app, log_level="error"))
        t = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        t.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                page.set_default_timeout(30000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{port}/")
                Path(".local").mkdir(exist_ok=True)
                page.screenshot(path=".local/signin27.png")
                page.fill("#login [name=email]", "demo@example.org")
                page.fill("#login [name=password]", password)
                page.click("#login button")
                page.wait_for_selector("#verify input")
                page.fill("#verify input", send.call_args.args[0])
                page.click("#verify button")
                page.wait_for_selector("#metrics button")
                page.wait_for_selector("#recent li")
                page.screenshot(path=".local/overview27.png", full_page=True)
                external = []

                def intercept(route):
                    if urlsplit(route.request.url).hostname == "127.0.0.1":
                        return route.continue_()
                    external.append(route.request.url)
                    route.fulfill(
                        status=200, content_type="text/html", body="Mock destination"
                    )

                page.context.route("**/*", intercept)
                phrase = 'C++ AND "R&D"'
                page.fill("#quickSearch input", phrase)
                page.click("#quickSearch [data-sites]")
                expect(page.locator("#siteQuery")).to_have_value(phrase)
                page.fill("#siteLocation", "Pune")
                page.context.grant_permissions(
                    ["clipboard-write"], origin=f"http://127.0.0.1:{port}"
                )
                page.evaluate(
                    "Object.defineProperty(navigator, 'clipboard', {value:{writeText:async v=>{window.copied=v}}})"
                )
                page.click("#siteCopy")
                expect(page.locator("#siteHint")).to_contain_text("Copied")
                assert page.evaluate("window.copied") == phrase + " Pune"
                assert not external
                for i, host in enumerate(
                    ["www.linkedin.com", "recruit.naukri.com", "www.google.com"]
                ):
                    link = page.locator("#siteOptions a").nth(i)
                    with page.context.expect_page() as tab:
                        link.click()
                    tab.value.wait_for_load_state()
                    url = urlsplit(tab.value.url)
                    assert url.hostname == host and url.scheme == "https"
                    assert not tab.value.evaluate("window.opener || document.referrer")
                    if i == 1:
                        assert not url.query
                    else:
                        assert parse_qs(url.query)["q" if i else "keywords"][
                            0
                        ].endswith(phrase + " Pune")
                    tab.value.close()
                page.fill("#siteQuery", "")
                expect(page.locator("#siteOptions a[href]")).to_have_count(1)
                page.keyboard.press("Escape")
                page.fill("#quickSearch input", "")
                print(
                    "External destinations, terms, copy and privacy tests passed with intercepted navigation"
                )
                assert page.inner_text("#metrics strong:first-of-type") == "48"
                page.locator("#metrics button").nth(1).click()
                page.wait_for_selector("#matches li")
                assert page.locator("#matches li").count() == 17
                page.get_by_role("button", name="Compare selected").click()
                expect(page.locator("#notice")).to_contain_text("Select profiles first")
                page.click("#notice div button")
                expect(page.locator("#matches input").first).to_be_focused()
                page.get_by_role("button", name="Save search").click()
                page.keyboard.press("Escape")
                expect(page.locator("#decision")).to_have_count(0)
                expect(page.locator("#saved button")).to_have_count(0)
                page.fill("#advanced [name=query]", "Java AND Spring")
                page.click("#advanced [data-sites]")
                expect(page.locator("#siteTerms")).to_have_text("Java AND Spring")
                page.click("#siteClose")
                page.fill("#advanced [name=query]", "")
                page.click("#pagePick")
                expect(page.locator("#selectionCount")).to_have_text("17 selected")
                page.click("#pagePick")
                page.locator("#matches input").nth(0).check()
                page.locator("#matches input").nth(1).check()
                page.get_by_role("button", name="Compare selected").click()
                expect(page.locator("#compare tr:first-child td")).to_have_count(2)
                page.locator("#facets button").first.click()
                expect(page.locator("#matches li")).to_have_count(48)
                expect(page.locator("#matches input:checked")).to_have_count(2)
                page.locator("#facets button").filter(has_text="Available").click()
                expect(page.locator("#matches li")).to_have_count(17)
                page.evaluate("window.scrollTo(0,0)")
                page.screenshot(path=".local/discover28.png")
                page.get_by_role("button", name="Save shortlist").click()
                page.fill("#decision input", "Priority hires")
                page.screenshot(path=".local/decision29.png")
                page.click("#decisionAccept")
                expect(page.locator("#notice")).to_contain_text(
                    "Shortlist saved", timeout=15000
                )
                expect(page.locator("#saved")).to_contain_text(
                    "Priority hires", timeout=15000
                )
                page.click("#clearSelected")
                page.click("#nav a[href='#overview']")
                page.locator("#resumeWork button").first.click()
                expect(page.locator("#compare tr:first-child td")).to_have_count(2)
                expect(page.locator("#matches input:checked")).to_have_count(2)
                page.click("#clearSelected")
                page.click("#nav a[href='#overview']")
                page.locator("#metrics button").nth(2).click()
                page.wait_for_selector("#history li:visible")
                assert page.locator("#history li:visible").count() == 7
                page.set_input_files(
                    "#batch input",
                    {"name": "empty.pdf", "mimeType": "application/pdf", "buffer": b""},
                )
                expect(page.locator("#batch button")).to_be_disabled()
                page.click("#manifest button")
                expect(page.locator("#batch button")).to_be_enabled()
                if os.getenv("TV_LAPTOP_BACKUP") == "1":
                    expect(page.locator("#autoProfile")).to_be_checked()
                    page.set_input_files(
                        "#batch input",
                        {
                            "name": "auto-test.txt",
                            "mimeType": "text/plain",
                            "buffer": b"Name: Mira Gold\nmira@example.org\nSkills: Python",
                        },
                    )
                    with page.expect_request(
                        lambda r: r.method == "POST" and "/v1/uploads?" in r.url
                    ) as req:
                        page.click("#batch button")
                    assert req.value.headers.get("x-techvault-auto") == "1"
                    expect(page.locator("#history")).to_contain_text("auto-test.txt")
                    page.locator("#queueFilter").select_option("review")
                page.fill("#queueQuery", "profile-2.")
                assert page.locator("#history li:visible").count() == 1
                page.fill("#quickSearch input", "Anika")
                page.press("#quickSearch input", "Enter")
                page.wait_for_selector("#list li:has-text('Anika')")
                expect(page.locator("#list li")).to_have_count(1)
                page.click("#search [data-sites]")
                expect(page.locator("#siteQuery")).to_have_value("Anika")
                page.fill("#siteQuery", "Java developer AND Spring Boot")
                page.fill("#siteLocation", "Hyderabad")
                page.screenshot(path=".local/sites30.png")
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.locator("#siteSearch").evaluate(
                    "el=>el.scrollWidth<=el.clientWidth"
                )
                page.click("#siteClose")
                expect(page.locator("#search [name=q]")).to_have_value("Anika")
                for dest in (
                    "overview",
                    "bank",
                    "uploads",
                    "discover",
                    "operations",
                    "settings",
                    "guide",
                ):
                    page.click("#menu")
                    page.click("#nav a[href='#" + dest + "']")
                    expect(page.locator("#nav a[aria-current]")).to_have_attribute(
                        "href", "#" + dest
                    )
                    assert page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    ), dest
                    if dest == "overview":
                        page.screenshot(path=".local/mobile27.png", full_page=True)
                page.fill("#guideQuery", "approval")
                page.fill("#guideQuery", "Excel")
                assert page.locator("#guideAnswers details").count() >= 1
                assert not errors, errors
                browser.close()
                print(
                    "Dashboard, queue filters, stage search, quick search and seven mobile screens passed"
                )
        finally:
            server.should_exit = True
            t.join(10)
