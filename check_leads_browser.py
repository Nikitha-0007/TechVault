import io
import os
import re
import secrets
import socket
import sys
import tempfile
import threading
import zipfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import sync_playwright

import main as m
import preserve
import worker

src = Path(sys.argv[1])
raw = src.read_bytes()
os.environ["TV_SCAN_ENGINE"] = "defender"
m.intake.scan(raw)
rows = preserve.inspect(raw)
counts = Counter(r[3] for r in rows)
eligible = list(
    r
    for r in rows
    if r[2] and counts[r[3]] == 1 and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", r[3])
)
trial = [
    dict(id=str(i), name=r[2], email=r[3], skills="Python")
    for i, r in enumerate(eligible)
]
actions, _ = preserve.plan(
    raw,
    trial,
    dict(sheet="Leads", header=1, mapping={"M": "skills"}, review_existing=True),
)
picked = next(r for r in eligible if r[-1])
skill_row = eligible[int(next(a["id"] for a in actions if a.get("proposals")))]
mobile = "+12025550123"


with (
    tempfile.TemporaryDirectory() as folder,
    patch.object(m, "db", Path(folder) / "testing.db"),
    patch.dict(
        os.environ,
        TV_SMTP_HOST="",
        TV_LOCAL_MODEL="",
        TV_S3_BUCKET="",
        TECHVAULT_KEY=m.Fernet.generate_key().decode(),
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
                page.set_default_timeout(90000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{port}/")
                page.fill("#login [name=email]", "demo@example.org")
                page.fill("#login [name=password]", password)
                page.click("#login button")
                page.wait_for_selector("#verify input")
                page.fill("#verify input", send.call_args.args[0])
                page.click("#verify button")
                page.click("#opsLink")
                page.get_by_text("Excel tracker", exact=True).click()
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w") as archive:
                    archive.writestr(
                        "example.txt",
                        f"Synthetic Example\ndemo@example.org\nPhone: {mobile}\nWork experience\nAcorn Labs\nSkills: Python",
                    )
                url = f"http://127.0.0.1:{port}/v1/uploads"
                headers = {"X-TechVault": "1"}
                assert (
                    page.request.post(
                        url + "?name=demo.zip", data=buf.getvalue(), headers=headers
                    ).status
                    == 202
                )
                assert worker.process() and worker.process()
                (entry,) = [
                    x for x in page.request.get(url).json() if x["status"] == "review"
                ]
                fields = {f["field"]: f["value"] for f in entry["result"]["fields"]}
                assert preserve.digits(fields["phone"]) == preserve.digits(mobile)
                mobile = re.sub(r"[ ().-]", "", fields["phone"])
                assert page.request.post(
                    url + "/" + entry["id"] + "/approve",
                    data=dict(name=picked[2], email=picked[3]),
                    headers=headers,
                ).ok
                print("Synthetic ZIP processing and test approval passed", flush=True)
                page.check("#workbook [name=preserve]")
                page.set_input_files(
                    "#workbook input[type=file]",
                    dict(
                        name="test.xlsx",
                        mimeType="application/octet-stream",
                        buffer=raw,
                    ),
                )
                page.click("#workbook button")
                page.get_by_text("Preview Leads copy", exact=True).click()
                page.get_by_text("Approve Leads copy", exact=True).click()
                page.click("#decisionAccept")
                with page.expect_download() as dl:
                    page.get_by_text("Download reviewed Leads copy", exact=True).click()
                result = dl.value.path().read_bytes()
                with (
                    zipfile.ZipFile(io.BytesIO(raw)) as original,
                    zipfile.ZipFile(io.BytesIO(result)) as updated,
                ):
                    assert original.namelist() == updated.namelist()
                    for n in original.namelist():
                        before = original.read(n)
                        if n == picked[0]:
                            pattern = (
                                rb'<c r="D'
                                + str(picked[1]).encode()
                                + rb'"(?: s="[0-9]+")?/>'
                            )
                            before, num = re.subn(
                                pattern,
                                lambda x: (
                                    x[0][:-2]
                                    + b' t="inlineStr"><is><t>'
                                    + mobile.encode()
                                    + b"</t></is></c>"
                                ),
                                before,
                            )
                            assert num == 1
                        assert before == updated.read(n)
                assert src.read_bytes() == raw
                with page.expect_download() as backup:
                    page.get_by_text("Original backup", exact=True).first.click()
                assert backup.value.path().read_bytes() == raw
                print("Edge original and mobile verification passed", flush=True)
                assert (
                    page.request.post(
                        url + "?name=extra.txt",
                        data=b"Example Test\nextra@example.org\nSkills: Python",
                        headers=headers,
                    ).status
                    == 202
                )
                assert worker.process()
                (extra,) = [
                    x for x in page.request.get(url).json() if x["status"] == "review"
                ]
                assert page.request.post(
                    url + "/" + extra["id"] + "/approve",
                    data=dict(name=skill_row[2], email=skill_row[3]),
                    headers=headers,
                ).ok
                page.check("#workbook [name=preserve]")
                page.set_input_files(
                    "#workbook input[type=file]",
                    dict(
                        name="test.xlsx",
                        mimeType="application/octet-stream",
                        buffer=result,
                    ),
                )
                page.click("#workbook button")
                page.get_by_label("M \u00b7 skills", exact=True).check()
                page.get_by_label("Review existing skills", exact=False).check()
                preview = page.get_by_text("Preview Leads copy", exact=True)
                preview.click()
                page.locator("#approval select").first.select_option("replace")
                preview.click()
                page.get_by_text("Approve Leads copy", exact=True).click()
                page.click("#decisionAccept")
                with page.expect_download() as merged:
                    page.get_by_text("Download reviewed Leads copy", exact=True).click()
                updated = merged.value.path().read_bytes()
                assert updated != result
                verify = [
                    dict(id="x", name=skill_row[2], email=skill_row[3], skills="Python")
                ]
                new, _ = preserve.plan(
                    updated,
                    verify,
                    dict(
                        sheet="Leads",
                        header=1,
                        mapping={"M": "skills"},
                        review_existing=True,
                    ),
                )
                assert new[0]["status"] == "unchanged" and not new[0].get("proposals")
                print("Edge explicit skills merge and repeat verification passed")
                assert not errors
                browser.close()
                print(
                    "Edge Leads preview, approval, backup and single-cell copy verification passed"
                )
        finally:
            server.should_exit = True
            t.join(10)
