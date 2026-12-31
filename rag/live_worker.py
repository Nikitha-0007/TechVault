"""Local worker for newly linked bank uploads. Review-only records stay private."""

import time
import sys
import worker
import main
import laptop_audit
from .ingest import ingest


def sync():
    with main.transaction() as c:
        pending = c.execute("""
            SELECT l.candidate,u.org,u.filename,u.payload,u.id,l.linked FROM resume_links l
            JOIN uploads u ON u.id=l.upload AND u.org=l.org
            WHERE u.status='linked' AND lower(right(u.filename,4)) IN ('.pdf','docx')
            AND NOT EXISTS (SELECT FROM rag.link_index i WHERE i.upload=l.upload)
            AND NOT EXISTS (SELECT FROM resume_links n WHERE n.candidate=l.candidate AND n.version>l.version)
            AND NOT EXISTS (SELECT FROM candidate_controls b WHERE b.candidate=l.candidate AND blocked<>0)
            AND NOT EXISTS (SELECT FROM profiles p WHERE p.candidate=l.candidate AND lower(p.state)='archived')
            AND NOT EXISTS (SELECT FROM merges m WHERE m.origin=l.candidate)
            ORDER BY l.linked LIMIT 10
        """).fetchall()
        if pending:
            c.execute("set local role techvault_rag_worker")
            fresh = {
                r["candidate_id"]: r["ts"]
                for r in c.execute(
                    "select candidate_id,extract(epoch from processed_at) ts from rag.documents where is_active and candidate_id=any(?::text[])",
                    ([r["candidate"] for r in pending],),
                )
            }
    for r in pending:
        try:
            if (fresh.get(r["candidate"]) or 0) <= r["linked"]:
                ingest(
                    main.db,
                    org=r["org"],
                    candidate_id=r["candidate"],
                    filename=r["filename"],
                    raw=main.vault().decrypt(r["payload"]),
                )
            with main.transaction() as c:
                c.execute(
                    "INSERT INTO rag.link_index(upload) VALUES(?) ON CONFLICT DO NOTHING",
                    (r["id"],),
                )
        except Exception as exc:
            print("Indexing deferred", type(exc).__name__, file=sys.stderr, flush=True)


if __name__ == "__main__":
    audit = update = 0
    while True:
        try:
            if time.monotonic() >= audit:
                laptop_audit.backup()
                audit = time.monotonic() + 300
            if time.monotonic() >= update:
                sync()
                update = time.monotonic() + 30
            if not worker.process():
                time.sleep(2)
        except Exception as exc:
            print("Worker retry", type(exc).__name__, file=sys.stderr, flush=True)
            time.sleep(15)
