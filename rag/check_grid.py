import secrets, psycopg
from fastapi.testclient import TestClient
from .check_live import main, app, owner

with psycopg.connect(owner, autocommit=True) as db:
    org = secrets.token_hex(12)
    token = secrets.token_urlsafe()
    db.execute("insert into users(id,org,role) values(%s,%s,'Admin')", (org, org))
    db.execute(
        "insert into sessions values(%s,%s,%s)",
        (main.digest(token), org, main.now() + 180),
    )
    for i in range(4):
        cid = org + str(i)
        db.execute(
            "insert into candidates(id,name,org,source) values(%s,%s,%s,'Resume')",
            (cid, "Unverified applicant demo" if i == 0 else "Example", org),
        )
        db.execute(
            "insert into profiles values(%s,%s,'Pending Review',1,%s)",
            (cid, org, main.vault().encrypt(b"{}")),
        )
        if i != 3:
            db.execute(
                "insert into rag.candidate_access values(%s,%s,%s)", (org, org, cid)
            )
        if i == 2:
            db.execute(
                "insert into candidate_controls(candidate,org,blocked,revision) values(%s,%s,1,1)",
                (cid, org),
            )
        doc = db.execute(
            """insert into rag.documents(org,candidate_id,filename,file_type,file_size,file_hash,embedding_model,pipeline_version,skills,is_active,processing_status)
            values(%s,%s,'sample.pdf','pdf',128,%s,'test',1,'{}',true,'ready') returning id""",
            (org, cid, bytes(32)),
        ).fetchone()[0]
        db.execute(
            """insert into rag.chunks(org,document_id,candidate_id,section,chunk_index,content,content_hash,token_count,embedding)
            values(%s,%s,%s,'header',0,'Sample Person',%s,2,array_fill(0.01::real,array[384])::vector)""",
            (org, doc, cid, bytes(32)),
        )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        path = "/v1/database/"
        client.headers["X-TechVault"] = "1"
        assert client.post(path + "list", json={}).status_code == 401
        client.cookies.set("session", token)
        items = client.post(path + "list", json={"size": 1}).json()
        assert items["total"] == 2 and len(items["rows"]) == 1
        assert (
            client.post(path + "list", json={"size": 1, "page": 2}).json()["rows"][0][
                "id"
            ]
            != items["rows"][0]["id"]
        )
        assert {"candidates", "documents", "chunks"} <= {
            r["name"] for r in client.get(path + "tables").json()
        }
        target = path + "profile/" + org + "0"
        assert client.get(path + "profile/" + org + "2").status_code == 404
        data = client.get(target).json()
        body = dict(
            revision=data["revision"],
            document_id=data["document_id"],
            changes=dict(
                name="Sample Person",
                email="sample@example.invalid",
                phone="1234567890",
                company="Sample Co",
                title="Engineer",
                location="Delhi",
                primary_skills="Python, Azure",
                total_experience="4",
                tags="Demo",
                state="Available",
            ),
        )
        res = client.post(target, json=body)
        assert res.status_code == 200, res.text
        assert client.post(target, json=body).status_code == 409
        assert client.get(target).json()["phone"] == "1234567890"
        assert (
            client.post(
                path + "list",
                json=dict(
                    q="sample",
                    skills="azure",
                    state="Available",
                    low=3,
                    high=5,
                    location="del",
                ),
            ).json()["count"]
            == 1
        )
        assert (
            db.execute(
                "select location from rag.documents where candidate_id=%s", (org + "0",)
            ).fetchone()[0]
            == "Delhi"
        )
        if "--edge" in __import__("sys").argv:
            import socket, uvicorn, threading, time, subprocess, json

            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                server = uvicorn.Server(
                    uvicorn.Config(app, log_level="warning", access_log=False)
                )
                thread = threading.Thread(
                    target=server.run, kwargs={"sockets": [sock]}, daemon=True
                )
                thread.start()
                for i in range(100):
                    if server.started:
                        break
                    time.sleep(0.05)
                subprocess.run(
                    ["node", "rag/ui/check_grid.cjs"],
                    input=json.dumps(
                        ["http://127.0.0.1:" + str(sock.getsockname()[1]), token]
                    ),
                    text=True,
                    check=True,
                    timeout=75,
                )
                server.should_exit = True
                thread.join(5)
        db.execute("update users set role='Recruiter' where id=%s", (org,))
        assert client.get(target).status_code == 403
        assert client.get(path + "tables").status_code == 403
        db.execute("delete from sessions where uid=%s", (org,))
print("PASS")
