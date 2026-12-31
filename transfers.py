"""Short-lived uploads to private quarantine, followed by the usual scanner queue."""

import base64
import hashlib
import json
import os
from pathlib import Path

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

import archive_store
import intake


class Upload(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    size: int = Field(ge=1, le=intake.LIMIT)
    sha256: str = Field(pattern="^[0-9a-f]{64}$")


class Receipt(BaseModel):
    ticket: str = Field(min_length=1, max_length=4096)


def install(m):
    @m.app.post("/v1/transfers")
    def issue(data: Upload, request: Request):
        with m.transaction() as c:
            u = m.intake_user(c, request)
            bucket = os.getenv("TV_S3_QUARANTINE")
            if not bucket or bucket == os.getenv("TV_S3_BUCKET"):
                raise HTTPException(503, "Separate quarantine bucket required")
            if not intake.safe_name(data.name) or Path(
                data.name
            ).suffix.lower() not in (
                ".txt",
                ".pdf",
                ".docx",
                ".doc",
                ".xlsx",
                ".xls",
                ".zip",
            ):
                raise HTTPException(422)
            key = "incoming/" + m.uid()
            checksum = base64.b64encode(bytes.fromhex(data.sha256)).decode()
            try:
                url = archive_store.client().generate_presigned_url(
                    "put_object",
                    Params=dict(
                        Bucket=bucket,
                        Key=key,
                        ContentLength=data.size,
                        ChecksumSHA256=checksum,
                        ServerSideEncryption="AES256",
                        IfNoneMatch="*",
                    ),
                    ExpiresIn=300,
                )
            except Exception:
                raise HTTPException(503, "Quarantine signing unavailable")
            claim = dict(
                purpose="quarantine",
                owner=u["id"],
                org=u["org"],
                bucket=bucket,
                key=key,
                file=data.model_dump(),
            )
            ticket = m.vault().encrypt(json.dumps(claim).encode()).decode()
            m.audit(c, u, "quarantine.issue", key)
            return dict(
                url=url,
                ticket=ticket,
                headers={
                    "x-amz-checksum-sha256": checksum,
                    "x-amz-server-side-encryption": "AES256",
                    "If-None-Match": "*",
                },
                expires_in=300,
            )

    @m.app.post("/v1/transfers/complete", status_code=202)
    def complete(data: Receipt, request: Request):
        with m.transaction() as c:
            u = m.intake_user(c, request)
            try:
                claim = json.loads(m.vault().decrypt(data.ticket.encode(), ttl=300))
                if (
                    claim["purpose"] != "quarantine"
                    or claim["owner"] != u["id"]
                    or claim["org"] != u["org"]
                    or claim["bucket"] != os.getenv("TV_S3_QUARANTINE")
                ):
                    raise ValueError()
                file = Upload(**claim["file"])
            except Exception:
                raise HTTPException(400, "Invalid or expired receipt")
        try:
            obj = archive_store.client().get_object(
                Bucket=claim["bucket"], Key=claim["key"]
            )
            try:
                if (
                    obj["ContentLength"] != file.size
                    or obj.get("ServerSideEncryption") != "AES256"
                ):
                    raise HTTPException(422, "Invalid object")
                raw = obj["Body"].read(file.size + 1)
            finally:
                obj["Body"].close()
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, "Quarantined file unavailable")
        if len(raw) != file.size or hashlib.sha256(raw).hexdigest() != file.sha256:
            raise HTTPException(422, "Checksum mismatch")
        with m.transaction() as c:
            u = m.intake_user(c, request)
            if claim["owner"] != u["id"] or claim["org"] != u["org"]:
                raise HTTPException(403)
            return {"status": m.queue(c, u, file.name, raw)}
