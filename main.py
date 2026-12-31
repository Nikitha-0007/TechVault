import getpass
import hashlib
import json
import os
import secrets
import sqlite3
import time
import uuid
from pathlib import Path

import pyotp
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

import intake
from storage import connect, migrate, psycopg

root = Path(__file__).parent
db = Path(os.getenv("LOCALAPPDATA", ".")) / "techvault-dev.db"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
import config as _config

app.add_middleware(TrustedHostMiddleware, allowed_hosts=_config.trusted_hosts())
roles = {
    "Admin": "rw",
    "Recruiter": "rw",
    "Management": "r",
    "Bench": "r",
    "Vendor": "",
}


def uid():
    return str(uuid.uuid4())


def now():
    return int(time.time())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def derive(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=67108864
    )


db = os.getenv("TECHVAULT_DATABASE", db)


def transaction():
    return connect(db)


def vault():
    return Fernet(os.environ["TECHVAULT_KEY"].encode())


def initialize():
    with connect(db, schema=True) as c:
        migrate(c)


def enroll(email):
    seed = pyotp.random_base32()
    with transaction() as c:
        u = c.execute("SELECT * FROM users WHERE email=?", (email.lower(),)).fetchone()
        if not u:
            raise ValueError("Unknown user")
        c.execute(
            "INSERT INTO factors(uid,seed) VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET seed=excluded.seed, challenge=NULL,last_tick=-1",
            (u["id"], vault().encrypt(seed.encode())),
        )
        c.execute("DELETE FROM sessions WHERE uid=?", (u["id"],))
        audit(c, u, "factor.enroll")
    return seed


def provision(org, email, password, role):
    if len(password) < 14 or role not in roles or not org.strip() or "@" not in email:
        raise ValueError(
            "Check organization, role, email and 14 character password minimum"
        )
    with connect(db, schema=True) as c:
        migrate(c)
        salt = secrets.token_bytes(16)
        c.execute(
            "INSERT INTO users(id,org,email,role,salt,secret) VALUES(?,?,?,?,?,?)",
            (
                uid(),
                org.strip(),
                email.strip().lower(),
                role,
                salt,
                derive(password, salt),
            ),
        )


def sign_event(event):
    import hmac

    key = os.environ["TV_AUDIT_KEY"].encode()
    return hmac.digest(
        key, json.dumps(event, separators=(",", ":")).encode(), "sha256"
    ).hex()


def audit(c, u, action, target=""):
    if u and action.startswith(
        (
            "candidate.create",
            "candidate.delete",
            "profile.update",
            "resume.link",
            "duplicate.",
            "excel.create",
            "excel.update",
        )
    ):
        c.execute(
            "INSERT INTO search_epochs VALUES(?,?) ON CONFLICT(org) DO UPDATE SET epoch=excluded.epoch",
            (u["org"], uid()),
        )
    event = (
        uid(),
        u["id"] if u else None,
        u["role"] if u else None,
        action,
        target,
        now(),
    )
    c.execute("INSERT INTO audit VALUES(?,?,?,?,?,?)", event)
    if os.getenv("TV_AUDIT_KEY"):
        c.execute(
            "INSERT INTO audit_signatures VALUES(?,?)", (event[0], sign_event(event))
        )


def audit_check(c):
    rows = c.execute(
        "SELECT a.*,s.signature FROM audit a LEFT JOIN audit_signatures s ON a.id=s.event_id"
    )
    result = {"unsigned": 0, "invalid": 0, "valid": 0}
    for row in rows:
        values = [row[k] for k in ("id", "actor", "role", "action", "resource", "at")]
        sig = row["signature"]
        result[
            "unsigned"
            if not sig
            else "valid"
            if secrets.compare_digest(sig, sign_event(values))
            else "invalid"
        ] += 1
    return result


@app.middleware("http")
async def protect(request, call_next):
    if request.method == "POST" and request.headers.get("x-techvault") != "1":
        return Response(status_code=403)
    if secure and request.url.scheme != "https":
        return Response(status_code=403)
    if request.method == "POST" and request.url.path in {
        "/v1/login",
        "/v1/verify",
        "/v1/forgot",
        "/v1/activate",
        "/v1/refresh",
    }:
        if not await run_in_threadpool(
            rate_allowed, request.client.host, request.url.path
        ):
            return Response(status_code=429, headers={"Retry-After": "60"})
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    if request.url.path in ("/database", "/rag"):
        response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    return response


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=512)


class Verify(BaseModel):
    email: str = Field(max_length=254)
    code: str = Field(pattern=r"^[0-9]{6}$")


