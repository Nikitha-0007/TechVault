"""Disposable loopback recruiter review with invented records only."""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

import uvicorn
from cryptography.fernet import Fernet


def run(check=False):
    with (
        tempfile.TemporaryDirectory(prefix="TechVault-Review-") as folder,
        patch.dict(
            os.environ,
            TECHVAULT_DATABASE=str(Path(folder) / "review.db"),
            TECHVAULT_KEY=Fernet.generate_key().decode(),
            TV_AUDIT_KEY=secrets.token_hex(32),
            TV_SCAN_ENGINE="defender",
            TV_SMTP_HOST="",
            TV_S3_BUCKET="",
            TV_S3_QUARANTINE="",
            TV_LOCAL_MODEL="",
            TV_HTTPS="0",
            TV_LAPTOP_BACKUP="",
            TV_REVIEW_SESSION="1",
            PYTHONPATH="",
        ),
    ):
        import main as m

        if Path(m.db) != Path(folder) / "review.db":
            raise RuntimeError("Expected disposable review database")
        password = secrets.token_urlsafe(22)
        user = "review@example.invalid"
        m.provision("review", user, password, "Recruiter")
        example = Path(folder) / "review.zip"
        with zipfile.ZipFile(example, "x") as archive:
            archive.writestr(
                "demo.txt",
                "Morgan Example\nmorgan@example.org\nPhone: +12025550123\nWork experience\nAcorn Labs\nSkills: Python, SQL",
            )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            url = f"http://127.0.0.1:{port}/"
            server = uvicorn.Server(
                uvicorn.Config(m.app, access_log=False, log_level="error")
            )
            proc = subprocess.Popen(
                [sys.executable, "worker.py"],
                cwd=Path(__file__).resolve().parent,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                if check:
                    smoke(server, sock, url, user, password, example, m, proc)
                else:
                    print(
                        "Synthetic review only. Use a private browser window. Press Ctrl+C when finished."
                    )
                    print(
                        "Open",
                        url,
                        "\nEmail",
                        user,
                        "\nTemporary password",
                        password,
                        "\nTest ZIP",
                        example,
                        flush=True,
                    )
                    server.run(sockets=[sock])
            finally:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=15)


def smoke(server, sock, url, user, password, example, m, proc):
    import threading
    import time

    import httpx

    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    try:
        for _ in range(150):
            if server.started:
                break
            time.sleep(0.1)
        with (
            patch.object(m, "deliver") as code,
            httpx.Client(
                base_url=url, trust_env=False, headers={"X-TechVault": "1"}, timeout=60
            ) as c,
        ):
            c.get("/").raise_for_status()
            assert c.get("v1/uploads").status_code == 401
            c.post(
                "v1/login", json=dict(email=user, password=password)
            ).raise_for_status()
            actual = code.call_args.args[0]
            wrong = ("1" if actual[0] != "1" else "2") + actual[1:]
            assert (
                c.post("v1/verify", json=dict(email=user, code=wrong)).status_code
                == 401
            )
            assert c.get("v1/uploads").status_code == 401
            c.post("v1/verify", json=dict(email=user, code=actual)).raise_for_status()
            c.post(
                "v1/uploads?name=review.zip", content=example.read_bytes()
            ).raise_for_status()
            for _ in range(120):
                if proc.poll() is not None:
                    raise RuntimeError("Review worker stopped")
                entries = c.get("v1/uploads").raise_for_status().json()
                if any(r["status"] == "review" for r in entries):
                    break
                time.sleep(1)
            else:
                raise RuntimeError("Synthetic review not reached")
            print(
                "Loopback reviewer login, ZIP upload and Defender worker passed",
                flush=True,
            )
            import tracker

            (review,) = [r for r in entries if r["status"] == "review"]
            fields = {f["field"]: f["value"] for f in review["result"]["fields"]}
            assert (
                fields["email"] == "morgan@example.org"
                and fields["name"] == "Morgan Example"
            )
            candidate = (
                c.post(
                    f"v1/uploads/{review['id']}/approve",
                    json=dict(name=fields["name"], email=fields["email"]),
                )
                .raise_for_status()
                .json()["id"]
            )
            found = (
                c.post("v1/discover", json={"query": "Morgan"})
                .raise_for_status()
                .json()
            )
            assert found["total"] == 1 and found["rows"][0]["id"] == candidate
            profile = c.get("v1/candidates/" + candidate).raise_for_status().json()
            assert profile
            original = (
                c.post("v1/selection/companion", json={"ids": [candidate]})
                .raise_for_status()
                .content
            )
            meta = c.post("v1/workbooks", content=original).raise_for_status().json()
            sheet = meta["sheets"][0]
            assert sheet["details"]
            path = "v1/workbooks/" + meta["id"]
            plan = (
                c.post(
                    path + "/preview",
                    json=dict(
                        direction="sync",
                        sheet=sheet["sheet"],
                        header=1,
                        mapping=sheet["mapping"],
                    ),
                )
                .raise_for_status()
                .json()
            )
            assert plan["counts"] == {"unchanged": 1}, plan["counts"]
            assert (
                c.post(path + "/commit", params={"token": "invalid"}).status_code == 409
            )
            c.post(path + "/commit", params={"token": plan["token"]}).raise_for_status()
            assert (
                c.post(path + "/commit", params={"token": plan["token"]}).status_code
                == 409
            )
            assert c.get(path + "/source").raise_for_status().content == original
            result = c.get(path + "/output").raise_for_status().content
            assert list(tracker.read(original).active.values) == list(
                tracker.read(result).active.values
            )
            c.post("v1/logout-all").raise_for_status()
            assert c.get("v1/candidates/" + candidate).status_code == 401
            assert c.get(path + "/output").status_code == 401
            print(
                "Anonymous access, wrong code, invalid or repeated approval and post-logout download denial passed"
            )
            print(
                "Recruiter approval, search, profile, Excel sync, downloads and logout passed"
            )
    finally:
        server.should_exit = True
        thread.join(15)


if __name__ == "__main__":
    run("--check" in sys.argv)
