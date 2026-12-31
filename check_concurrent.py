"""Local concurrent search with synthetic session fixtures, excluding login latency."""

import asyncio
import json
import secrets
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import httpx

import main as m


async def run():
    with (
        tempfile.TemporaryDirectory() as temp,
        patch.object(m, "db", Path(temp) / "demo.db"),
    ):
        m.initialize()
        tokens = [secrets.token_urlsafe() for _ in range(50)]
        with m.transaction() as db:
            for i, token in enumerate(tokens):
                org = str(i % 2)
                db.execute(
                    "INSERT INTO users(id,org,email,role) VALUES(?,?,?,?)",
                    (str(i), org, str(i) + "@example.org", "Recruiter"),
                )
                db.execute(
                    "INSERT INTO sessions VALUES(?,?,?)",
                    (m.digest(token), str(i), m.now() + 600),
                )
            db.executemany(
                "INSERT INTO candidates(id,org,name,email,source,created) VALUES(?,?,?,?,?,?)",
                (
                    (
                        str(i),
                        str(i % 2),
                        "Person " + str(i),
                        str(i) + "@example.org",
                        "Direct",
                        i,
                    )
                    for i in range(50000)
                ),
            )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=m.app), base_url="http://127.0.0.1"
        ) as c:

            async def query(i):
                t = time.perf_counter()
                response = await c.post(
                    "/v1/discover",
                    headers={"X-TechVault": "1", "Cookie": "session=" + tokens[i]},
                    json={"query": "Person AND Direct"},
                )
                response.raise_for_status()
                result = response.json()
                assert (
                    result["total"] == 25000
                    and len(result["rows"]) == 50
                    and all(r["org"] == str(i % 2) for r in result["rows"])
                )
                return round(1000 * (time.perf_counter() - t), 2)

            result = {}
            for phase in ["cold", "warm"]:
                samples = sorted(await asyncio.gather(*(query(i) for i in range(50))))
                result[phase] = dict(p95_ms=samples[47], max_ms=samples[-1])
            print(result)
            Path("docs/concurrent.json").write_text(
                json.dumps(
                    dict(sessions=50, organizations=2, records=50000, results=result),
                    indent=2,
                )
            )


if __name__ == "__main__":
    asyncio.run(run())
