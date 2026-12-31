import io
import json
import os
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import main as m
import worker
from holdout import challenge

with (
    tempfile.TemporaryDirectory() as folder,
    patch.object(m, "db", Path(folder) / "test.db"),
    patch.dict(
        os.environ,
        TECHVAULT_KEY=m.Fernet.generate_key().decode(),
        TV_SCAN_ENGINE="defender",
        TV_LOCAL_MODEL="",
    ),
):
    m.provision("bench", "demo@example.org", m.secrets.token_urlsafe(), "Recruiter")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i, (_, text, _, _) in enumerate(challenge()):
            z.writestr(f"{i}.txt", text)
    start = time.perf_counter()
    with m.transaction() as c:
        u = c.execute("SELECT * FROM users").fetchone()
        m.queue(c, u, "test.zip", buf.getvalue())
    assert worker.process()

    def run(_):
        while worker.process():
            pass

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(run, range(3)))
    with m.transaction() as c:
        counts = {
            r["status"]: r["n"]
            for r in c.execute(
                "SELECT status,count(*) AS n FROM uploads GROUP BY status"
            )
        }
    report = dict(
        seconds=round(time.perf_counter() - start, 2),
        counts=counts,
        workers=3,
        engine="Windows Defender",
        format="100 synthetic TXT in one ZIP, local SQLite",
    )
    print(report)
    Path("docs/zip-run.json").write_text(json.dumps(report, indent=2))
    assert counts == {"expanded": 1, "review": 100}
