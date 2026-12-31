"""Admin-only candidate grid. Expose schema metadata, never arbitrary table contents."""

import json
import re
from pathlib import Path

import psycopg
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

import main
import resume6
from attributes import valid

router = APIRouter()
UI = Path(__file__).parent / "ui"
columns = {
    "company": "current_company",
    "title": "designation",
    "location": "location",
    "total_experience": "total_experience_years",
    "primary_skills": "skills",
}


def admin(c, request):
    u = main.authorize(c, request, "w")
    if u["role"] != "Admin" or not hasattr(c, "conn"):
        raise HTTPException(403, "Admin access required")
    c.execute(
        "SELECT set_config('techvault.user_id',?,true),set_config('techvault.role',?,true)",
        (u["id"], u["role"]),
    )
    return u


@router.get("/database")
def page(request: Request):
    with main.transaction() as c:
        try:
            admin(c, request)
        except HTTPException as e:
            if e.status_code == 401:
                return RedirectResponse("/")
            raise
    return FileResponse(UI / "index.html")


@router.get("/v1/database/tables")
def tables(request: Request):
    with main.transaction() as c:
        u = admin(c, request)
        main.audit(c, u, "database.schema")
        return c.execute("""SELECT n.nspname AS schema,t.relname AS name,
           json_agg(json_build_object('name',a.attname,'type',format_type(a.atttypid,a.atttypmod),'required',a.attnotnull) ORDER BY a.attnum) AS fields
           FROM pg_catalog.pg_class t JOIN pg_catalog.pg_namespace n ON n.oid=t.relnamespace
           JOIN pg_catalog.pg_attribute a ON a.attrelid=t.oid AND a.attnum>0 AND NOT a.attisdropped
           WHERE n.nspname IN ('public','rag') AND t.relkind IN ('r','p') GROUP BY 1,2 ORDER BY 1,2""").fetchall()


def profiles(c, u, cid=None):
    c.execute("set local role techvault_rag_api")
    args = (u["org"], u["id"]) + ((cid,) if cid else ())
    docs = {
        r["candidate_id"]: r
        for r in c.execute(
            """SELECT a.candidate_id,d.id::text AS document_id,d.filename,d.location,d.designation,d.current_company,d.skills,d.total_experience_years
        FROM rag.candidate_access a LEFT JOIN rag.documents d ON d.org=a.org AND d.candidate_id=a.candidate_id AND d.is_active AND d.processing_status='ready'
        WHERE a.org=? AND a.user_id=?"""
            + (" AND a.candidate_id=?" if cid else ""),
            args,
        )
    }
    c.execute("set local role techvault_api")
    rows = c.execute(
        """SELECT c.id,c.name,c.email,c.source,c.created,coalesce(p.state,'New') AS state,
        coalesce(p.revision,0) AS revision,p.details
        FROM candidates c LEFT JOIN profiles p ON p.org=c.org AND p.candidate=c.id
        WHERE c.org=? AND NOT EXISTS(SELECT FROM candidate_controls b WHERE b.org=c.org AND b.candidate=c.id AND b.blocked<>0)
        AND NOT EXISTS(SELECT FROM merges g WHERE g.org=c.org AND g.origin=c.id)"""
        + (" AND c.id=?" if cid else ""),
        (u["org"],) + ((cid,) if cid else ()),
    ).fetchall()
    vault = main.vault()
    for row in rows:
        doc = docs.get(row["id"])
        if doc is None:
            continue
        blob = row.pop("details")
        details = json.loads(vault.decrypt(blob)) if blob else {}
        corrected = details.get("corrections", {})
        row.update(
            document_id=doc["document_id"],
            filename=doc["filename"],
            phone=corrected.get("phone", ""),
        )
        for k, col in columns.items():
            val = doc[col]
            if isinstance(val, list):
                val = ", ".join(val)
            if k == "total_experience" and val is not None:
                val = str(float(val)).removesuffix(".0")
            row[k] = corrected.get(k, val or "")
        row["tags"] = details.get("tags", "")
        if cid:
            row["details"] = details
        if (row["name"] or "").lower().startswith("unverified applicant"):
            row["name"]=""
        yield row


class Filters(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False
    )
    q: str = Field("", max_length=250)
    location: str = Field("", max_length=100)
    skills: str = Field("", max_length=500)
    state: str = ""
    missing: bool = False
    low: float | None = Field(None, ge=0, le=100)
    high: float | None = Field(None, ge=0, le=100)
    sort: str = "name"
    desc: bool = False
    page: int = Field(1, ge=1)
    size: int = Field(50, ge=1, le=100)


