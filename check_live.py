import io
import os
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

import main as m
import worker

with (
    tempfile.TemporaryDirectory() as d,
    patch.object(m, "db", Path(d) / "demo.db"),
    patch.dict(
        os.environ,
        TV_SCAN_ENGINE="defender",
        TECHVAULT_KEY=m.Fernet.generate_key().decode(),
        TV_LOCAL_MODEL="",
    ),
):
    m.provision("demo", "example@example.org", m.secrets.token_urlsafe(), "Recruiter")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "sample.txt",
            "Synthetic Example\ndemo@example.org\nWork experience\nAcorn Labs\nSkills: Python, FastAPI",
        )
    with m.transaction() as c:
        u = c.execute("SELECT * FROM users").fetchone()
        m.queue(c, u, "batch.zip", buf.getvalue())
    for _ in range(2):
        print("Worker processed", worker.process())
    with m.transaction() as c:
        rows = [
            dict(r)
            for r in c.execute("SELECT filename,status FROM uploads ORDER BY filename")
        ]
        print(rows)
        assert [r["status"] for r in rows] == ["expanded", "review"]

        result = m.json.loads(
            m.vault().decrypt(
                c.execute(
                    "SELECT result FROM uploads WHERE status='review'"
                ).fetchone()["result"]
            )
        )
        inferred = {
            f["field"]: f["value"]
            for f in result["fields"]
            if f["method"] == "logistic-v1"
        }
        print(inferred, result["quality"]["total"], result["stack"]["primary"])
        assert inferred == {"name": "Synthetic Example", "company": "Acorn Labs"}