class Person(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    source: str = Field(min_length=1, max_length=80)


def deliver(code):
    print("Local verification code", code, flush=True)


import smtplib
import ssl
from email.message import EmailMessage
from typing import Literal

secure = os.getenv("TV_HTTPS") == "1"
if secure and (
    len(os.getenv("TV_AUDIT_KEY", "")) < 32
    or not os.getenv("TV_SMTP_HOST")
    or not os.getenv("TV_MAIL_FROM")
):
    raise RuntimeError("HTTPS mode requires audit key and SMTP configuration")


def dispatch(email, subject, value):
    host = os.getenv("TV_SMTP_HOST")
    if not host:
        if secure:
            raise HTTPException(503, "Mail unavailable")
        return deliver(value)
    msg = EmailMessage()
    msg["From"] = os.environ["TV_MAIL_FROM"]
    msg["To"] = email
    msg["Subject"] = "TechVault " + subject
    msg.set_content("Enter this one-time code in TechVault. Never share it.\n" + value)
    try:
        with smtplib.SMTP(
            host, int(os.getenv("TV_SMTP_PORT", "587")), timeout=10
        ) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if os.getenv("TV_SMTP_USER"):
                smtp.login(os.environ["TV_SMTP_USER"], os.environ["TV_SMTP_PASSWORD"])
            smtp.send_message(msg)
    except OSError:
        raise HTTPException(503, "Mail unavailable")


def rights(c, u):
    if u["role"] in roles:
        return roles[u["role"]]
    row = c.execute(
        "SELECT rights FROM grants_local WHERE org=? AND role=?", (u["org"], u["role"])
    ).fetchone()
    return row["rights"] if row else ""


def admin(c, r):
    u = authorize(c, r)
    if u["role"] != "Admin":
        raise HTTPException(403, "Administrator required")
    return u


class Address(BaseModel):
    email: str = Field(
        pattern=r"^[a-zA-Z0-9._+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", max_length=254
    )


class Invitation(Address):
    role: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9 _-]{0,39}$")


class Grant(BaseModel):
    role: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9 _-]{0,39}$")
    rights: Literal["r", "rw", ""]


class Activation(BaseModel):
    ticket: str = Field(min_length=40, max_length=64)
    password: str = Field(min_length=14, max_length=512)


@app.post("/v1/roles")
def grant(data: Grant, request: Request):
    with transaction() as c:
        u = admin(c, request)
        if data.role.lower() in {s.lower() for s in roles}:
            raise HTTPException(409, "Reserved role")
        c.execute(
            "INSERT INTO grants_local VALUES(?,?,?) ON CONFLICT(org,role) DO UPDATE SET rights=excluded.rights",
            (u["org"], data.role, data.rights),
        )
        c.execute(
            "DELETE FROM sessions WHERE uid IN (SELECT id FROM users WHERE org=? AND role=?)",
            (u["org"], data.role),
        )
        audit(c, u, "role.change." + data.rights, data.role)
    return {"saved": True}


def issue(c, email, org, role, purpose):
    token = secrets.token_urlsafe(32)
    c.execute(
        "INSERT INTO tickets VALUES(?,?,?,?,?,?) ON CONFLICT(email,purpose) DO UPDATE SET hash=excluded.hash,expiry=excluded.expiry,role=excluded.role,org=excluded.org",
        (digest(token), email, org, role, purpose, now() + 900),
    )
    return token


@app.post("/v1/invite")
def invite(data: Invitation, request: Request):
    email = data.email.lower()
    with transaction() as c:
        u = admin(c, request)
        if (
            data.role not in roles
            and not c.execute(
                "SELECT 1 FROM grants_local WHERE org=? AND role=?",
                (u["org"], data.role),
            ).fetchone()
        ):
            raise HTTPException(422, "Unknown role")
        if c.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
            return {"requested": True}
        token = issue(c, email, u["org"], data.role, "activate")
        audit(c, u, "invite", data.role)
    dispatch(email, "activation", token)
    return {"requested": True}


@app.post("/v1/forgot")
def forgot(data: Address):
    email = data.email.lower()
    with transaction() as c:
        u = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if u:
            token = issue(c, email, u["org"], u["role"], "reset")
            audit(c, u, "reset.request")
    if u:
        try:
            dispatch(email, "password reset", token)
        except HTTPException:
            pass
    return {"requested": True}


@app.post("/v1/activate")
def activate(data: Activation):
    with transaction() as c:
        t = c.execute(
            "DELETE FROM tickets WHERE hash=? AND expiry>? RETURNING *",
            (digest(data.ticket), now()),
        ).fetchone()
        if not t:
            raise HTTPException(400, "Invalid or expired code")
        salt = secrets.token_bytes(16)
        key = derive(data.password, salt)
        if t["purpose"] == "activate":
            if not c.execute(
                "INSERT INTO users(id,org,email,role,salt,secret) VALUES(?,?,?,?,?,?) ON CONFLICT(email) DO NOTHING",
                (uid(), t["org"], t["email"], t["role"], salt, key),
            ).rowcount:
                raise HTTPException(409, "Unavailable")
        else:
            c.execute(
                "UPDATE users SET salt=?,secret=?,expires=0,code=NULL,locked=0,failures=0 WHERE email=? AND org=?",
                (salt, key, t["email"], t["org"]),
            )
        u = c.execute("SELECT * FROM users WHERE email=?", (t["email"],)).fetchone()
        c.execute("DELETE FROM sessions WHERE uid=?", (u["id"],))
        audit(c, u, t["purpose"] + ".complete")
    return {"saved": True}


def start_session(c, u, response, deadline):
    access = secrets.token_urlsafe(32)
    refresh = secrets.token_urlsafe(32)
    lifetime = min(900, deadline - now())
    c.execute(
        "INSERT INTO sessions VALUES(?,?,?)",
        (digest(access), u["id"], now() + lifetime),
    )
    c.execute(
        "INSERT INTO renewals VALUES(?,?,?,?)",
        (digest(refresh), digest(access), deadline, now() + 1800),
    )
    for name, value, ttl in [
        ("session", access, lifetime),
        ("refresh", refresh, min(1800, deadline - now())),
    ]:
        response.set_cookie(
            name, value, httponly=True, secure=secure, samesite="strict", max_age=ttl
        )
    return access