@router.post("/v1/database/list")
def listing(request: Request, f: Filters):
    if f.low is not None and f.high is not None and f.high < f.low:
        raise HTTPException(422, "Check the experience range.")
    if f.sort not in {"name", "email", "state", "source", "created", *columns}:
        raise HTTPException(422, "Unknown sort field")
    with main.transaction() as c:
        u = admin(c, request)
        rows = list(profiles(c, u))
        main.audit(c, u, "database.list")
    skills = {s.strip().casefold() for s in f.skills.split(",") if s.strip()}

    def matches(r):
        if f.state and r["state"] != f.state:
            return False
        if f.missing and r["name"]:
            return False
        if f.location.casefold() not in r["location"].casefold():
            return False
        if not skills.issubset(
            {s.strip().casefold() for s in r["primary_skills"].split(",")}
        ):
            return False
        if f.low is not None or f.high is not None:
            num = re.match(r"\d+(?:\.\d+)?", r["total_experience"])
            if not num or not (f.low or 0) <= float(num[0]) <= (
                100 if f.high is None else f.high
            ):
                return False
        text = " ".join(str(v or "") for v in r.values()).casefold()
        return all(word in text for word in f.q.casefold().split())

    filtered = [r for r in rows if matches(r)]

    def sortkey(r):
        v = r[f.sort]
        if f.sort == "total_experience":
            num = re.match(r"\d+(?:\.\d+)?", v)
            v = float(num[0]) if num else -1
        return (
            v.casefold() if isinstance(v, str) else v if v is not None else "",
            r["id"],
        )

    filtered.sort(key=sortkey, reverse=f.desc)
    start = (f.page - 1) * f.size
    return dict(
        counts={
            "pending": sum(r["state"] == "Pending Review" for r in rows),
            "missing": sum(not r["name"] for r in rows),
            "shortlisted": sum(r["state"] == "Shortlisted" for r in rows),
        },
        total=len(rows),
        count=len(filtered),
        rows=filtered[start : start + f.size],
        states=main.STATES,
    )


def person(c, u, cid):
    row = next(profiles(c, u, cid), None)
    if not row:
        raise HTTPException(404, "Profile unavailable")
    return row


@router.get("/v1/database/profile/{cid}")
def profile(request: Request, cid: str):
    with main.transaction() as c:
        u = admin(c, request)
        row = person(c, u, cid)
        details = row.pop("details")
        versions = c.execute(
            """select l.version,l.linked,u.filename,u.fingerprint from resume_links l join uploads u on u.id=l.upload and u.org=l.org
            where l.org=? and l.candidate=? order by l.version desc""",
            (u["org"], cid),
        ).fetchall()
        events = c.execute(
            "select event,created from profile_events where org=? and candidate=? order by created desc,id desc limit 15",
            (u["org"], cid),
        ).fetchall()
        c.execute("set local role techvault_rag_api")
        active = c.execute(
            "select encode(file_hash,'hex') as fp from rag.documents where org=? and candidate_id=? and is_active",
            (u["org"], cid),
        ).fetchone()
        c.execute("set local role techvault_api")
        for v in versions:
            v["active"] = bool(active and v.pop("fingerprint") == active["fp"])
            v.pop("fingerprint", None)
        selected = next((v["version"] for v in versions if v["active"]), None)
        linked = c.execute(
            "SELECT u.result FROM resume_links l JOIN uploads u ON u.id=l.upload AND u.org=l.org WHERE l.org=? AND l.candidate=? AND l.version=coalesce(?::integer,l.version) ORDER BY l.version DESC LIMIT 1",
            (u["org"], cid, selected),
        ).fetchone()
        data = (
            json.loads(main.vault().decrypt(linked["result"]))
            if linked and linked["result"]
            else {}
        )
        if "phone" not in details.get("corrections", {}):
            row["phone"] = next(
                (a["value"] for a in data.get("fields", []) if a["field"] == "phone"),
                "",
            )
        c.execute("set local role techvault_rag_api")
        chunk = c.execute(
            "select content from rag.chunks where candidate_id=? and org=? and document_id=? order by chunk_index limit 1",
            (cid, u["org"], row["document_id"]),
        ).fetchone()
        c.execute("set local role techvault_api")
        main.audit(c, u, "profile.view", cid)
        return dict(
            row,
            excerpt=chunk["content"] if chunk else "",
            versions=versions,
            structured=resume6.migrated(data,row,details),
            templates=resume6.edit_schema(),
            evidence=data.get("evidence6",[]),
            review_name=row["state"]=="Pending Review" or any(
                f["field"]=="full_name" and f["confidence"]<0.9 for f in data.get("evidence6",[])
            ),
            events=events,
        )


class Patch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)
    document_id: str | None
    changes: dict[str, str] = Field(max_length=10)
    structured: dict = Field(default_factory=dict)


