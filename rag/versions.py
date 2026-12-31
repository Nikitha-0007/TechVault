"""Link an upload to the bank inside the same transaction as its vector index."""

import json

from fastapi import HTTPException

import main
from storage import Pg

from .retrieval import _authorize


def authorized(db, token, org, cid):
    u = _authorize(db, token)
    if (
        u["org"] != org
        or cid in u["excluded"]
        or "w" not in main.roles.get(u["role"], "")
    ):
        raise PermissionError
    if not db.execute(
        "select 1 from rag.candidate_access where org=%s and candidate_id=%s and user_id=%s",
        (org, cid, u["id"]),
    ).fetchone():
        raise PermissionError
    db.execute("set local role techvault_api")
    return u


def archive(db, token, org, cid, filename, raw, digest, result):
    user = authorized(db, token, org, cid)
    c = Pg(db)
    main.require_active(c, user, cid)
    db.execute(
        "select pg_advisory_xact_lock(hashtext(%s),hashtext(%s))", (org, digest.hex())
    )
    prior = c.execute(
        """select u.id,l.candidate,l.version from uploads u left join resume_links l on l.upload=u.id and l.org=u.org
       where u.org=? and u.fingerprint=?""",
        (org, digest.hex()),
    ).fetchone()
    if prior:
        if prior["candidate"] != cid:
            raise HTTPException(
                409,
                "This file already exists in the bank. Check the intake queue or linked profile.",
            )
        return {"version": prior["version"], "reused": True}
    if result is None:
        from .ingest import _read

        result = _read(raw, filename.rsplit(".", 1)[1].lower())["parsed"]
    vault = main.vault()
    uid = main.uid()
    c.execute(
        """insert into uploads(id,org,actor,filename,fingerprint,status,payload,result,created)
        values(?,?,?,?,?,'linked',?,?,?)""",
        (
            uid,
            org,
            user["id"],
            filename,
            digest.hex(),
            vault.encrypt(raw),
            vault.encrypt(json.dumps(result).encode()),
            main.now(),
        ),
    )
    version = c.execute(
        "select coalesce(max(version),0)+1 as n from resume_links where org=? and candidate=?",
        (org, cid),
    ).fetchone()["n"]
    stack = result["stack"]
    c.execute(
        """insert into resume_links(upload,candidate,org,reviewer,linked,version,score,stack,skills)
        values(?,?,?,?,?,?,?,?,?)""",
        (
            uid,
            cid,
            org,
            user["id"],
            main.now(),
            version,
            result["quality"].get("total"),
            stack.get("primary"),
            " ".join(stack["evidence"]),
        ),
    )
    main.timeline(c, user, cid, "resume.link.v" + str(version))
    return {"version": version, "reused": False}


def enrich(request, results):
    if not results:
        return []
    with main.transaction() as c:
        u = main.authorize(c, request, "r")
        if u["role"] not in ("Admin", "Recruiter"):
            raise PermissionError
        ids = [r["candidate_id"] for r in results]
        c.execute(
            "select set_config('techvault.user_id',?,true),set_config('techvault.role',?,true)",
            (u["id"], u["role"]),
        )
        c.execute("set local role techvault_rag_api")
        docs = {
            r["candidate_id"]: r
            for r in c.execute(
                """select candidate_id,id::text as doc_id,designation,current_company,location,total_experience_years
          from rag.documents where org=? and candidate_id=ANY(?::text[]) and is_active""",
                (u["org"], ids),
            )
        }
        c.execute("set local role techvault_api")
        people = {
            r["id"]: r
            for r in c.execute(
                """select c.id,c.name,coalesce(p.state,'New') state from candidates c left join profiles p on p.org=c.org and p.candidate=c.id
        where c.org=? and c.id=ANY(?::text[]) and coalesce(p.state,'New')<>'Archived'
        and not exists(select from candidate_controls b where b.candidate=c.id and b.blocked<>0)
        and not exists(select from merges g where g.origin=c.id)""",
                (u["org"], ids),
            )
        }
        out = []
        for row in results:
            cid = row["candidate_id"]
            if cid not in docs or cid not in people:
                continue
            if any(
                isinstance(a["evidence"], dict)
                and a["evidence"]["document_id"] != docs[cid]["doc_id"]
                for a in row["answer"]
            ):
                continue
            if people[cid]["name"].lower().startswith("unverified applicant"):
                people[cid]["name"]="Name not found"
            out.append({**row, **docs[cid], **people[cid]})
        main.audit(c, u, "search.rag")
        return out