@app.post("/v1/refresh")
def renew(request: Request, response: Response):
    with transaction() as c:
        t = c.execute(
            "DELETE FROM renewals WHERE hash=? AND idle>? AND deadline>? RETURNING *",
            (digest(request.cookies.get("refresh", "")), now(), now()),
        ).fetchone()
        if not t:
            raise HTTPException(401, "Sign in again")
        u = c.execute(
            "SELECT users.* FROM sessions JOIN users ON users.id=sessions.uid WHERE token=?",
            (t["access_id"],),
        ).fetchone()
        if not u:
            raise HTTPException(401, "Sign in again")
        c.execute("DELETE FROM sessions WHERE token=?", (t["access_id"],))
        start_session(c, u, response, t["deadline"])
        audit(c, u, "session.rotate")
    return {"renewed": True}


def authenticate(data, nonce, response):
    verifying = isinstance(data, Verify)
    with transaction() as c:
        u = c.execute(
            "SELECT * FROM users WHERE email=?", (data.email.strip().lower(),)
        ).fetchone()
        if verifying:
            factor = (
                c.execute("SELECT * FROM factors WHERE uid=?", (u["id"],)).fetchone()
                if u
                else None
            )
            tick = now() // 30
            ok = (
                factor and factor["challenge"] == digest(nonce) and u["expires"] > now()
            )
            if ok and factor["seed"]:
                otp = pyotp.TOTP(vault().decrypt(factor["seed"]).decode())
                ok = tick > factor["last_tick"] and otp.at(tick * 30) == data.code
            elif ok:
                ok = secrets.compare_digest(digest(nonce + data.code), u["code"])
        else:
            key = derive(data.password, u["salt"] if u else bytes(16))
            ok = u and secrets.compare_digest(key, u["secret"])
        if not ok or u["locked"] > now():
            if u and u["locked"] <= now():
                count = u["failures"] + 1
                c.execute(
                    "UPDATE users SET failures=?,locked=?,expires=CASE WHEN ?>=5 THEN 0 ELSE expires END WHERE id=?",
                    (count % 5, now() + 900 if count >= 5 else 0, count, u["id"]),
                )
            audit(c, u, "verify.failed" if verifying else "login.failed")
            return None
        if verifying:
            c.execute(
                "UPDATE factors SET challenge=NULL,last_tick=? WHERE uid=?",
                (tick, u["id"]),
            )
            token = start_session(c, u, response, now() + 28800)
            c.execute(
                "UPDATE users SET code=NULL,expires=0,failures=0 WHERE id=?", (u["id"],)
            )

            audit(c, u, "verified")
            return token
        c.execute(
            "INSERT INTO factors(uid,challenge) VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET challenge=excluded.challenge",
            (u["id"], digest(nonce)),
        )
        seeded = c.execute(
            "SELECT seed FROM factors WHERE uid=?", (u["id"],)
        ).fetchone()["seed"]
        code = f"{secrets.randbelow(1000000):06d}"
        c.execute(
            "UPDATE users SET code=?,expires=? WHERE id=?",
            (digest(nonce + code), now() + 300, u["id"]),
        )
        audit(c, u, "challenge")
        return "app" if seeded else code


@app.post("/v1/login")
def login(data: Login, response: Response):
    nonce = secrets.token_urlsafe(32)
    code = authenticate(data, nonce, response)
    if not code:
        raise HTTPException(401, "Sign-in failed")
    response.set_cookie(
        "challenge", nonce, secure=secure, httponly=True, samesite="strict", max_age=300
    )
    if code != "app":
        dispatch(data.email.strip().lower(), "sign-in", code)
    return {
        "verification": True,
        "method": "authenticator"
        if code == "app"
        else ("email" if os.getenv("TV_SMTP_HOST") else "terminal"),
    }


@app.post("/v1/verify")
def verify(data: Verify, response: Response, request: Request):
    token = authenticate(data, request.cookies.get("challenge", ""), response)
    response.delete_cookie("challenge")
    if not token:
        raise HTTPException(401, "Invalid or expired code")

    return {"verified": True}


def authorize(c, r, permission=""):
    u = c.execute(
        "SELECT users.* FROM sessions JOIN users ON users.id=sessions.uid WHERE token=? AND sessions.expires>?",
        (digest(r.cookies.get("session", "")), now()),
    ).fetchone()
    if not u:
        raise HTTPException(401, "Sign in again")
    if hasattr(c, "conn"):
        c.execute("SELECT set_config('techvault.org', ?, true)", (u["org"],))
    if permission and permission not in rights(c, u):
        raise HTTPException(403, "Access denied")
    return u


@app.post("/v1/logout-all")
def logout(request: Request, response: Response):
    with transaction() as c:
        u = authorize(c, request)
        c.execute("DELETE FROM sessions WHERE uid=?", (u["id"],))
        c.execute("UPDATE users SET expires=0 WHERE id=?", (u["id"],))
        audit(c, u, "logout.all")
    response.delete_cookie("session")
    response.delete_cookie("refresh")
    return {"revoked": True}