@router.post("/v1/database/profile/{cid}")
def save(request: Request, cid: str, data: Patch):
    changes = {k: v.strip() for k, v in data.changes.items()}
    if not changes and not data.structured:
        raise HTTPException(422,"No changes")
    template=resume6.edit_schema()
    try:
        if len(json.dumps(data.structured))>180000:
            raise ValueError()
        extra={k:resume6.checked(v,template[k]) for k,v in data.structured.items()}
    except (KeyError,ValueError,TypeError):
        raise HTTPException(422,"Check profile fields") from None
    for k, v in changes.items():
        if (
            k not in {"name", "state", "email", "phone", "tags", *columns}
            or re.search(r"[\x00-\x1f]", v)
            or len(v) > 1000
        ):
            raise HTTPException(422, "Invalid field")
        if k == "phone" and not v:
            raise HTTPException(
                422, "Enter a replacement number or cancel the mobile edit."
            )
        if k == "name" and (not v or v.lower().startswith(("unverified applicant","name not found")) or len(v) > 120 or not any(ch.isalpha() for ch in v)):
            raise HTTPException(422, "Enter a name")
        if k == "state" and v not in main.STATES:
            raise HTTPException(422, "Invalid status")
        if k == "tags" and len(v) > 250:
            raise HTTPException(422, "Tags are too long")
        if k in ("email", "phone") and v and (not valid(k, v) or len(v) > 254):
            raise HTTPException(422, "Check " + k)
        if (
            k == "total_experience"
            and v
            and (not re.fullmatch(r"\d{1,3}(\.\d{1,2})?", v) or float(v) > 100)
        ):
            raise HTTPException(422, "Enter years between 0 and 100")
    try:
        with main.transaction() as c:
            u = admin(c, request)
            org = u["org"]
            main.require_active(c, u, cid)
            c.execute(
                "SELECT revision FROM profiles WHERE org=? AND candidate=? FOR UPDATE",
                (org, cid),
            )
            row = person(c, u, cid)
            if (
                row["revision"] != data.revision
                or row["document_id"] != data.document_id
            ):
                raise HTTPException(
                    409, "Profile changed. Reopen the record before saving."
                )
            details = row["details"]
            original = {k:row.get(k) for k in changes}
            if extra or "phone" in changes:
                linked=c.execute("""select u.result from resume_links l join uploads u on u.org=l.org and u.id=l.upload
                    where l.org=? and l.candidate=? order by l.version desc limit 1""",(org,cid)).fetchone()
                parsed=json.loads(main.vault().decrypt(linked["result"])) if linked and linked["result"] else {}
                prior=resume6.migrated(parsed,row,details)
                original["structured"]={k:prior[k] for k in extra}
                if "phone" in changes and not original["phone"]:
                    original["phone"]=next(iter(prior["phones"]),None)
                details.setdefault("profile6",{}).update(extra)
            corrections = details.setdefault("corrections", {})
            email = changes.get("email", row["email"]) or None
            if email and "email" in changes:
                email = email.lower()
                if c.execute(
                    "select 1 from candidates where org=? and lower(email)=? and id<>?",
                    (org, email, cid),
                ).fetchone():
                    raise HTTPException(409, "Email belongs to another profile")
            for key in ("name","email"):
                if key in changes:
                    c.execute("update candidates set "+key+"=? where id=? and org=?",
                              (email if key=="email" else changes[key],cid,org))
            if "tags" in changes:
                details["tags"] = changes["tags"]
            for k in changes.keys() & (columns.keys() | {"phone"}):
                if changes[k]:
                    corrections[k] = changes[k]
                else:
                    corrections.pop(k, None)
            state = changes.get("state", row["state"])
            sealed = main.vault().encrypt(json.dumps(details).encode())
            changed = c.execute(
                """INSERT INTO profiles(candidate,org,state,revision,details) VALUES(?,?,?,1,?)
                ON CONFLICT(candidate) DO UPDATE SET state=excluded.state,revision=profiles.revision+1,details=excluded.details
                WHERE profiles.org=excluded.org AND profiles.revision=?""",
                (cid, org, state, sealed, data.revision),
            )
            if changed.rowcount != 1:
                raise HTTPException(409, "Reload the profile.")
            if row["document_id"]:
                c.execute("set local role techvault_rag_worker")
                values = []
                updates = []
                for k, col in columns.items():
                    if k not in changes:
                        continue
                    v = changes[k] or None
                    if k == "primary_skills":
                        v = list(
                            dict.fromkeys(
                                t.strip() for t in changes[k].split(",") if t.strip()
                            )
                        )
                    updates.append(col + "=?")
                    values.append(v)
                if (
                    updates
                    and c.execute(
                        "UPDATE rag.documents SET "
                        + ",".join(updates)
                        + " WHERE org=? AND candidate_id=? AND id=? AND is_active",
                        (*values, org, cid, row["document_id"]),
                    ).rowcount
                    != 1
                ):
                    raise HTTPException(409, "Résumé changed. Reopen the profile.")
                c.execute("set local role techvault_api")
            main.timeline(
                c,
                u,
                cid,
                "profile.update.database",
                json.dumps(dict(before=original,after=dict(changes,structured=extra))),
            )
            return {"revision": data.revision + 1}
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "Duplicate email or concurrent edit") from None
