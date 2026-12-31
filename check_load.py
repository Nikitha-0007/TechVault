import json
import os
import secrets
import statistics
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main as m

size = int(os.getenv("TV_TEST_SIZE", "50000"))
with (
    tempfile.TemporaryDirectory() as folder,
    patch.object(m, "db", Path(folder) / "test.db"),
    patch.dict(
        os.environ, TECHVAULT_KEY=m.Fernet.generate_key().decode(), TV_SMTP_HOST=""
    ),
):
    c = TestClient(m.app, base_url="http://127.0.0.1", headers={"x-techvault": "1"})
    pw = secrets.token_urlsafe()
    email = "demo@example.org"
    m.provision("test", email, pw, "Recruiter")
    with patch.object(m, "deliver") as send:
        c.post("/v1/login", json=dict(email=email, password=pw))
        assert (
            c.post(
                "/v1/verify", json=dict(email=email, code=send.call_args.args[0])
            ).status_code
            == 200
        )
    with m.transaction() as db:
        db.executemany(
            "INSERT INTO candidates(id,org,name,email,source,created) VALUES(?,?,?,?,?,?)",
            (
                (
                    str(i),
                    "test",
                    "Person " + str(i),
                    str(i) + "@example.org",
                    "Direct" if i % 2 else "Vendor",
                    i,
                )
                for i in range(size)
            ),
        )
        db.execute("INSERT INTO search_terms(search_terms) VALUES('optimize')")
    samples = {}
    for mode in ["candidates", "discover"]:
        durations = []
        for _ in range(21):
            t = time.perf_counter()
            if mode == "candidates":
                res = c.get("/v1/candidates?q=Person")
                assert len(res.json()) == 100
            else:
                res = c.post(
                    "/v1/discover", json={"query": "Person AND Direct NOT Vendor"}
                )
                assert res.json()["total"] == size // 2
            durations.append(round(1000 * (time.perf_counter() - t), 2))
        samples[mode] = dict(
            p95_ms=sorted(durations[1:])[18],
            median_ms=statistics.median(durations[1:]),
            warmup_ms=durations[0],
        )
        print(samples, flush=True)
    Path(f"docs/search-{size}.json").write_text(json.dumps(samples, indent=2))