@app.get("/v1/candidates")
def candidates(request: Request, q: str = "", archived: bool = False, minimum: int = 0):
    with transaction() as c:
        u = authorize(c, request, "r")
        audit(c, u, "candidate.list")
        return [
            dict(row)
            for row in c.execute(
                "SELECT c.id,c.name,c.email,c.source,coalesce(p.state,'New') AS state,l.score,l.stack FROM candidates c LEFT JOIN resume_links l ON l.org=c.org AND l.candidate=c.id AND l.version=(SELECT max(x.version) FROM resume_links x WHERE x.org=c.org AND x.candidate=c.id) LEFT JOIN profiles p ON p.candidate=c.id AND p.org=c.org WHERE c.org=? AND NOT EXISTS(SELECT 1 FROM merges g WHERE g.org=c.org AND g.origin=c.id) AND (coalesce(p.state,'New')='Archived')=? AND coalesce(l.score,0)>=? AND lower(name||' '||coalesce(email,'')||' '||coalesce(l.stack,'')||' '||coalesce(l.skills,'')) LIKE lower(?) ESCAPE '!' ORDER BY created DESC,id DESC LIMIT 100",
                (
                    u["org"],
                    archived,
                    minimum,
                    "%"
                    + q.replace("!", "!!").replace("%", "!%").replace("_", "!_")
                    + "%",
                ),
            )
        ]


@app.post("/v1/candidates", status_code=201)
def create(data: Person, request: Request):
    with transaction() as c:
        u = authorize(c, request, "w")
        key = uid()
        try:
            c.execute(
                "INSERT INTO candidates VALUES(?,?,?,?,?,?,?)",
                (
                    key,
                    u["org"],
                    data.name,
                    data.email.lower(),
                    data.source,
                    u["id"],
                    now(),
                ),
            )
        except (sqlite3.IntegrityError, psycopg.errors.UniqueViolation):
            raise HTTPException(409, "Email already recorded")
        audit(c, u, "candidate.create", key)
        return {"id": key}


@app.get("/app.js")
def script():
    return Response((root / "app.js").read_bytes(), media_type="application/javascript")


@app.get("/ats.js")
def ats_script():
    return Response((root / "ats.js").read_bytes(), media_type="application/javascript")


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    with transaction() as c:
        try:
            user = authorize(c, request)
            role = user["role"]
            allowed = rights(c, user)
        except HTTPException:
            role = None
            allowed = ""
    page = (
        "login"
        if not role
        else "bank"
        if allowed
        else "vendor"
        if role == "Vendor"
        else "restricted"
    )
    return (
        (root / "shell.html")
        .read_text(encoding="utf8")
        .replace("CONTENT", (root / (page + ".html")).read_text(encoding="utf8"))
        .replace(
            "<nav id=nav>",
            ('<a href="/database" style="display:block;padding:12px 20px;color:#85ead7">Candidate database</a>' if role == "Admin" else "")
            + '<a href="/rag" style="display:block;padding:12px 20px;color:#85ead7">Candidate search</a><nav id=nav>'
            if getattr(app.state, "rag_ui", False) and role in {"Admin", "Recruiter"}
            else "<nav id=nav>",
        )
        .replace("SESSIONLABEL", "Temporary review" if os.getenv("TV_REVIEW_SESSION")=="1" else "Local pilot")
        .replace("THEME", (root / "theme.css").read_text(encoding="utf8"))
        .replace("AUTOPROFILE", "checked" if role == "Admin" and os.getenv("TV_LAPTOP_BACKUP") == "1" else "disabled")
        .replace("ADMINMODE", "" if role == "Admin" else "hidden")
        .replace("UPLOADMODE", "" if role == "Bench" or "w" in allowed else "hidden")
        .replace("EDITMODE", "" if "w" in allowed else "hidden")
    )


if __name__ == "__main__":
    import sys

    if "audit-check" in sys.argv:
        with transaction() as c:
            print(audit_check(c))
        sys.exit()
    if "migrate" in sys.argv:
        initialize()
        sys.exit()
    if "enroll" in sys.argv:
        print(enroll(input("Email: ")))
        sys.exit()
    provision(
        input("Organization ID: "),
        input("Email: "),
        getpass.getpass("Password (14+): "),
        input("Role (Admin/Recruiter/Management/Bench/Vendor): "),
    )


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": "Check the entered fields."}, status_code=422)


def queue(c, u, name, data, auto_profile=False):
    key = uid()
    fingerprint = hashlib.sha256(data).hexdigest()
    encrypted = vault().encrypt(data)
    inserted = c.execute(
        "INSERT INTO uploads(id,org,actor,filename,fingerprint,status,payload,created,auto_profile) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(org,fingerprint) DO NOTHING",
        (key, u["org"], u["id"], name, fingerprint, "queued", encrypted, now(), int(auto_profile)),
    ).rowcount
    audit(c, u, "upload.queued" if inserted else "upload.duplicate", key)
    return "queued" if inserted else "duplicate"


def may_upload(c, u):
    if u["role"] == "Vendor":
        return bool(
            c.execute(
                "SELECT 1 FROM vendor_profiles WHERE org=? AND member=? AND agreement='Active'",
                (u["org"], u["id"]),
            ).fetchone()
        )
    return u["role"] == "Bench" or "w" in rights(c, u)


def intake_user(c, request):
    u = authorize(c, request, "r")
    if not may_upload(c, u):
        raise HTTPException(403)
    return u


def store_upload(request, name, data, partner=False):
    with transaction() as c:
        if partner:
            u = authorize(c, request)
            if u["role"] != "Vendor" or not may_upload(c, u):
                raise HTTPException(403)
        else:
            u = intake_user(c, request)
        if (
            not data
            or not intake.safe_name(name)
            or Path(name).suffix.lower()
            not in (".txt", ".pdf", ".docx", ".zip", ".doc", ".xls", ".xlsx", ".rtf", ".png", ".jpg", ".jpeg", ".tif", ".tiff")
        ):
            raise HTTPException(422, "Unsupported file")
        if not os.getenv("TECHVAULT_KEY"):
            raise HTTPException(503, "Storage key unavailable")
        auto = not partner and request.headers.get("X-TechVault-Auto") == "1"
        if auto and (u["role"] != "Admin" or os.getenv("TV_LAPTOP_BACKUP") != "1"):
            raise HTTPException(403, "Automatic profiles require the local administrator")
        outcome = queue(c, u, name, data, auto_profile=auto)
        return {"status": "received" if partner else outcome}


