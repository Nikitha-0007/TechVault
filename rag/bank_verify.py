"""Verify the live import against the source inventory; emit aggregate results only."""

import collections
import hashlib
import json
from pathlib import Path

from pgvector.psycopg import register_vector

import audit_retention
import main as m
from rag.answer import _answer, _requirements, _score
from rag.bank_embed import base
from rag.embedding import MODEL, PIPELINE
from rag.retrieval import _SEARCH, Filters, _encode, _group


def verify(final):
    items = {
        k for k, v in json.loads((base / "inventory.json").read_text()).items() if v
    }
    results = collections.Counter()
    with m.transaction() as c:
        user = c.execute("select id,role,org from users where role='Admin'").fetchone()
        db = c.conn
        register_vector(db)
        records = {
            r["fingerprint"]: r
            for r in c.execute(
                """select u.id,u.fingerprint,u.status,l.candidate from uploads u
            left join resume_links l on u.id=l.upload where u.org=?""",
                (user["org"],),
            )
            if r["fingerprint"] in items
        }
        assert set(records) == items
        print("Inventory hashes accounted for", len(items), flush=True)
        print(
            "Status",
            collections.Counter(r["status"] for r in records.values()),
            flush=True,
        )
        if final:
            vault = m.vault()
            with db.cursor(name="check_originals") as cur:
                cur.itersize = 15
                cur.execute(
                    "select filename,payload,result,fingerprint from uploads where org=%s",
                    (user["org"],),
                )
                for r in cur:
                    if r["fingerprint"] not in items:
                        continue
                    assert (
                        hashlib.sha256(vault.decrypt(r["payload"])).hexdigest()
                        == r["fingerprint"]
                    )
                    results["originals"] += 1
                    if r["result"]:
                        data = json.loads(vault.decrypt(r["result"]))
                        source = json.loads(
                            (base / "parsed" / (r["fingerprint"] + ".json")).read_text()
                        )
                        text = "\n".join(source["pages"])
                        if any(text[f["start"]:f["end"]]!=f["value"] for f in data["fields"]):
                            import intake
                            old=intake.extract(r["filename"],vault.decrypt(r["payload"]))
                            print("Offset check",Path(r["filename"]).suffix,"prior format",not data.get("automation","").startswith(("Import review","Imported locally")), "old preview agrees",old[:12000]==data["preview"],flush=True)
                            if old[:12000]==data["preview"]:
                                text=old
                                results["original_parser"]+=1
                        for f in data["fields"]:
                            assert text[f["start"] : f["end"]] == f["value"]
                            results["field_evidence"] += 1
                        results["results"] += 1
            print("Verified originals", dict(results), flush=True)
            print(
                "Verified signed audit events",
                len(audit_retention.signed(c)),
                flush=True,
            )
        exclude = [
            r["candidate"]
            for r in c.execute(
                "select candidate from candidate_controls where blocked<>0 union select origin from merges union select candidate from profiles where lower(state)='archived'"
            )
        ]
    import os

    import storage

    with storage.connect(os.environ["TV_BANK_READ"]) as c:
        db = c.conn
        register_vector(db)
        db.execute("set transaction read only")
        db.execute("select set_config('techvault.org',%s,true)", (user["org"],))
        db.execute("set local role techvault_rag_worker")
        docs = {
            r["candidate_id"]: r["fingerprint"]
            for r in db.execute(
                "select candidate_id,encode(file_hash,'hex') fingerprint from rag.documents where is_active and processing_status='ready'"
            )
        }
        missing = [
            h
            for h, r in records.items()
            if r["status"] == "linked" and docs.get(r["candidate"]) != h
        ]
        print("Active, missing", len(docs), len(missing), flush=True)
        if final:
            assert not missing
        print(
            db.execute("""select count(*) as chunks,count(distinct candidate_id) as candidates,
                  count(*) filter (where vector_dims(embedding)<>384 or abs(vector_norm(embedding)-1)>0.01) as invalid
                  from rag.chunks""").fetchone(),
            flush=True,
        )
        db.execute(
            "select set_config('techvault.user_id',%(id)s,true),set_config('techvault.role',%(role)s,true)",
            user,
        )
        db.execute("set local role techvault_rag_api")
        accessible = db.execute("select count(*) as n from rag.documents").fetchone()[
            "n"
        ]
        assert accessible == len(docs)
        print("Accessible under RLS", accessible, flush=True)
        for term in ("Python", "Java", "Azure", "PostgreSQL", "Docker"):
            params = {
                **user,
                **vars(Filters()),
                "skills": [],
                "excluded": exclude,
                "vector": _encode("Find " + term + " developers"),
                "terms": term.lower(),
                "model": MODEL,
                "pipeline": PIPELINE,
            }
            groups = _group(db.execute(_SEARCH, params))
            rules = _requirements(term, [term])
            ranked = sorted(
                [_score(g, rules) for g in groups],
                key=lambda r: (-r["matched"], r["best_rank"]),
            )
            assert (
                sum(len(g["chunks"]) for g in groups) == 20
                and ranked[0]["matched"] == 1
            )
            top = _answer(ranked[0])
            e = top["answer"][0]["evidence"]
            chunk = db.execute(
                "select content from rag.chunks where id=%s and candidate_id=%s",
                (e["chunk_id"], top["candidate_id"]),
            ).fetchone()
            assert (
                chunk["content"][e["start_in_chunk"] : e["end_in_chunk"]] == e["quote"]
            )
            print(term, "top cited", top["answer_source"], len(groups), flush=True)


if __name__ == "__main__":
    import sys

    verify("--final" in sys.argv)
