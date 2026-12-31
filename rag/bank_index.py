"""Copy validated cached vectors to pgvector without re-embedding the documents."""

import re
import sqlite3
import time
from pathlib import Path

import numpy as np
import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from rag.bank_embed import digest
from rag.bank_load import base, field, inventory, m, read
from rag.embedding import MODEL, PIPELINE, chunks


def store(db, cache, h, item):
    obj = read(h)
    r = obj["result"]
    assert not r["instruction_warning"]
    kind = Path(inventory[h][0]).suffix[1:]
    parts = chunks(obj["pages"], pdf=kind == "pdf")
    vectors = []
    for p in parts:
        v = np.frombuffer(
            cache.execute("select v from vec where h=?", (digest(p),)).fetchone()[0],
            dtype=np.float32,
        )
        assert v.shape == (384,) and 0.999 < np.linalg.norm(v) < 1.001
        vectors.append(v)
    years = re.fullmatch(
        r"(\d{1,2}(?:\.\d{1,2})?)\s*(?:years?|yrs?)?",
        field(r, "total_experience"),
        re.I,
    )
    skills = list(r["stack"].get("evidence", {}))
    for k in ("primary_skills", "secondary_skills"):
        skills.extend(x.strip() for x in re.split(r"[,;|]", field(r, k)) if x.strip())
    cid = item["candidate"]
    org = item["org"]
    doc = db.execute(
        """INSERT INTO rag.documents(org,candidate_id,filename,file_type,file_size,file_hash,embedding_model,
        pipeline_version,skills,total_experience_years,location,designation,current_company,processing_status,
        attempt_count,is_active,processed_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'ready',1,true,now())
        ON CONFLICT DO NOTHING RETURNING id""",
        (
            org,
            cid,
            item["filename"],
            kind,
            Path(inventory[h][0]).stat().st_size,
            bytes.fromhex(h),
            MODEL,
            PIPELINE,
            list(dict.fromkeys(skills)),
            years[1] if years else None,
            field(r, "location") or None,
            field(r, "title") or None,
            field(r, "company") or None,
        ),
    ).fetchone()
    if not doc:
        return
    with db.cursor() as cur:
        cur.executemany(
            """INSERT INTO rag.chunks(org,document_id,candidate_id,section,chunk_index,content,content_hash,
        token_count,page_start,page_end,char_start,char_end,embedding) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            [
                (
                    org,
                    doc["id"],
                    cid,
                    p.section,
                    i,
                    p.content,
                    digest(p),
                    p.tokens,
                    p.first_page,
                    p.last_page,
                    p.start,
                    p.end,
                    vectors[i],
                )
                for i, p in enumerate(parts)
            ],
        )


def run():
    cache = sqlite3.connect(base / "vectors.db", timeout=60)
    with psycopg.connect(m.db, row_factory=dict_row, autocommit=True) as db:
        register_vector(db)
        pending = {
            r["fingerprint"]: r
            for r in db.execute("""select u.org,u.filename,u.fingerprint,l.candidate from uploads u
            join resume_links l on l.upload=u.id where u.status='linked'
            and not exists(select 1 from resume_links newer where newer.candidate=l.candidate and newer.version>l.version)""")
            if r["fingerprint"] in inventory
        }
        db.execute("SET ROLE techvault_rag_worker")
        active = {
            r["candidate_id"]
            for r in db.execute(
                "select candidate_id from rag.documents where is_active"
            )
        }
        pending = {h: r for h, r in pending.items() if r["candidate"] not in active}
        total = len(pending)
        print("To index", total, flush=True)
        while pending:
            ready = {
                r[0]: r[1] for r in cache.execute("select id,status from processed")
            }
            todo = list(ready.keys() & pending.keys())
            if not todo:
                time.sleep(10)
                continue
            for i in range(0, len(todo), 16):
                with db.transaction():
                    for h in todo[i : i + 16]:
                        assert ready[h] == "ok", ready[h]
                        store(db, cache, h, pending[h])
                        del pending[h]
            print(
                "Indexed", total - len(pending), "remaining", len(pending), flush=True
            )
            Path("rag/BANK_PROGRESS.md").write_text(
                f"# Live resume import\n\n{len(ready)} documents processed for embeddings. {total - len(pending)} of {total} new searchable profiles indexed in PostgreSQL.\n"
            )


if __name__ == "__main__":
    run()