@app.post("/v1/partner/upload", status_code=202)
async def partner_upload(request: Request, name: str):
    with transaction() as c:
        u = authorize(c, request)
        if u["role"] != "Vendor" or not may_upload(c, u):
            raise HTTPException(403)
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > intake.LIMIT:
            raise HTTPException(413)
        payload.extend(chunk)
    return await run_in_threadpool(store_upload, request, name, bytes(payload), True)


@app.post("/v1/uploads", status_code=202)
async def upload(request: Request, name: str):
    with transaction() as c:
        intake_user(c, request)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > intake.LIMIT:
            raise HTTPException(413, "Maximum 20 MiB")
        data.extend(chunk)
    return await run_in_threadpool(store_upload, request, name, bytes(data))


@app.get("/v1/uploads")
def history(request: Request):
    with transaction() as c:
        u = intake_user(c, request)
        audit(c, u, "upload.list")
        rows = c.execute(
            "SELECT id,filename,status,result FROM uploads WHERE org=? AND (? <> 'Bench' OR actor=?) ORDER BY created DESC,id LIMIT 150",
            (u["org"], u["role"], u["id"]),
        ).fetchall()
        return [
            dict(
                dict(r),
                result=json.loads(vault().decrypt(r["result"]))
                if r["result"]
                else None,
            )
            for r in rows
        ]


@app.post("/v1/uploads/{key}/retry")
def retry(key: str, request: Request):
    with transaction() as c:
        u = intake_user(c, request)
        if not c.execute(
            "UPDATE uploads SET status='queued',attempts=0,lease=0 WHERE org=? AND id=? AND (? <> 'Bench' OR actor=?) AND status IN ('scanner unavailable','failed','Scanned resume: needs OCR','Parsing failed')",
            (u["org"], key, u["role"], u["id"]),
        ).rowcount:
            raise HTTPException(404, "No retryable file")
        audit(c, u, "upload.retry", key)
        return {"status": "queued"}


@app.post("/v1/uploads/{key}/reprocess")
def reprocess(key: str, request: Request):
    """Run extraction again (for example after a model or OCR upgrade). Only files still awaiting review qualify;
    approved files already created a candidate and are never overwritten."""
    with transaction() as c:
        u = intake_user(c, request)
        if not c.execute(
            "UPDATE uploads SET status='queued',attempts=0,lease=0,result=NULL WHERE org=? AND id=? AND (? <> 'Bench' OR actor=?) AND status='review'",
            (u["org"], key, u["role"], u["id"]),
        ).rowcount:
            raise HTTPException(404, "Only files awaiting review can be reprocessed")
        audit(c, u, "upload.reprocess", key)
        return {"status": "queued"}


def rate_allowed(ip, path):
    with transaction() as c:
        c.execute("DELETE FROM throttle WHERE expiry<=?", (now(),))
        row = c.execute(
            "INSERT INTO throttle VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET hits=throttle.hits+1 RETURNING hits",
            (digest(ip + path), now() + 60),
        ).fetchone()
        return row["hits"] <= (5 if path == "/v1/forgot" else 60)


import intelligence
from attributes import FIELDS

STATES = [
    "New",
    "Processing",
    "Pending Review",
    "Verified",
    "Available",
    "Contacted",
    "Interested",
    "Screening",
    "Shortlisted",
    "Submitted",
    "Selected",
    "Placed",
    "Archived",
]


