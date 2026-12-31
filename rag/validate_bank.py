"""Local benchmark of term retrieval against full PDF text. No user sessions created."""

import io, re
from pypdf import PdfReader
from psycopg.rows import dict_row
from pgvector.psycopg import register_vector
from .move_live import owner, main
from .retrieval import _SEARCH, _group, _encode, Filters, MODEL, PIPELINE
from .answer import _requirements, _score, _answer

with owner() as db, db.transaction(force_rollback=True):
    db.execute("SET TRANSACTION READ ONLY")
    db.row_factory = dict_row
    register_vector(db)
    u = db.execute("select org,id,role from users where role='Admin'").fetchone()
    source = {}
    for r in db.execute(
        """select d.candidate_id,u.payload from rag.documents d join uploads u
        on u.org=d.org and u.fingerprint=encode(d.file_hash,'hex') where d.org=%s and d.is_active""",
        (u["org"],),
    ):
        pdf = PdfReader(io.BytesIO(main.vault().decrypt(r["payload"])))
        source[r["candidate_id"]] = "\n".join(
            p.extract_text().replace("\r\n", "\n").replace("\r", "\n").replace("\0", "")
            for p in pdf.pages
        )
    excluded = [
        r["candidate"]
        for r in db.execute(
            "SELECT candidate FROM candidate_controls WHERE blocked<>0 UNION SELECT origin FROM merges UNION SELECT candidate FROM profiles WHERE lower(state)='archived'"
        )
    ]
    db.execute("SET LOCAL ROLE techvault_rag_api")
    db.execute(
        "select set_config('techvault.org',%(org)s,true),set_config('techvault.user_id',%(id)s,true),set_config('techvault.role',%(role)s,true)",
        u,
    )
    terms = [
        "Java",
        "Python",
        "React",
        "Angular",
        "PostgreSQL",
        "TensorFlow",
        "FastAPI",
        "Azure",
        "Docker",
        "Kubernetes",
        "Hibernate",
        "COBOL",
        "Fortran",
        "Rust",
    ]
    tp = fp = fn = top = positive = cited = llm = 0
    for term in terms:
        q = "Find candidates with " + term + " experience"
        params = {
            **u,
            **vars(Filters()),
            "skills": [],
            "excluded": excluded,
            "vector": _encode(q),
            "terms": " | ".join(q.lower().split()),
            "model": MODEL,
            "pipeline": PIPELINE,
        }
        groups = _group(db.execute(_SEARCH, params))
        rules = _requirements(q, [term])
        ranked = sorted(
            [_score(g, rules) for g in groups],
            key=lambda r: (-r["matched"], r["best_rank"]),
        )
        expected = {
            k
            for k, v in source.items()
            if re.search(r"(?<!\w)" + term + r"(?!\w)", v, re.I)
        }
        got = {r["candidate_id"] for r in ranked if r["matched"]}
        tp += len(got & expected)
        fp += len(got - expected)
        fn += len(expected - got)
        if expected:
            positive += 1
            top += int(
                bool(ranked)
                and ranked[0]["candidate_id"] in expected
                and ranked[0]["matched"] == 1
            )
        if expected != got:
            print(term, len(expected), len(got))
        for r in ranked[:5]:
            out = _answer(r)
            e = out["answer"][0]["evidence"]
            if r["matched"]:
                assert e["quote"] in source[r["candidate_id"]]
                cited += 1
                llm += int(out["answer_source"] == "qwen2.5:1.5b")
            else:
                assert e == "not found"
    print(
        dict(
            documents=len(source),
            queries=len(terms),
            tp=tp,
            fp=fp,
            fn=fn,
            top=top,
            positive=positive,
            quotes=cited,
            qwen=llm,
        )
    )
