"""Run uvicorn rag.api:app on loopback with TECHVAULT_DATABASE set to PostgreSQL.
The server login must be able to SET ROLE techvault_api, techvault_rag_api
and techvault_rag_worker. Never expose database credentials to the browser.
"""

from contextlib import contextmanager
from pathlib import Path
from subprocess import TimeoutExpired
from threading import BoundedSemaphore
from typing import Annotated

import psycopg
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.concurrency import run_in_threadpool

import intake
import main

from .answer import answer
from .database import router as database_router
from .ingest import ingest
from .names import router as names_router
from .retrieval import Filters, _authorize
from .versions import archive, enrich

app = main.app
app.include_router(names_router)
app.include_router(database_router)
_slots = BoundedSemaphore(2)
Term = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]+$"
    ),
]
Years = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    skills: list[Term] = Field(default_factory=list, max_length=64)
    location: Term | None = None
    designation: Term | None = None
    company: Term | None = None
    section: Term | None = None
    min_years: Years | None = None
    max_years: Years | None = None


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=16000, pattern=r"^[^\x00]+$")
    requirements: list[Term] | None = Field(default=None, min_length=1, max_length=64)
    filters: SearchFilters = Field(default_factory=SearchFilters)


def _session(request):
    token = request.cookies.get("session")
    if not token or len(token) > 512:
        raise HTTPException(401, "Sign in again")
    if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        raise HTTPException(403, "Access denied")
    if not str(main.db).startswith("postgresql://"):
        raise HTTPException(503, "PostgreSQL search is not configured")
    return token


async def _read(request, limit):
    data = bytearray()
    async for piece in request.stream():
        if len(data) + len(piece) > limit:
            raise HTTPException(413, "Request too large")
        data.extend(piece)
    if not data:
        raise HTTPException(422, "Empty request")
    return bytes(data)


@contextmanager
def _bounded():
    if not _slots.acquire(blocking=False):
        raise HTTPException(429, "Try again shortly", headers={"Retry-After": "10"})
    try:
        yield
    except PermissionError:
        raise HTTPException(403, "Access denied") from None
    except ValueError:
        raise HTTPException(422, "Check the request fields or document") from None
    except (psycopg.Error, OSError, TimeoutExpired, RuntimeError):
        raise HTTPException(503, "Processing unavailable") from None
    finally:
        _slots.release()


def _upload_org(token, candidate_id):
    with psycopg.connect(main.db, row_factory=dict_row, connect_timeout=5) as db:
        user = _authorize(db, token)
        if (
            "w" not in main.roles.get(user["role"], "")
            or candidate_id in user["excluded"]
        ):
            raise PermissionError
        args = (user["org"], user["id"], candidate_id)
        if not db.execute(
            """
            SELECT 1 FROM rag.candidate_access
            WHERE org=%s AND user_id=%s AND candidate_id=%s
        """,
            args,
        ).fetchone():
            raise PermissionError
        db.execute("SET LOCAL ROLE techvault_api")
        if not db.execute(
            "SELECT 1 FROM public.candidates WHERE org=%s AND id=%s",
            (user["org"], candidate_id),
        ).fetchone():
            raise PermissionError
        return user["org"]


@app.post("/v1/rag/candidates/{candidate_id}/resume")
async def upload_resume(candidate_id: str, filename: str, request: Request):
    """POST raw PDF/DOCX bytes with the original filename as a query parameter."""
    token = _session(request)
    if not candidate_id.strip() or len(candidate_id) > 128 or "\0" in candidate_id:
        raise HTTPException(422, "Invalid candidate")
    if not intake.safe_name(filename) or "/" in filename:
        raise HTTPException(422, "Invalid filename")
    types = {
        ".pdf": ("application/pdf", b"%PDF-"),
        ".docx": (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            b"PK\x03\x04",
        ),
    }
    kind = next((v for k, v in types.items() if filename.lower().endswith(k)), None)
    if (
        not kind
        or request.headers.get("content-type", "").split(";")[0].lower() != kind[0]
    ):
        raise HTTPException(415, "Expected PDF or DOCX")
    with _bounded():
        org = await run_in_threadpool(_upload_org, token, candidate_id)
        raw = await _read(request, intake.FILE)
        if not raw.startswith(kind[1]):
            raise HTTPException(415, "File does not match its type")
        if await run_in_threadpool(_upload_org, token, candidate_id) != org:
            raise HTTPException(403, "Access denied")
        info = {}

        def attach(db, digest, parsed):
            info.update(
                archive(db, token, org, candidate_id, filename, raw, digest, parsed)
            )

        document = await run_in_threadpool(
            ingest,
            main.db,
            org=org,
            candidate_id=candidate_id,
            filename=filename,
            raw=raw,
            on_indexed=attach,
        )
        return {
            "candidate_id": candidate_id,
            "document_id": str(document),
            "status": "ready",
            **info,
        }


@app.post("/v1/rag/search")
async def search_candidates(request: Request):
    token = _session(request)
    if (
        request.headers.get("content-type", "").split(";")[0].lower()
        != "application/json"
    ):
        raise HTTPException(415, "Expected JSON")
    with _bounded():
        data = Search.model_validate_json(await _read(request, 98304))
        options = data.filters.model_dump()
        options["skills"] = tuple(options["skills"])
        results = await run_in_threadpool(
            answer,
            main.db,
            session_token=token,
            query=data.query,
            requirements=tuple(data.requirements) if data.requirements else None,
            filters=Filters(**options),
        )
        results = await run_in_threadpool(enrich, request, results)
        return {
            "candidates": [dict(row, rank=i) for i, row in enumerate(results, 1)],
            "score_basis": "Percentage of distinct requirements mentioned in retrieved resume text",
        }


_ui = Path(__file__).parent / "ui"
app.state.rag_ui = True


@app.get("/rag")
def rag_screen(request: Request):
    with main.transaction() as db:
        try:
            user = main.authorize(db, request, "r")
        except HTTPException as err:
            if err.status_code == 401:
                return RedirectResponse("/")
            raise
        if user["role"] not in {"Admin", "Recruiter"}:
            raise HTTPException(403, "Access denied")
    return FileResponse(_ui / "index.html")


@app.get("/rag/assets/{asset}")
def rag_asset(asset: str):
    if asset not in {"app.js", "app.css"}:
        raise HTTPException(404)
    return FileResponse(
        _ui / "dist" / asset,
        media_type="text/css" if asset == "app.css" else "application/javascript",
    )
