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
    with TestClient(app, base_url="http://127.0.0.1") as c:
        path = "/v1/rag/names"
        assert c.get(path).status_code == 401
        c.cookies.set("session", token)
        q = c.get(path).json()
        assert q["total"] == 2 and q["item"]["id"] == org + "0"
        assert c.get(path + "?offset=1").json()["item"]["id"] == org + "1"
        body = dict(
            name="Sample Person", revision=1, document_id=q["item"]["document_id"]
        )
        target = path + "/" + org + "0"
        assert c.post(target, json=body).status_code == 403
        c.headers["X-TechVault"] = "1"
        assert c.post(target, json=dict(body, revision=2)).status_code == 409
        assert c.post(target, json=body).status_code == 200
        assert c.post(target, json=body).status_code == 409
        assert c.get(path).json()["total"] == 1
        assert db.execute(
            "select name,state,revision from candidates c join profiles p on p.candidate=c.id where c.id=%s",
            (org + "0",),
        ).fetchone() == ("Sample Person", "Pending Review", 2)
        db.execute("update users set role='Recruiter' where id=%s", (org,))
        assert c.get(path).status_code == 403
        db.execute("delete from sessions where uid=%s", (org,))
print("PASS")
