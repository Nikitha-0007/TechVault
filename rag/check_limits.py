"""Exercise the retrieval limits against live, already scanned synthetic chunks."""

import secrets
import psycopg
from .check_live import owner, main
from .answer import answer
from .retrieval import Filters, retrieve


def limits(c):
    org, src = c.execute("""SELECT org,candidate_id FROM rag.documents
        WHERE org LIKE 'fixture%' AND is_active AND 'Docker'=ANY(skills)
        AND 'Azure'=ANY(skills) ORDER BY processed_at DESC LIMIT 1""").fetchone()
    uid = org + secrets.token_hex(5)
    token = secrets.token_urlsafe()
    c.execute("INSERT INTO users(id,org,role) VALUES(%s,%s,'Admin')", (uid, org))
    c.execute(
        "INSERT INTO sessions VALUES(%s,%s,%s)",
        (main.digest(token), uid, main.now() + 600),
    )
    try:
        for i in range(9):
            cid = uid + str(i)
            c.execute(
                "INSERT INTO candidates(id,org,name,source) VALUES(%s,%s,'Synthetic','test')",
                (cid, org),
            )
            c.execute(
                "INSERT INTO rag.candidate_access VALUES(%s,%s,%s)", (org, uid, cid)
            )
            doc = c.execute(
                """INSERT INTO rag.documents(org,candidate_id,filename,file_type,file_size,file_hash,embedding_model,
              pipeline_version,skills,total_experience_years,location,designation,current_company,processing_status,is_active)
              SELECT org,%s,filename,file_type,file_size,file_hash,embedding_model,pipeline_version,skills,
              total_experience_years,location,'Engineer','Sample','ready',true FROM rag.documents
              WHERE candidate_id=%s AND is_active RETURNING id""",
                (cid, src),
            ).fetchone()[0]
            c.execute(
                """INSERT INTO rag.chunks(org,candidate_id,document_id,section,chunk_index,content,content_hash,
              token_count,page_start,page_end,char_start,char_end,embedding)
              SELECT org,%s,%s,section,chunk_index,content,content_hash,token_count,page_start,page_end,char_start,char_end,embedding
              FROM rag.chunks WHERE document_id=(SELECT id FROM rag.documents WHERE candidate_id=%s AND is_active)""",
                (cid, doc, src),
            )
        args = dict(session_token=token, query="Python Docker")
        filters = Filters(
            skills=("python", "Azure"),
            location="delhi",
            min_years=4,
            max_years=6,
            designation="Engineer",
            company="Sample",
        )
        groups = retrieve(main.db, **args, filters=filters)
        hits = [h for g in groups for h in g["chunks"]]
        assert (
            len(hits) == len({h["chunk_id"] for h in hits}) == 20 and len(groups) == 9
        )
        assert all(g["candidate_id"].startswith(uid) for g in groups)
        assert not retrieve(main.db, **args, filters=Filters(min_years=6))
        assert not retrieve(
            main.db, **args, filters=Filters(location="Delhi' OR true --")
        )
        print("PASS 20 distinct chunks, nine candidates, SQL filters and ACL isolation")
        rows = answer(main.db, **args, filters=filters)
        assert len(rows) == 5 and all(
            r["answer_source"] == "qwen2.5:1.5b" and r["match_percent"] == 100
            for r in rows
        )
        print("PASS five ranked Qwen answers")
    finally:
        c.execute("DELETE FROM sessions WHERE uid=%s", (uid,))


if __name__ == "__main__":
    with psycopg.connect(owner, autocommit=True) as c:
        limits(c)
