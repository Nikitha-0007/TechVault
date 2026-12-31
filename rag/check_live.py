"""Run only on the local synthetic PostgreSQL cluster via check.ps1."""

import io
import json
import os
import secrets
import socket
import subprocess
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import httpx
import psycopg
import pyotp
import uvicorn
from cryptography.fernet import Fernet
from reportlab.pdfgen.canvas import Canvas

base = "127.0.0.1:55461/rag_test"
owner = "postgresql://tv_owner:" + os.environ.pop("TV_TEST_OWNER") + "@" + base
os.environ["TECHVAULT_DATABASE"] = (
    "postgresql://tv_runtime:" + os.environ.pop("TV_TEST_APP") + "@" + base
)
os.environ["TECHVAULT_KEY"] = Fernet.generate_key().decode()
os.environ["TV_SCAN_ENGINE"] = "defender"
from .api import app, main
from .retrieval import retrieve


def resume(kind, skills):
    out = io.BytesIO()
    lines = [
        "Sample Engineer",
        "Current Location: Delhi",
        "Total Experience: 5 years",
        "Skills",
        skills,
        "Experience",
        "Built production services using " + skills,
    ]
    if kind == "pdf":
        pdf = Canvas(out, invariant=1)
        for i, line in enumerate(lines):
            pdf.drawString(50, 800 - 20 * i, line)
        pdf.save()
    else:
        with zipfile.ZipFile(out, "w") as z:
            z.writestr(
                "[Content_Types].xml",
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
            )
            z.writestr(
                "_rels/.rels",
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
            )
            z.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                + "".join(
                    "<w:p><w:r><w:t>" + line + "</w:t></w:r></w:p>" for line in lines
                )
                + "</w:body></w:document>",
            )
    return out.getvalue()


