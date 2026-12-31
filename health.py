"""Health, readiness, structured logging and system status."""

import json
import logging
import os
import shutil
import time

from fastapi import HTTPException, Request

import ai_provider
import config


class JsonFormatter(logging.Formatter):
    def format(self, record):
        out = dict(ts=int(record.created), level=record.levelname, logger=record.name, msg=record.getMessage())
        for key in ("method", "path", "status", "ms", "request"):
            if hasattr(record, key):
                out[key] = getattr(record, key)
        if record.exc_info:
            out["error"] = record.exc_info[0].__name__  # never the message: it may contain candidate data
        return json.dumps(out)


def setup_logging():
    root = logging.getLogger("techvault")
    if not any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        root.addHandler(handler)
    root.setLevel(config.log_level())
    root.propagate = False
    return root


def ocr_status():
    import ocr

    return ocr.status()


def components(m, deep=False):
    out = {}
    try:
        with m.transaction() as c:
            c.execute("SELECT 1").fetchone()
            row = c.execute("SELECT max(version) AS v FROM schema_history").fetchone()
        out["database"] = dict(status="ready", schema_version=row["v"])
    except Exception as exc:
        out["database"] = dict(status="unavailable", error=type(exc).__name__)
    out["storage_key"] = dict(status="ready" if os.getenv("TECHVAULT_KEY") else "missing")
    if deep:
        provider = ai_provider.llm()
        out["llm"] = provider.health() if provider else dict(status="disabled")
        emb = ai_provider.embedder()
        out["embedder"] = dict(status="ready", id=emb.id, dim=emb.dim, semantic=emb.id.startswith("minilm"))
        out["ocr"] = ocr_status()
        free = shutil.disk_usage(config.data_dir()).free
        out["disk"] = dict(status="ready" if free > 200 * 2**20 else "low", free_mb=free // 2**20)
    return out


def install(m):
    app = m.app
    setup_logging()
    log = logging.getLogger("techvault.http")

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        # path only: query strings may carry candidate search terms
        log.info("request", extra=dict(method=request.method, path=request.url.path, status=response.status_code,
                                       ms=int((time.perf_counter() - started) * 1000)))
        return response

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        parts = components(m)
        ok = all(p["status"] == "ready" for p in parts.values())
        if not ok:
            raise HTTPException(503, detail=parts)
        return dict(status="ready", components=parts)

    @app.get("/v1/ats/session")
    def ats_session(request: Request):
        from ats_common import READ_ROLES, WRITE_ROLES

        with m.transaction() as c:
            u = m.authorize(c, request)
            return dict(role=u["role"], read=u["role"] in READ_ROLES, write=u["role"] in WRITE_ROLES, admin=u["role"] == "Admin")

    @app.get("/v1/system/status")
    def status(request: Request):
        with m.transaction() as c:
            u = m.admin(c, request)
            m.audit(c, u, "system.status")
        return dict(status="ok", components=components(m, deep=True), version=config.env("TV_VERSION", "ats-1.0"))
