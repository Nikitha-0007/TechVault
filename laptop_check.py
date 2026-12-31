"""Synthetic smoke test called only by Laptop.ps1 -Check."""

import os
import secrets
from pathlib import Path

from fastapi.testclient import TestClient

import main
import worker

db = Path(main.db)
if not db.parent.name.startswith("tv-check-") or not db.exists():
    raise RuntimeError("Expected a fresh temporary database")
main.initialize()
main.provision("demo", "test@example.invalid", secrets.token_urlsafe(24), "Recruiter")
with main.transaction() as c:
    assert c.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 1
    main.audit(c, None, "demo")
assert main.vault().decrypt(main.vault().encrypt(b"probe")) == b"probe"
assert os.environ["TV_SCAN_ENGINE"] == "defender"
assert not worker.process()
with TestClient(main.app, base_url="http://127.0.0.1:8000") as client:
    assert client.get("/").status_code == 200
print("Laptop smoke passed")