def run(c, url):
    org = "fixture" + secrets.token_hex(5)
    rid, vid, other, one, two, hidden = [org + x for x in "rvoabh"]
    password = secrets.token_urlsafe(24)
    seed = pyotp.random_base32()
    salt = os.urandom(16)
    email = rid + "@example.invalid"
    for uid, role, tenant in [
        (rid, "Recruiter", org),
        (vid, "Vendor", org),
        (other, "Admin", org + "2"),
    ]:
        c.execute(
            "INSERT INTO users(id,org,email,role,salt,secret) VALUES(%s,%s,%s,%s,%s,%s)",
            (
                uid,
                tenant,
                uid + "@example.invalid",
                role,
                salt,
                main.derive(password, salt),
            ),
        )
    c.execute(
        "INSERT INTO factors(uid,seed) VALUES(%s,%s)",
        (rid, main.vault().encrypt(seed.encode())),
    )
    for cid in [one, two, hidden]:
        c.execute(
            "INSERT INTO candidates(id,org,name,email,source,created) VALUES(%s,%s,%s,%s,'fixture',1)",
            (cid, org, "Sample " + cid, cid + "@example.invalid"),
        )
        if cid != hidden:
            c.execute(
                "INSERT INTO rag.candidate_access VALUES(%s,%s,%s)", (org, rid, cid)
            )
    search = "/v1/rag/search"
    q = dict(query="Python and Azure", requirements=["Python", "Azure", "Java"])
    with httpx.Client(
        base_url=url, headers={"X-TechVault": "1"}, timeout=180, trust_env=False
    ) as client:

        def ok(resp):
            assert resp.status_code == 200, (resp.status_code, resp.text[:180])
            return resp.json()

        assert client.post(search, json=q).status_code == 401
        ok(client.post("/v1/login", json=dict(email=email, password=password)))
        ok(
            client.post(
                "/v1/verify", json=dict(email=email, code=pyotp.TOTP(seed).now())
            )
        )
        token = client.cookies["session"]
        print("PASS password, TOTP, session")

        def upload(cid, raw, kind="pdf"):
            return client.post(
                "/v1/rag/candidates/" + cid + "/resume?filename=sample." + kind,
                content=raw,
                headers={
                    "Content-Type": "application/pdf"
                    if kind == "pdf"
                    else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                },
            )

        pdf = resume("pdf", "Python, Azure")
        assert upload(hidden, pdf).status_code == 403
        for uid, ttl in [(vid, 600), (other, 600), (rid, -1)]:
            temp = secrets.token_urlsafe()
            c.execute(
                "INSERT INTO sessions VALUES(%s,%s,%s)",
                (main.digest(temp), uid, int(time.time()) + ttl),
            )
            with httpx.Client(
                base_url=url,
                headers={"X-TechVault": "1"},
                cookies={"session": temp},
                trust_env=False,
            ) as denied:
                r = denied.post(search, json=q)
                if uid == other:
                    assert ok(r)["candidates"] == []
                else:
                    assert r.status_code == 403
                assert (
                    denied.post(
                        "/v1/rag/candidates/" + one + "/resume?filename=test.pdf",
                        content=pdf,
                        headers={"Content-Type": "application/pdf"},
                    ).status_code
                    == 403
                )
        print("PASS ACL, organization, role, expired session")
        doc = ok(upload(one, pdf))["document_id"]
        assert ok(upload(one, pdf))["document_id"] == doc
        assert ok(upload(one, pdf))["reused"] is True
        assert upload(two, pdf).status_code == 409
        assert (
            c.execute(
                "select count(*) from rag.documents where candidate_id=%s", (two,)
            ).fetchone()[0]
            == 0
        )
        assert client.get("/v1/candidates/" + one + "/documents/1").content == pdf
        ok(upload(two, resume("docx", "Python"), "docx"))
        print("PASS scanned PDF/DOCX, unchanged hash")
        groups = retrieve(main.db, session_token=token, query=q["query"])
        hits = [h for g in groups for h in g["chunks"]]
        assert 0 < len(hits) <= 20 and any(
            "lexical_rank" in h and "semantic_rank" in h for h in hits
        )
        rows = ok(client.post(search, json=q))["candidates"]
        print([(r["match_percent"], r["answer_source"]) for r in rows])
        assert [r["match_percent"] for r in rows] == [66.67, 33.33]
        for row in rows:
            assert row["name"].startswith("Sample ")
            assert row["answer_source"] == "qwen2.5:1.5b"
            assert row["answer"][-1]["evidence"] == "not found"
            for a in row["answer"]:
                e = a["evidence"]
                if isinstance(e, dict):
                    text = c.execute(
                        "SELECT content FROM rag.chunks WHERE id=%s AND candidate_id=%s",
                        (e["chunk_id"], row["candidate_id"]),
                    ).fetchone()[0]
                    assert text[e["start_in_chunk"] : e["end_in_chunk"]] == e["quote"]
        assert (
            c.execute(
                "SELECT count(*) FROM rag.query_embeddings WHERE org=%s", (org,)
            ).fetchone()[0]
            == 1
        )
        print("PASS hybrid retrieval, cache, scores, exact citations")
        assert [
            r["candidate_id"]
            for r in ok(
                client.post(search, json=dict(q, filters={"skills": ["azure"]}))
            )["candidates"]
        ] == [one]
        c.execute(
            "INSERT INTO candidate_controls(candidate,org,blocked,revision) VALUES(%s,%s,1,1)",
            (one, org),
        )
        assert not ok(client.post(search, json=dict(q, filters={"skills": ["azure"]})))[
            "candidates"
        ]
        assert upload(one, pdf).status_code == 403
        c.execute("UPDATE candidate_controls SET blocked=0 WHERE candidate=%s", (one,))
        assert ok(upload(one, resume("pdf", "Python, Docker")))["document_id"] != doc
        assert ok(upload(one, pdf))["document_id"] == doc
        assert (
            c.execute(
                "SELECT count(*) FROM rag.documents WHERE candidate_id=%s AND is_active",
                (one,),
            ).fetchone()[0]
            == 1
        )
        print("PASS filters, blocking, changed file and reactivation")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.pdf"
            path.write_bytes(resume("pdf", "Python, Azure, Docker"))
            subprocess.run(
                ["node", "rag/browser.cjs"],
                input=json.dumps([url, token, one, str(path)]),
                text=True,
                check=True,
                timeout=200,
                env={
                    k: v
                    for k, v in os.environ.items()
                    if not k.startswith(("TV_", "TECHVAULT"))
                },
            )
        c.execute("DELETE FROM sessions WHERE uid=ANY(%s)", ([rid, vid, other],))


if __name__ == "__main__":
    with socket.socket() as sock, psycopg.connect(owner, autocommit=True) as c:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="warning", access_log=False)
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            run(c, "http://127.0.0.1:" + str(sock.getsockname()[1]))
        finally:
            server.should_exit = True
            thread.join(5)