class Review(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(
        default=None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254
    )
    incomplete: bool = False
    candidate: str | None = None


class Update(BaseModel):
    revision: int = Field(ge=0)
    state: str
    note: str = Field(default="", max_length=2000)
    corrections: dict[str, str] = Field(default_factory=dict, max_length=66)
    tags: str = Field(default="", max_length=250)
    consent: Literal["Unknown", "Granted", "Withdrawn"] = "Unknown"


class Control(BaseModel):
    revision: int = Field(ge=0)
    bench: bool
    blocked: bool
    reason: str = Field(min_length=1, max_length=400)


def controls(c, u, key):
    row = c.execute(
        "SELECT bench,blocked,revision FROM candidate_controls WHERE org=? AND candidate=?",
        (u["org"], key),
    ).fetchone()
    return (
        dict(
            bench=bool(row["bench"]),
            blocked=bool(row["blocked"]),
            revision=row["revision"],
        )
        if row
        else dict(bench=False, blocked=False, revision=0)
    )


def allowed_profile(c, u, key):
    flags = controls(c, u, key)
    return not flags["blocked"] and (
        "w" in rights(c, u) or (u["role"] == "Bench" and flags["bench"])
    )


def require_active(c, u, key):
    if hasattr(c, "conn"):
        c.execute(
            "SELECT id FROM candidates WHERE org=? AND id=? FOR UPDATE", (u["org"], key)
        )
    if not allowed_profile(c, u, key):
        raise HTTPException(403, "Restricted candidate")


@app.post("/v1/candidates/{key}/controls")
def set_controls(key: str, data: Control, request: Request):
    with transaction() as c:
        u = admin(c, request)
        person_row(c, u, key)
        if not data.reason.strip():
            raise HTTPException(422, "Reason required")
        if hasattr(c, "conn"):
            c.execute(
                "SELECT id FROM candidates WHERE org=? AND id=? FOR UPDATE",
                (u["org"], key),
            )
        if controls(c, u, key)["revision"] != data.revision:
            raise HTTPException(409, "Reopen profile")
        c.execute(
            "INSERT INTO candidate_controls VALUES(?,?,?,?,1) ON CONFLICT(candidate) DO UPDATE SET bench=excluded.bench,blocked=excluded.blocked,revision=candidate_controls.revision+1",
            (key, u["org"], int(data.bench), int(data.blocked)),
        )
        timeline(
            c,
            u,
            key,
            f"profile.update.bench.{data.bench}.blocked.{data.blocked}",
            data.reason.strip(),
        )
        return controls(c, u, key)


def person_row(c, u, key):
    row = c.execute(
        "SELECT id,name,email,source,created,actor FROM candidates WHERE id=? AND org=?",
        (key, u["org"]),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Candidate unavailable")
    return dict(row)


def timeline(c, u, key, action, note=""):
    c.execute(
        "INSERT INTO profile_events VALUES(?,?,?,?,?,?,?)",
        (
            uid(),
            key,
            u["org"],
            u["id"],
            action,
            vault().encrypt(note.encode()) if note else None,
            now(),
        ),
    )
    audit(c, u, action, key)


@app.post("/v1/uploads/{key}/approve")
def approve(key: str, data: Review, request: Request):
    with transaction() as c:
        u = intake_user(c, request)
        outcome = link_review(c, u, key, data)
        org, actor = u["org"], u["id"]
    sync = getattr(sys.modules[__name__], "excel_autosync", None)
    if sync:
        sync(org, actor)  # best effort after commit; failures are recorded and retried
    return outcome


def link_review(c, u, key, data, *, missing_name=False):
    org = u["org"]
    if not data.name.strip() or data.name.lower().startswith('unverified applicant'):
        raise HTTPException(422, "Enter a name")
    if not c.execute(
        "UPDATE uploads SET status='linked' WHERE id=? AND org=? AND (? <> 'Bench' OR actor=?) AND status='review' AND result IS NOT NULL",
        (key, org, u["role"], u["id"]),
    ).rowcount:
        raise HTTPException(409, "Review no longer available")
    if not data.email and not data.incomplete:
        raise HTTPException(422, "Confirm this incomplete record")
    email = data.email.lower() if data.email else None
    found = c.execute(
        "SELECT id FROM candidates WHERE org=? AND email=?", (org, email)
    ).fetchone()
    if found:
        if data.candidate != found["id"]:
            raise HTTPException(
                409,
                "Existing email. Open the matching profile and explicitly select it before linking.",
            )
        cid = data.candidate
        require_active(c, u, cid)
    else:
        if data.candidate:
            raise HTTPException(409, "Email does not match selected profile")
        cid = uid()
        vendor = c.execute(
            "SELECT u.id FROM users u JOIN uploads d ON d.org=u.org AND d.actor=u.id WHERE d.id=? AND d.org=? AND u.role='Vendor'",
            (key, org),
        ).fetchone()
        if not c.execute(
            "INSERT INTO candidates VALUES(?,?,?,?,?,?,?) ON CONFLICT(org,email) DO NOTHING",
            (
                cid,
                org,
                '' if missing_name else data.name.strip(),
                email,
                "Vendor" if vendor else "Resume",
                vendor["id"] if vendor else u["id"],
                now(),
            ),
        ).rowcount:
            raise HTTPException(409, "Candidate already exists")
        if not email:
            c.execute(
                "INSERT INTO profiles VALUES(?,?,?,1,?)",
                (cid, org, "Pending Review", vault().encrypt(b"{}")),
            )
        if u["role"] == "Bench":
            c.execute(
                "INSERT INTO candidate_controls VALUES(?,?,1,0,1)", (cid, org)
            )
        audit(c, u, "candidate.create", cid)
    c.execute("UPDATE candidates SET name=name WHERE id=? AND org=?", (cid, org))
    version = (
        c.execute(
            "SELECT count(*) AS n FROM resume_links WHERE candidate=? AND org=?",
            (cid, org),
        ).fetchone()["n"]
        + 1
    )
    raw = c.execute(
        "SELECT result FROM uploads WHERE org=? AND id=?", (org, key)
    ).fetchone()
    result = json.loads(vault().decrypt(raw["result"]))
    stack = result.get("stack", {})
    c.execute(
        "INSERT INTO resume_links(upload,candidate,org,reviewer,linked,version,score,stack,skills) VALUES(?,?,?,?,?,?,?,?,?)",
        (
            key,
            cid,
            org,
            u["id"],
            now(),
            version,
            result.get("quality", {}).get("total"),
            stack.get("primary"),
            " ".join(
                list(stack.get("evidence", {}))
                + [g["label"] for g in stack.get("groups", [])]
            ),
        ),
    )
    timeline(c, u, cid, "resume.link.v" + str(version))
    return {"id": cid, "version": version}


@app.get("/v1/candidates/{key}")
def profile(key: str, request: Request, version: int | None = None):
    with transaction() as c:
        u = authorize(c, request, "r")
        result = person_row(c, u, key)
        if result["name"].lower().startswith("unverified applicant"):
            result["name"]=""
        args = (key, u["org"])
        p = c.execute(
            "SELECT * FROM profiles WHERE candidate=? AND org=?", args
        ).fetchone()
        versions = [
            dict(v)
            for v in c.execute(
                "SELECT l.version,l.linked,l.upload,d.filename FROM resume_links l JOIN uploads d ON d.id=l.upload AND d.org=l.org WHERE l.candidate=? AND l.org=? ORDER BY l.version DESC",
                args,
            ).fetchall()
        ]
        chosen = (
            version
            if version is not None
            else (versions[0]["version"] if versions else None)
        )
        parsed = {}
        if chosen is not None:
            row = c.execute(
                "SELECT d.result FROM resume_links l JOIN uploads d ON d.id=l.upload AND d.org=l.org WHERE l.candidate=? AND l.org=? AND l.version=?",
                (*args, chosen),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Version unavailable")
            parsed = json.loads(vault().decrypt(row["result"]))
        if "w" not in rights(c, u):
            parsed.pop("preview", None)
        events = []
        for row in c.execute(
            "SELECT event,actor,body,created FROM profile_events WHERE candidate=? AND org=? ORDER BY created DESC,id",
            args,
        ).fetchall():
            events.append(
                dict(
                    dict(row),
                    body=vault().decrypt(row["body"]).decode() if row["body"] else "",
                )
            )
        audit(c, u, "profile.view", key)
        return dict(
            result,
            linked=[
                dict(x)
                for x in c.execute(
                    "SELECT c.id,c.name,c.email FROM candidates c JOIN merges g ON g.org=c.org AND g.origin=c.id WHERE g.keep_id=? AND g.org=?",
                    args,
                ).fetchall()
            ],
            versions=versions,
            selected=chosen,
            resume=parsed,
            events=events,
            applications=[
                dict(
                    job=vault().decrypt(x["job"]).decode(),
                    stage=x["stage"],
                    actor=x["actor"],
                    changed=x["changed"],
                )
                for x in c.execute(
                    "SELECT * FROM application_stages WHERE org=? AND candidate=? ORDER BY changed DESC,job_key",
                    (u["org"], key),
                ).fetchall()
            ],
            editable="w" in rights(c, u) and allowed_profile(c, u, key),
            can_update=allowed_profile(c, u, key),
            controls=controls(c, u, key),
            can_control=u["role"] == "Admin",
            states=STATES,
            state=p["state"] if p else "New",
            revision=p["revision"] if p else 0,
            details=json.loads(vault().decrypt(p["details"])) if p else {},
        )


@app.post("/v1/candidates/{key}")
def update_profile(key: str, data: Update, request: Request):
    from attributes import valid

    with transaction() as c:
        u = authorize(c, request, "r")
        person_row(c, u, key)
        require_active(c, u, key)
        if u["role"] == "Bench" and (
            data.state == "Archived"
            or c.execute(
                "SELECT 1 FROM profiles WHERE candidate=? AND org=? AND state='Archived'",
                (key, u["org"]),
            ).fetchone()
        ):
            raise HTTPException(403)
        if data.state not in STATES or any(
            k not in FIELDS
            or k in ("email", "name", "candidate_status")
            or not valid(k, v)
            for k, v in data.corrections.items()
        ):
            raise HTTPException(422, "Invalid status or correction")
        old = c.execute("SELECT details FROM profiles WHERE candidate=? AND org=?", (key,u["org"])).fetchone()
        old_details=json.loads(vault().decrypt(old["details"])) if old else {}
        values=json.loads(data.model_dump_json(exclude={"revision","state","note"}))
        before=old_details.get("corrections",{})
        payload=vault().encrypt(json.dumps({**old_details,**values}).encode())
        if data.revision == 0:
            changed = c.execute(
                "INSERT INTO profiles VALUES(?,?,?,1,?) ON CONFLICT(candidate) DO NOTHING",
                (key, u["org"], data.state, payload),
            )
        else:
            changed = c.execute(
                "UPDATE profiles SET details=?,state=?,revision=revision+1 WHERE candidate=? AND org=? AND revision=?",
                (payload, data.state, key, u["org"], data.revision),
            )
        if not changed.rowcount:
            raise HTTPException(409, "Profile changed. Reopen before saving.")
        if before!=data.corrections:
            timeline(c,u,key,"profile.update.corrections",json.dumps({"before":before,"after":data.corrections}))
        timeline(
            c,
            u,
            key,
            "profile.update." + data.state + "." + data.consent,
            data.note.strip(),
        )
        return {"revision": data.revision + 1}


@app.get("/v1/candidates/{key}/documents/{version}")
def document(key: str, version: int, request: Request, preview_pdf: bool = False):
    with transaction() as c:
        u = authorize(c, request, "w")
        row = c.execute(
            "SELECT d.payload,d.result,d.filename,d.id AS upload FROM resume_links l JOIN uploads d ON d.org=l.org AND d.id=l.upload WHERE l.candidate=? AND l.org=? AND l.version=?",
            (key, u["org"], version),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Document unavailable")
        require_active(c, u, key)
        if preview_pdf:
            import preview

            text = json.loads(vault().decrypt(row["result"])).get("preview")
            if not text:
                raise HTTPException(404, "No text preview")
            audit(c, u, "resume.preview", key)
            return Response(
                preview.render(text, version),
                media_type="application/pdf",
                headers={"Content-Disposition": "inline; filename=preview.pdf"},
            )
        payload = row["payload"]
        ref = c.execute(
            "SELECT * FROM archives WHERE org=? AND upload=?", (u["org"], row["upload"])
        ).fetchone()
        if ref:
            import archive_store

            try:
                payload = archive_store.fetch(
                    ref["object_key"], ref["version"], ref["checksum"]
                )
            except Exception:
                audit(c, u, "archive.fallback", key)
        audit(c, u, "resume.download", key)
        ext = Path(row["filename"]).suffix.lower()
        return Response(
            vault().decrypt(payload),
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="resume-v{version}{ext}"'
            },
        )


@app.post("/v1/quality-weights")
def weights(data: dict[str, int], request: Request):
    with transaction() as c:
        u = admin(c, request)
        if (
            set(data) != set(intelligence.WEIGHTS)
            or min(data.values()) < 0
            or sum(data.values()) != 100
        ):
            raise HTTPException(422, "All six weights must total 100")
        c.execute(
            "INSERT INTO scoring VALUES(?,?) ON CONFLICT(org) DO UPDATE SET weights=excluded.weights",
            (u["org"], json.dumps(data)),
        )
        audit(c, u, "quality.weights", json.dumps(data, sort_keys=True))
        return data


@app.get("/v1/quality-weights")
def current_weights(request: Request):
    with transaction() as c:
        u = admin(c, request)
        config = c.execute(
            "SELECT weights FROM scoring WHERE org=?", (u["org"],)
        ).fetchone()
        return json.loads(config["weights"]) if config else intelligence.WEIGHTS


class Application(BaseModel):
    job: str = Field(
        min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9 _./-]*$"
    )
    stage: Literal[
        "Identified",
        "Screening",
        "Shortlisted",
        "Submitted",
        "Interview",
        "Offer",
        "Joined",
        "Rejected",
        "Closed",
    ]


@app.post("/v1/candidates/{key}/applications")
def record_application(key: str, data: Application, request: Request):
    with transaction() as c:
        u = authorize(c, request, "w")
        person_row(c, u, key)
        require_active(c, u, key)
        job = data.job.strip()
        c.execute(
            "INSERT INTO application_stages VALUES(?,?,?,?,?,?,?) ON CONFLICT(org,candidate,job_key) DO UPDATE SET stage=excluded.stage,actor=excluded.actor,changed=excluded.changed",
            (
                u["org"],
                key,
                digest(key + "|" + job.casefold()),
                vault().encrypt(job.encode()),
                data.stage,
                u["id"],
                now(),
            ),
        )
        timeline(c, u, key, "application." + data.stage, data.job.strip())
        return {"recorded": True}


import sys

import workspace

workspace.install(sys.modules[__name__])
import access

access.install(sys.modules[__name__])
import transfers

transfers.install(sys.modules[__name__])
import ats

ats.install(sys.modules[__name__])


@app.post("/v1/candidates/{key}/contact")
def add_contact(key: str, data: Address, request: Request):
    with transaction() as c:
        u = authorize(c, request, "w")
        require_active(c, u, key)
        try:
            if not c.execute(
                "UPDATE candidates SET email=? WHERE org=? AND id=? AND email IS NULL",
                (data.email.lower(), u["org"], key),
            ).rowcount:
                raise HTTPException(409, "Only missing contacts can be filled here")
        except (sqlite3.IntegrityError, psycopg.errors.UniqueViolation):
            raise HTTPException(
                409, "Existing email. Review duplicates before linking."
            )
        timeline(c, u, key, "profile.update.email")
        return {"saved": True}


class Taxonomy(BaseModel):
    stacks: dict[str, list[str]]
    aliases: dict[str, str]
    revision: int = Field(ge=0)


@app.get("/v1/taxonomy")
def taxonomy(request: Request):
    with transaction() as c:
        u = admin(c, request)
        current = c.execute(
            "SELECT settings FROM taxonomy WHERE org=?", (u["org"],)
        ).fetchone()
        return (
            json.loads(current["settings"])
            if current
            else dict(
                stacks=intelligence.STACKS, aliases=intelligence.ALIASES, revision=0
            )
        )


@app.post("/v1/taxonomy")
def configure_taxonomy(data: Taxonomy, request: Request):
    with transaction() as c:
        u = admin(c, request)
        names = [v for group in data.stacks.values() for v in group]
        canonical = {v.lower() for v in names}
        aliases = {k.lower(): v for k, v in data.aliases.items()}
        if (
            not names
            or len(canonical) != len(names)
            or len(aliases) != len(data.aliases)
            or any(not group for group in data.stacks.values())
            or any(
                not k or k != k.strip() or len(k) > 80 or not k.isprintable()
                for k in [*names, *aliases, *data.stacks]
            )
            or any(
                value not in names or key in canonical for key, value in aliases.items()
            )
            or len(data.model_dump_json().encode()) > 12000
        ):
            raise HTTPException(
                422,
                "Check unique skills, nonempty groups and aliases pointing to canonical skills",
            )
        settings = dict(stacks=data.stacks, aliases=aliases, revision=data.revision + 1)
        if data.revision:
            changed = c.execute(
                "UPDATE taxonomy SET revision=?,settings=? WHERE org=? AND revision=?",
                (data.revision + 1, json.dumps(settings), u["org"], data.revision),
            )
        else:
            changed = c.execute(
                "INSERT INTO taxonomy VALUES(?,?,1) ON CONFLICT(org) DO NOTHING",
                (u["org"], json.dumps(settings)),
            )
        if not changed.rowcount:
            raise HTTPException(409, "Reload the taxonomy before editing")
        audit(c, u, "taxonomy.change", str(data.revision + 1))
        return settings
