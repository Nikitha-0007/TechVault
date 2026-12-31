"""Internal ingestion worker. Supply the authenticated job's org and candidate ID."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import UUID

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

import intake

from .embedding import MODEL, PIPELINE, chunks, embed


def _read(raw: bytes, kind: str) -> dict:
    if os.name == "nt" and not os.getenv("TV_SCAN_ENGINE"):
        from antivirus import defender

        defender(raw)
    else:
        intake.scan(raw)
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "SYSTEMDRIVE"}
    }
    proc = subprocess.run(
        [sys.executable, "-E", "-s", "-m", "rag.extract", kind],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        input=raw,
        capture_output=True,
        timeout=50,
        check=False,
    )
    if proc.returncode:
        raise ValueError("Resume unreadable or unsafe. Route to manual review.")
    return json.loads(proc.stdout)


def _index(cur, org, candidate_id, filename, kind, raw, digest):
    data = _read(raw, kind)
    parts = chunks(data["pages"], pdf=kind == "pdf")
    hashes = [hashlib.sha256(p.content.encode()).digest() for p in parts]
    cur.execute(
        """
        SELECT DISTINCT ON (c.content_hash) c.content_hash, c.embedding
        FROM rag.chunks c JOIN rag.documents d
          ON (c.org,c.document_id,c.candidate_id)=(d.org,d.id,d.candidate_id)
        WHERE d.org=%s AND d.candidate_id=%s AND d.embedding_model=%s
          AND d.pipeline_version=%s AND d.processing_status IN ('ready','superseded')
          AND c.content_hash=ANY(%s::bytea[])
        ORDER BY c.content_hash,c.id
    """,
        (org, candidate_id, MODEL, PIPELINE, hashes),
    )
    vectors = {r["content_hash"]: r["embedding"] for r in cur}
    missing = {h: p.content for h, p in zip(hashes, parts) if h not in vectors}
    if missing:
        vectors.update(zip(missing, embed(list(missing.values())), strict=True))
    skills = list({s.casefold(): s for s in data["skills"]}.values())
    cur.execute(
        """
        INSERT INTO rag.documents
          (org,candidate_id,filename,file_type,file_size,file_hash,embedding_model,
           pipeline_version,skills,total_experience_years,location,designation,
           current_company,processing_status,attempt_count)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'processing',1)
        ON CONFLICT (org,candidate_id,file_hash,embedding_model,pipeline_version)
        DO UPDATE SET filename=excluded.filename, skills=excluded.skills,
            total_experience_years=excluded.total_experience_years,
            location=excluded.location, designation=excluded.designation,
            current_company=excluded.current_company, processing_status='processing',
            attempt_count=rag.documents.attempt_count+1, error_message=NULL
        RETURNING id
    """,
        (
            org,
            candidate_id,
            filename,
            kind,
            len(raw),
            digest,
            MODEL,
            PIPELINE,
            skills,
            data["years"],
            data["location"],
            data["designation"],
            data["current_company"],
        ),
    )
    document_id = cur.fetchone()["id"]
    cur.execute(
        "DELETE FROM rag.chunks WHERE org=%s AND document_id=%s", (org, document_id)
    )
    cur.executemany(
        """
        INSERT INTO rag.chunks
          (org,document_id,candidate_id,section,chunk_index,content,content_hash,
           token_count,page_start,page_end,char_start,char_end,embedding)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """,
        [
            (
                org,
                document_id,
                candidate_id,
                p.section,
                i,
                p.content,
                h,
                p.tokens,
                p.first_page,
                p.last_page,
                p.start,
                p.end,
                vectors[h],
            )
            for i, (p, h) in enumerate(zip(parts, hashes, strict=True))
        ],
    )
    return document_id, data["parsed"]


def ingest(
    dsn: str, *, org: str, candidate_id: str, filename: str, raw: bytes, on_indexed=None
) -> UUID:
    """Atomically replace one candidate's searchable document, or reuse its ID."""
    kind = Path(filename).suffix.lower().lstrip(".")
    if not org or not candidate_id or not intake.safe_name(filename) or "/" in filename:
        raise ValueError("Invalid candidate, organization or filename")
    if kind not in {"pdf", "docx"} or not 0 < len(raw) <= intake.FILE:
        raise ValueError("Expected a PDF or DOCX of at most 4 MiB")
    digest = hashlib.sha256(raw).digest()
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as db:
        # psycopg copies adapters when it creates a cursor.
        register_vector(db)
        with db.cursor() as cur:
            cur.execute("SET LOCAL ROLE techvault_rag_worker")
            cur.execute("SELECT set_config('techvault.org', %s, true)", (org,))
            cur.execute("SET LOCAL lock_timeout = '60s'")
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtext(%s), hashtext(%s))",
                (org, candidate_id),
            )
            cur.execute(
                """
                SELECT id,is_active FROM rag.documents
                WHERE org=%s AND candidate_id=%s AND file_hash=%s
                  AND embedding_model=%s AND pipeline_version=%s
                  AND processing_status IN ('ready','superseded')
                FOR UPDATE
            """,
                (org, candidate_id, digest, MODEL, PIPELINE),
            )
            prior = cur.fetchone()
            parsed = None
            if prior and prior["is_active"]:
                if on_indexed:
                    on_indexed(db, digest, parsed)
                return prior["id"]
            if prior:
                document_id = prior["id"]
            else:
                document_id, parsed = _index(
                    cur, org, candidate_id, filename, kind, raw, digest
                )
            cur.execute(
                """
                UPDATE rag.documents SET is_active=false, processing_status='superseded'
                WHERE org=%s AND candidate_id=%s AND is_active
            """,
                (org, candidate_id),
            )
            cur.execute(
                """
                UPDATE rag.documents SET is_active=true, processing_status='ready',
                    processed_at=clock_timestamp(), lease_until=NULL
                WHERE org=%s AND candidate_id=%s AND id=%s
            """,
                (org, candidate_id, document_id),
            )
            if cur.rowcount != 1:
                raise RuntimeError("Could not activate document")
            if on_indexed:
                on_indexed(db, digest, parsed)
            return document_id
