"""Exercise real Windows scanning using synthetic data, never the pilot database."""

import io
import os
import secrets
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main as m
import worker


def verify():
    email = "admin@example.org"
    password = secrets.token_urlsafe()
    m.provision("demo", email, password, "Admin")
    with TestClient(
        m.app, base_url="http://127.0.0.1", headers={"x-techvault": "1"}
    ) as c:
        with patch.object(m, "deliver") as send:
            assert (
                c.post(
                    "/v1/login", json=dict(email=email, password=password)
                ).status_code
                == 200
            )
            assert (
                c.post(
                    "/v1/verify", json=dict(email=email, code=send.call_args.args[0])
                ).status_code
                == 200
            )
        assert 'id="autoProfile" checked' in c.get("/").text

        def submit(name, raw, auto=True):
            return c.post(
                "/v1/uploads",
                params={"name": name},
                headers={"X-TechVault-Auto": str(int(auto))},
                content=raw,
            )

        sample = b"Contact Details\nasha.raman@example.org\nMobile: 9900000101\nAsha Raman\nCloud Engineer\nWork Experience\nCobalt Systems Pvt Ltd\nOctober 2021 - Present\nSkills: Python Java"
        with patch.dict(os.environ, TV_LAPTOP_BACKUP=""):
            assert submit("denied.txt", sample).status_code == 403
        assert submit("one.txt", sample).json()["status"] == "queued"
        assert worker.process()
        history = c.get("/v1/uploads").json()
        print(history[0]["status"], history[0]["result"].get("automation"))
        assert history[0]["status"] == "linked"
        assert submit("exact.txt", sample).json()["status"] == "duplicate"
        result = c.post("/v1/discover", json={"query": "Python"}).json()
        assert result["total"] == 1
        profile = c.get("/v1/candidates/" + result["rows"][0]["id"]).json()
        assert (
            profile["name"] == "Asha Raman"
            and profile["resume"]["quality"]
            and profile["resume"]["stack"]
        )
        inferred = {
            f["field"]: f["value"]
            for f in profile["resume"]["fields"]
            if f["method"] == "layout-v2"
        }
        assert inferred.get("name") == "Asha Raman"
        assert inferred.get("company") == "Cobalt Systems Pvt Ltd"
        assert inferred.get("title") == "Cloud Engineer"
        for field, value in inferred.items():
            assert (
                c.post("/v1/discover", json={"filters": {field: value}}).json()["total"]
                == 1
            )
        print("Three trained fields confirmed in Candidate 360 and Discovery")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("two.txt", "Name: Mina Stone\nmina@example.org\nSkills: Java")
            z.writestr("repeat.txt", sample + b"\nSkills: FastAPI")
            z.writestr("missing.txt", "Name: Alex James\nSkills: Java")
            z.writestr(
                "phone.txt",
                "Name: Other Person\nperson@example.org\nMobile: +91 9900000101\nSkills: Python",
            )
            z.writestr(
                "multiple.txt",
                "Name: Test User\nyes@example.org\nno@example.org\nSkills: Python",
            )
        assert submit("batch.zip", buf.getvalue()).status_code == 202
        assert (
            submit(
                "manual.txt", b"Name: Mira Ray\nray@example.org\nSkills: Java", False
            ).status_code
            == 202
        )
        for _ in range(7):
            assert worker.process()
        items = {r["filename"]: r for r in c.get("/v1/uploads").json()}
        assert items["two.txt"]["status"] == "linked"
        assert items["batch.zip"]["status"] == "expanded"
        for name in ["repeat", "missing", "phone", "multiple", "manual"]:
            row = items[name + ".txt"]
            assert row["status"] == "review", name
            assert bool(row["result"].get("automation")) == (name != "manual")
        assert len(c.get("/v1/candidates").json()) == 2
        assert (
            submit(
                "blocked.txt", b"Name: Scanner Test\nt@example.org\nSkills: Python"
            ).status_code
            == 202
        )
        with patch.object(worker.intake, "scan", side_effect=OSError):
            assert worker.process()
        assert len(c.get("/v1/candidates").json()) == 2
        print(
            "Defender, automatic profile, discovery, score and stack, ZIP, opt-out, identity conflicts and scanner failure passed"
        )


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(m, "db", Path(tmp) / "test.db"),
        patch.dict(
            os.environ,
            TV_LAPTOP_BACKUP="1",
            TV_SCAN_ENGINE="defender",
            TV_SMTP_HOST="",
            TV_S3_BUCKET="",
            TV_LOCAL_MODEL="",
            TECHVAULT_KEY=m.Fernet.generate_key().decode(),
        ),
    ):
        verify()
