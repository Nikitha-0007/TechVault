"""Synthetic end-to-end acceptance check on an isolated development database."""

import io
import os
import secrets
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main as m
import tracker
import worker


def verify():
    email = "demo@example.org"
    password = secrets.token_urlsafe()
    m.provision("demo", email, password, "Recruiter")
    c = TestClient(m.app, base_url="http://127.0.0.1", headers={"x-techvault": "1"})
    with patch.object(m, "deliver") as deliver:
        assert (
            c.post("/v1/login", json={"email": email, "password": password}).status_code
            == 200
        )
        assert (
            c.post(
                "/v1/verify", json=dict(email=email, code=deliver.call_args.args[0])
            ).status_code
            == 200
        )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "example.txt",
            "Synthetic Example\ndemo@example.org\nWork experience\nAcorn Labs\nSkills: Python, FastAPI",
        )
    assert (
        c.post("/v1/uploads?name=demo.zip", content=buf.getvalue()).status_code == 202
    )
    assert worker.process()
    assert worker.process()
    (r,) = [x for x in c.get("/v1/uploads").json() if x["status"] == "review"]
    fields = {f["field"]: f["value"] for f in r["result"]["fields"]}
    assert fields["name"] == "Synthetic Example" and fields["email"] == email
    key = c.post(
        "/v1/uploads/" + r["id"] + "/approve",
        json=dict(name=fields["name"], email=email),
    ).json()["id"]
    path = "/v1/candidates/" + key
    query = dict(query="Python")
    assert c.post("/v1/discover", json=query).json()["total"] == 1
    assert c.post(path, json=dict(revision=0, state="Archived")).status_code == 200
    assert c.post("/v1/discover", json=query).json()["total"] == 0
    assert c.post(path, json=dict(revision=1, state="Available")).status_code == 200
    assert c.post("/v1/discover", json=query).json()["total"] == 1
    w = tracker.Workbook()
    w.active.append(["Full name", "Email", "Company", "ATS score", "Manual"])
    w.active.append(
        ["Existing Example", "existing@example.org", "Existing", "80", "Retain"]
    )
    raw = tracker.dump(w)
    book = c.post("/v1/workbooks", content=raw).json()
    path = "/v1/workbooks/" + book["id"]
    config = {k: book["sheets"][0][k] for k in ("sheet", "mapping", "header")}
    preview = c.post(path + "/preview", json=dict(config, direction="sync")).json()
    assert c.post(path + "/commit?token=" + preview["token"]).status_code == 200
    assert c.get(path + "/source").content == raw
    result = tracker.read(c.get(path + "/output").content).active
    assert result["E2"].value == "Retain" and result["B3"].value == email
    assert (
        result["C3"].value == "Acorn Labs"
        and int(result["D3"].value) == r["result"]["quality"]["total"]
    )
    print(
        "Passed ZIP, review, search invalidation, workbook preview, commit, original and updated copy"
    )


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(m, "db", Path(tmp) / "test.db"),
        patch.dict(
            os.environ,
            TV_SCAN_ENGINE="defender",
            TV_S3_BUCKET="",
            TV_LOCAL_MODEL="",
            TV_SMTP_HOST="",
            TECHVAULT_KEY=m.Fernet.generate_key().decode(),
        ),
    ):
        verify()
