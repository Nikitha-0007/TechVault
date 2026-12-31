"""Server-side hybrid search. The connection login must be able to assume both API roles."""

import re
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite

import numpy as np
import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from .embedding import MODEL, PIPELINE, embed, encoder


@dataclass(frozen=True)
class Filters:
    skills: tuple[str, ...] = ()
    location: str | None = None
    min_years: float | None = None
    max_years: float | None = None
    designation: str | None = None
    company: str | None = None
    section: str | None = None


def _authorize(db, token):
    if not isinstance(token, str) or not token:
        raise PermissionError("Search denied")
    db.execute("SET LOCAL ROLE techvault_api")
    user = db.execute(
        """
        SELECT u.id, u.org, u.role FROM public.sessions s
        JOIN public.users u ON u.id=s.uid
        WHERE s.token=%s AND s.expires > extract(epoch FROM clock_timestamp())
    """,
        (sha256(token.encode()).hexdigest(),),
    ).fetchone()
    if not user or not user["org"] or user["role"] not in ("Admin", "Recruiter"):
        raise PermissionError("Search denied")
    db.execute(
        """
        SELECT set_config('techvault.org', %(org)s, true),
               set_config('techvault.user_id', %(id)s, true),
               set_config('techvault.role', %(role)s, true)
    """,
        user,
    )
    excluded = db.execute(
        """
        SELECT candidate FROM public.candidate_controls WHERE org=%(org)s AND blocked<>0
        UNION SELECT origin FROM public.merges WHERE org=%(org)s
        UNION SELECT candidate FROM public.profiles WHERE org=%(org)s AND lower(state)='archived'
    """,
        user,
    )
    user["excluded"] = [r["candidate"] for r in excluded]
    db.execute("SET LOCAL ROLE techvault_rag_api")
    return user


def _encode(query):
    offsets = encoder()[0].encode(query, add_special_tokens=False).offsets
    if not offsets or len(offsets) > 8192:
        raise ValueError("Expected 1–8192 query tokens")
    parts = [
        query[offsets[i][0] : offsets[min(i + 209, len(offsets) - 1)][1]]
        for i in range(0, len(offsets), 210)
    ]
    vectors = np.concatenate([embed(parts[i : i + 8]) for i in range(0, len(parts), 8)])
    v = np.average(
        vectors,
        axis=0,
        weights=[min(210, len(offsets) - i) for i in range(0, len(offsets), 210)],
    )
    norm = np.linalg.norm(v)
    if not np.isfinite(norm) or not norm:
        raise ValueError("Invalid query embedding")
    return (v / norm).astype(np.float32)


def _cached_vector(db, org, query):
    key = (org, sha256(f"hybrid-v1/{PIPELINE}/{query}".encode()).digest(), MODEL)
    row = db.execute(
        """
        SELECT embedding FROM rag.query_embeddings
        WHERE org=%s AND query_hash=%s AND embedding_model=%s AND expires_at>now()
    """,
        key,
    ).fetchone()
    if row:
        return row["embedding"]
    vector = _encode(query)
    db.execute(
        """
        INSERT INTO rag.query_embeddings(org,query_hash,embedding_model,embedding,expires_at)
        VALUES (%s,%s,%s,%s,now()+interval '24 hours')
        ON CONFLICT (org,query_hash,embedding_model) DO UPDATE
        SET embedding=excluded.embedding,created_at=now(),expires_at=excluded.expires_at
    """,
        (*key, vector),
    )
    return vector


