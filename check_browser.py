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
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(m.app, log_level="error"))
        t = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        t.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page()
                page.set_default_timeout(30000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{port}/")
                page.fill("#login [name=email]", "demo@example.org")
                page.fill("#login [name=password]", password)
                page.click("#login button")
                page.wait_for_selector("#verify input")
                page.fill("#verify input", send.call_args.args[0])
                page.click("#verify button")
                page.wait_for_selector("#metrics button")
                page.click("#nav a[href='#bank']")
                page.click("details:has(#add) summary")
                page.fill("#add [name=name]", "Synthetic Test")
                page.fill("#add [name=email]", "person@example.org")
                page.fill("#add [name=source]", "Browser")
                page.click("#add button")
                page.wait_for_selector("#list li")
                page.click("#nav a[href='#uploads']")
                page.set_input_files(
                    "[name=files]",
                    dict(
                        name="test.txt",
                        mimeType="text/plain",
                        buffer=b"Synthetic Test\nperson@example.org\nEmployment\nAcorn Labs\nSkills: Python, FastAPI",
                    ),
                )
                page.click("#batch button")
                page.wait_for_selector("#history li")
                assert "queued" in page.inner_text("#history")
                import worker

                with patch.dict(
                    os.environ, TV_SCAN_ENGINE="defender", TV_LOCAL_MODEL=""
                ):
                    assert worker.process()
                page.click("#refresh")
                page.get_by_text("Review and link", exact=False).first.click()
                confirmed = page.get_by_label("Confirmed full name")
                original = confirmed.input_value()
                confirmed.fill("Edited name")
                with page.expect_response(lambda r: r.url.endswith("/v1/uploads")):
                    page.click("#refresh")
                assert confirmed.input_value() == "Edited name"
                confirmed.fill(original)
                page.get_by_text("Review candidate match").click()
                page.click("#decisionAccept")
                page.wait_for_selector("#profile[open]")
                assert "Python development" in page.inner_text("#profile")
                assert page.locator("#profile [data-profile-section]").count() == 13
                assert "ATS quality" in page.inner_text("#profile")
                preview = page.locator("#profile a[href*='preview_pdf']").get_attribute(
                    "href"
                )
                assert page.request.get(preview).body().startswith(b"%PDF")
                page.get_by_text("Update profile or add note").click()
                assert (
                    page.locator("#profile select").first.locator("option").count()
                    == 13
                )
                page.fill("#profile textarea", "Reviewed live extraction")
                page.get_by_text("Save profile").click()
                page.wait_for_selector("#profile textarea", state="hidden")
                page.locator("#profile .jump").get_by_text("Notes", exact=True).click()
                assert (
                    page.locator(
                        "#profile [data-profile-section='Notes and communication'] details"
                    ).first.get_attribute("open")
                    is not None
                )
                assert "Reviewed live extraction" in page.inner_text("#profile")
                page.click("#closeProfile")
                page.click("#nav a[href='#discover']")
                page.fill("#advanced [name=query]", "Python AND FastAPI NOT Intern")
                page.click("#advanced button")
                page.wait_for_selector("#matches li")
                assert "Python development" in page.inner_text(
                    "#matches"
                ) and "/100" in page.inner_text("#matches")
                page.check("#matches input")
                assert page.inner_text("#selectionCount") == "1 selected"
                page.get_by_role("button", name="Compare selected").click()
                page.wait_for_selector("#compare td")
                import tracker

                with page.expect_download() as detail:
                    page.get_by_role("button", name="Export candidate details", exact=True).click()
                meta = tracker.inspect(detail.value.path().read_bytes())["sheets"][0]
                assert meta["sheet"] == tracker.DETAIL_SHEET and meta["rows"] == 2
                assert set(meta["mapping"].values()) == set(tracker.MAPPED) - {"name"}
                print("Selected candidate details export passed", flush=True)
                page.click("#opsLink")
                page.get_by_text("Excel tracker", exact=True).click()
                from tracker import export

                with patch.dict(os.environ, TV_SCAN_ENGINE="defender"):
                    page.set_input_files(
                        "#workbook input[type=file]",
                        dict(
                            name="tracker.xlsx",
                            mimeType="application/octet-stream",
                            buffer=export(
                                [{"name": "Entry Test", "email": "entry@example.org"}],
                                ["name", "email"],
                            ),
                        ),
                    )
                    page.click("#workbook button")
                    page.get_by_text("Dry run", exact=True).click()
                    page.get_by_text("Approve non-conflicting changes").click()
                    page.click("#decisionAccept")
                    page.wait_for_selector("#files a")
                    assert "create 1" in page.inner_text("#approval")
                    source = export(
                        [
                            {
                                "name": "Entry Test",
                                "email": "entry@example.org",
                                "company": "First",
                            }
                        ],
                        ["name", "email", "company"],
                    )

                    def inspect(raw):
                        page.set_input_files(
                            "#workbook input[type=file]",
                            dict(
                                name="test.xlsx",
                                mimeType="application/octet-stream",
                                buffer=raw,
                            ),
                        )
                        page.click("#workbook button")
                        page.get_by_text("Dry run", exact=True).click()

                    inspect(source)
                    page.get_by_text("Approve non-conflicting changes").click()
                    page.click("#decisionAccept")
                    page.wait_for_selector("#approval :text('Committed')")
                    assert "update 1" in page.inner_text("#approval")
                    inspect(
                        export(
                            [
                                {
                                    "name": "Entry Test",
                                    "email": "entry@example.org",
                                    "company": "Second",
                                }
                            ],
                            ["name", "email", "company"],
                        )
                    )
                    page.select_option("#approval select", "replace")
                    page.get_by_text("Dry run", exact=True).click()
                    page.wait_for_selector("#approval button:enabled")
                    page.click("#approval button")
                    page.click("#decisionAccept")
                    page.wait_for_selector("#approval :text('Committed')")
                    assert "update 1" in page.inner_text("#approval")
                    details = tracker.read(detail.value.path().read_bytes())
                    sh = details.active
                    labels = [c.value for c in sh[1]]
                    sh.cell(2, labels.index("score") + 1).value = -1
                    inspect(tracker.dump(details))
                    page.wait_for_selector("#approval button:enabled")
                    assert "update 1" in page.inner_text("#approval")
                    page.click("#approval button")
                    page.click("#decisionAccept")
                    page.wait_for_selector("#approval :text('Committed')")
                    with page.expect_download() as review:
                        page.get_by_text("Updated copy", exact=True).first.click()
                    saved = tracker.read(review.value.path().read_bytes()).active
                    assert saved.title == tracker.DETAIL_SHEET and saved.max_row == 2
                    assert (
                        saved.freeze_panes == "C2"
                        and float(saved.cell(2, labels.index("score") + 1).value) >= 0
                    )
                    print(
                        "Edge companion score refresh and selected-row isolation passed",
                        flush=True,
                    )
                page.click("#nav a[href='#settings']")
                page.get_by_text("Audit activity", exact=True).click()
                page.click("#auditLog")
                page.wait_for_selector("#auditRows td")
                assert "excel.import" in page.inner_text("#auditRows")
                page.get_by_text("Skill taxonomy", exact=True).click()
                page.click("#loadTax")
                page.wait_for_selector("#groups")
                page.click("#saveTax")
                page.get_by_text("Saved revision 1", exact=True).wait_for()
                page.get_by_text("Teams, vendors and Bench", exact=True).click()
                page.click("#loadAccess")
                page.get_by_text("Vendor agreements", exact=True).wait_for()
                page.get_by_text("Bench submissions", exact=True).wait_for()
                page.click("#out")
                page.wait_for_selector("#login")
                page.fill("#login [name=email]", "partner@example.org")
                page.fill("#login [name=password]", password)
                page.click("#login button")
                page.wait_for_selector("#verify input")
                page.fill("#verify input", send.call_args.args[0])
                page.click("#verify button")
                page.get_by_text("Partner workspace", exact=True).wait_for()
                page.wait_for_selector("#partnerJobs p")
                assert page.locator("#partnerUpload").is_hidden()
                assert not page.locator("#discover").count()
                page.click("#out")
                page.wait_for_selector("#login")
                assert not errors, errors
                browser.close()
                print("Browser sign-in, create, queue and logout passed")
        finally:
            server.should_exit = True
            t.join(10)
