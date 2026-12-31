"""Exercise clamd on loopback with a disposable database and a harmless QA string."""

import argparse
import os
import secrets
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import main as m
import worker


def exercise(port, folder):
    with (
        patch.object(m, "db", folder / "test.db"),
        patch.dict(
            os.environ,
            TV_SCAN_ENGINE="",
            TV_SCANNER="127.0.0.1",
            TV_SCANNER_PORT=str(port),
            TV_LOCAL_MODEL="",
            TV_S3_BUCKET="",
            TECHVAULT_KEY=m.Fernet.generate_key().decode(),
        ),
    ):
        m.provision("synthetic", "qa@example.org", secrets.token_urlsafe(), "Recruiter")

        def submit(name, raw):
            with m.transaction() as db:
                user = db.execute("SELECT * FROM users").fetchone()
                m.queue(db, user, name, raw)
            assert worker.process()
            with m.transaction() as db:
                return dict(
                    db.execute(
                        "SELECT status,result FROM uploads WHERE filename=?", (name,)
                    ).fetchone()
                )

        clean = submit("clean.txt", b"Test Person\nSkills: Python")
        assert clean["status"] == "review" and clean["result"], clean["status"]
        with patch.object(worker, "isolated") as parse:
            blocked = submit("marked.txt", b"Sample Applicant\n" + MARKER)
            assert blocked == dict(status="rejected", result=None), blocked["status"]
            parse.assert_not_called()
        print(
            "Live clamd accepted clean document and rejected QA marker before parsing"
        )


MARKER = b"TECHVAULT_SYNTHETIC_QUALITY_TEST_MARKER_14278"


def run(binary):
    binary = binary.resolve(strict=True)
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        db = folder / "signatures"
        db.mkdir()
        (db / "qa.ndb").write_text(
            "TechVault.InertFixture:0:*:" + MARKER.hex() + "\n", encoding="ascii"
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        config = folder / "clamd.conf"
        config.write_text(
            f"Foreground yes\nTCPSocket {port}\nTCPAddr 127.0.0.1\nDatabaseDirectory signatures\nTemporaryDirectory .\n",
            encoding="utf8",
        )
        with (folder / "scanner.log").open("wb") as log:
            proc = subprocess.Popen(
                [str(binary), "--config-file=clamd.conf"],
                cwd=folder,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                for _ in range(100):
                    if proc.poll() is not None:
                        raise RuntimeError(
                            (folder / "scanner.log").read_text(errors="replace")[-600:]
                        )
                    try:
                        with socket.create_connection(
                            ("127.0.0.1", port), timeout=2
                        ) as sock:
                            sock.sendall(b"zPING\0")
                            assert sock.recv(64).startswith(b"PONG")
                            break
                    except OSError:
                        time.sleep(0.2)
                else:
                    raise RuntimeError("Scanner startup timeout")
                exercise(port, folder)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=10)
        with patch.dict(
            os.environ,
            TV_SCAN_ENGINE="",
            TV_SCANNER_PORT=str(port),
            TV_SCANNER="127.0.0.1",
        ):
            try:
                m.intake.scan(b"outage")
            except OSError:
                print("Scanner unavailable failed closed")
            else:
                raise AssertionError("Unexpected acceptance")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("clamd", type=Path)
    run(parser.parse_args().clamd)