_SEARCH = """
WITH eligible AS NOT MATERIALIZED (
    SELECT c.id AS chunk_id,c.candidate_id,c.document_id,c.section,c.content,
           c.page_start,c.page_end,c.char_start,c.char_end,c.search_vector,c.embedding,
           d.filename,d.skills,d.total_experience_years,d.location,d.current_company,d.designation
    FROM rag.chunks c JOIN rag.documents d
      ON (c.org,c.document_id,c.candidate_id)=(d.org,d.id,d.candidate_id)
    WHERE d.org=%(org)s AND d.is_active AND d.processing_status='ready'
      AND d.embedding_model=%(model)s AND d.pipeline_version=%(pipeline)s
      AND d.candidate_id <> ALL(%(excluded)s::text[])
      AND EXISTS (SELECT 1 FROM rag.candidate_access a
                  WHERE a.org=d.org AND a.user_id=%(id)s AND a.candidate_id=d.candidate_id)
      AND (%(location)s::text IS NULL OR lower(d.location)=lower(%(location)s::text))
      AND (%(company)s::text IS NULL OR lower(d.current_company)=lower(%(company)s::text))
      AND (%(designation)s::text IS NULL OR lower(d.designation)=lower(%(designation)s::text))
      AND (%(section)s::text IS NULL OR lower(c.section)=lower(%(section)s::text))
      AND (%(min_years)s::numeric IS NULL OR d.total_experience_years >= %(min_years)s)
      AND (%(max_years)s::numeric IS NULL OR d.total_experience_years <= %(max_years)s)
      AND NOT EXISTS (
          SELECT FROM unnest(%(skills)s::text[]) required(skill)
          WHERE NOT EXISTS (SELECT FROM unnest(d.skills) actual(skill)
                            WHERE lower(actual.skill)=lower(required.skill))
      )
), lexical AS (
    SELECT chunk_id,ts_rank_cd(search_vector,q) AS relevance
    FROM eligible CROSS JOIN to_tsquery('simple',%(terms)s) AS t(q)
    WHERE search_vector @@ q ORDER BY relevance DESC,chunk_id LIMIT 100
), semantic AS (
    SELECT chunk_id,embedding <=> %(vector)s::vector AS distance
    FROM eligible WHERE embedding IS NOT NULL
    ORDER BY distance,chunk_id LIMIT 100
), hits AS (
    SELECT chunk_id,'lexical' AS channel,row_number() OVER(ORDER BY relevance DESC,chunk_id) AS pos FROM lexical
    UNION ALL
    SELECT chunk_id,'semantic',row_number() OVER(ORDER BY distance,chunk_id) FROM semantic
)
SELECT h.*,e.candidate_id,e.document_id,e.section,e.content,e.page_start,e.page_end,
       e.char_start,e.char_end,e.filename,e.skills,e.total_experience_years,
       e.location,e.current_company,e.designation
FROM hits h JOIN eligible e USING(chunk_id)
"""


def _group(rows):
    chunks = {}
    for row in rows:
        hit = chunks.setdefault(row["chunk_id"], {**row, "rrf": 0.0})
        hit.pop("channel", None)
        hit.pop("pos", None)
        hit[row["channel"] + "_rank"] = row["pos"]
        hit["rrf"] += 1 / (60 + row["pos"])
    ordered = sorted(chunks.values(), key=lambda h: (-h["rrf"], h["chunk_id"]))
    groups = {}
    for rank, hit in enumerate(ordered[:20], 1):
        hit["rank"] = rank
        cid = hit["candidate_id"]
        groups.setdefault(cid, {"candidate_id": cid, "chunks": []})["chunks"].append(
            hit
        )
    return list(groups.values())


def retrieve(
    dsn: str, *, session_token: str, query: str, filters: Filters = Filters()
) -> list[dict]:
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as db:
        params = _authorize(db, session_token)
        query = " ".join(query.split())
        if not query or len(query) > 16000 or "\0" in query:
            raise ValueError("Invalid query")
        terms = dict.fromkeys(re.findall(r"[^\W_]{1,100}", query.lower()))
        if not terms:
            raise ValueError("Enter searchable words")
        lo, hi = filters.min_years, filters.max_years
        if any(not isfinite(x) or x < 0 for x in (lo, hi) if x is not None) or (
            lo is not None and hi is not None and lo > hi
        ):
            raise ValueError("Invalid experience range")
        if isinstance(filters.skills, str) or any(
            not s.strip() for s in filters.skills
        ):
            raise ValueError("Expected a sequence of skill names")
        register_vector(db)
        params.update(vars(filters))
        params.update(
            skills=[s.strip() for s in filters.skills],
            model=MODEL,
            pipeline=PIPELINE,
            terms=" | ".join(list(terms)[:256]),
            vector=_cached_vector(db, params["org"], query),
        )
        return _group(db.execute(_SEARCH, params))
