"""Admin-only name review. A confirmed name does not verify the whole profile."""

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

import main

router = APIRouter(prefix="/v1/rag/names")


class Correction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=120)
    revision: int = Field(ge=1)
    document_id: str = Field(min_length=36, max_length=36)


def scope(c, request):
    user = main.authorize(c, request, "w")
    if user["role"] != "Admin" or not hasattr(c, "conn"):
        raise HTTPException(403, "Administrator access required")
    c.execute(
        "select set_config('techvault.user_id',?,true),set_config('techvault.role',?,true)",
        (user["id"], user["role"]),
    )
    c.execute("SET LOCAL ROLE techvault_rag_api")
    ids = [
        r["candidate_id"]
        for r in c.execute(
            "SELECT candidate_id FROM rag.documents WHERE org=? AND is_active AND processing_status='ready'",
            (user["org"],),
        )
    ]
    c.execute("SET LOCAL ROLE techvault_api")
    return user, ids


eligible = """FROM candidates c JOIN profiles p ON p.candidate=c.id AND p.org=c.org
WHERE c.org=? AND c.id=ANY(?::text[]) AND p.state='Pending Review'
AND NOT EXISTS(SELECT FROM candidate_controls b WHERE b.org=c.org AND b.candidate=c.id AND b.blocked<>0)
AND NOT EXISTS(SELECT FROM merges g WHERE g.org=c.org AND g.origin=c.id)
AND NOT EXISTS(SELECT FROM profile_events e WHERE e.org=c.org AND e.candidate=c.id AND e.event='profile.update.name_confirmed')"""


def document(c, org, cid):
    c.execute("SET LOCAL ROLE techvault_rag_api")
    doc = c.execute(
        """SELECT d.id::text AS document_id,d.filename,h.content AS excerpt
        FROM rag.documents d JOIN rag.chunks h ON h.org=d.org AND h.document_id=d.id AND h.candidate_id=d.candidate_id
        WHERE d.org=? AND d.candidate_id=? AND d.is_active AND d.processing_status='ready'
        ORDER BY h.chunk_index LIMIT 1""",
        (org, cid),
    ).fetchone()
    c.execute("SET LOCAL ROLE techvault_api")
    if not doc:
        raise HTTPException(409, "Résumé changed. Reload the queue.")
    return doc


@router.get("")
def next_name(request: Request, offset: int = Query(0, ge=0, le=1000000)):
    with main.transaction() as c:
        user, ids = scope(c, request)
        args = (user["org"], ids)
        total = c.execute("SELECT count(*) AS n " + eligible, args).fetchone()["n"]
        if not total:
            return {"total": 0, "item": None}
        offset = offset % total
        row = c.execute(
            "SELECT c.id,c.name,c.email,p.revision "
            + eligible
            + " ORDER BY (left(c.name,21)='Unverified applicant ') DESC,c.id LIMIT 1 OFFSET ?",
            (*args, offset),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Queue changed. Reload it.")
        doc = document(c, user["org"], row["id"])
        c.execute("SET LOCAL ROLE techvault_rag_api")
        tail = c.execute(
            "select content from rag.chunks where org=? and candidate_id=? and document_id=? order by chunk_index desc limit 1",
            (user["org"], row["id"], doc["document_id"]),
        ).fetchone()
        c.execute("SET LOCAL ROLE techvault_api")
        if tail and tail["content"] != doc["excerpt"]:
            doc["closing"] = tail["content"]
        main.audit(c, user, "profile.name_review", row["id"])
        if row["name"].lower().startswith("unverified applicant"):
            row["name"]=""
        return dict(total=total, offset=offset, item={**row, **doc})


@router.post("/{cid}")
def confirm(cid: str, data: Correction, request: Request):
    if (
        not all(x.isalpha() or x in " .'-’" for x in data.name)
        or sum(x.isalpha() for x in data.name) < 2
        or data.name.lower().startswith("unverified applicant")
    ):
        raise HTTPException(422, "Enter the candidate name shown on the résumé.")
    with main.transaction() as c:
        user, ids = scope(c, request)
        org = user["org"]
        row = c.execute(
            "SELECT c.name,p.revision " + eligible + " AND c.id=? FOR UPDATE OF c,p",
            (org, ids, cid),
        ).fetchone()
        if not row or row["revision"] != data.revision:
            raise HTTPException(409, "Profile changed. Reload the queue.")
        if document(c, org, cid)["document_id"] != data.document_id:
            raise HTTPException(409, "Résumé changed. Reload the queue.")
        c.execute(
            "UPDATE candidates SET name=? WHERE org=? AND id=?", (data.name, org, cid)
        )
        c.execute(
            "UPDATE profiles SET revision=revision+1 WHERE org=? AND candidate=?",
            (org, cid),
        )
        main.timeline(
            c,
            user,
            cid,
            "profile.update.name_confirmed",
            "Previous name: " + row["name"],
        )
        return {"saved": True}
