from typing import Literal

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, Field

import tracker


class Team(BaseModel):
    team: str = Field(max_length=60)


class Partner(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    agreement: Literal["Pending", "Active", "Expired"]


class Link(BaseModel):
    job: str
    stage: Literal["Submitted", "Accepted", "Declined", "Withdrawn"]


class Name(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class Removal(BaseModel):
    revision: int = Field(ge=1)
    confirmation: str


def install(m):
    app = m.app

    def user(c, request, *roles):
        u = m.authorize(c, request)
        if u["role"] not in roles:
            raise HTTPException(403)
        return u

    def member(c, u, key, role):
        if not c.execute(
            "SELECT 1 FROM users WHERE org=? AND id=? AND role=?", (u["org"], key, role)
        ).fetchone():
            raise HTTPException(404)

    @app.get("/v1/admin/team")
    def directory(request: Request):
        with m.transaction() as c:
            u = m.admin(c, request)
            m.audit(c, u, "team.view")
            return [
                dict(r)
                for r in c.execute(
                    "SELECT u.id,u.email,t.team FROM users u LEFT JOIN staff_teams t ON t.org=u.org AND t.member=u.id WHERE u.org=? AND u.role='Recruiter'",
                    (u["org"],),
                ).fetchall()
            ]

    @app.post("/v1/admin/team/{key}")
    def team(key: str, data: Team, request: Request):
        with m.transaction() as c:
            u = m.admin(c, request)
            member(c, u, key, "Recruiter")
            c.execute(
                "INSERT INTO staff_teams VALUES(?,?,?) ON CONFLICT(member) DO UPDATE SET team=excluded.team",
                (u["org"], key, data.team.strip().casefold()),
            )
            m.audit(c, u, "team.change", key)
            return {"saved": True}

    @app.get("/v1/vendors")
    def partners(request: Request):
        with m.transaction() as c:
            u = user(c, request, "Admin", "Recruiter", "Management", "Bench", "Vendor")
            m.audit(c, u, "vendor.view")
            return [
                dict(r)
                for r in c.execute(
                    """SELECT u.id,u.email,p.company,p.agreement FROM users u LEFT JOIN vendor_profiles p ON p.org=u.org AND p.member=u.id WHERE u.org=? AND u.role='Vendor' AND (? <> 'Vendor' OR u.id=?)""",
                    (u["org"], u["role"], u["id"]),
                ).fetchall()
            ]

    @app.post("/v1/vendors/{key}")
    def partner(key: str, data: Partner, request: Request):
        with m.transaction() as c:
            u = m.admin(c, request)
            member(c, u, key, "Vendor")
            if not data.company.strip():
                raise HTTPException(422)
            c.execute(
                "INSERT INTO vendor_profiles VALUES(?,?,?,?) ON CONFLICT(member) DO UPDATE SET company=excluded.company,agreement=excluded.agreement",
                (u["org"], key, data.company.strip(), data.agreement),
            )
            m.audit(c, u, "vendor." + data.agreement, key)
            return {"saved": True}

    @app.post("/v1/vendors/{key}/jobs/{job}")
    def assign(key: str, job: str, request: Request, remove: bool = False):
        with m.transaction() as c:
            u = user(c, request, "Admin", "Recruiter")
            member(c, u, key, "Vendor")
            if remove:
                c.execute(
                    "DELETE FROM vendor_assignments WHERE org=? AND member=? AND job=?",
                    (u["org"], key, job),
                )
            elif not c.execute(
                """INSERT INTO vendor_assignments SELECT p.org,p.member,j.id FROM vendor_profiles p JOIN jobs j ON j.org=p.org WHERE p.org=? AND p.member=? AND p.agreement='Active' AND j.id=? AND j.state='Open' ON CONFLICT DO NOTHING""",
                (u["org"], key, job),
            ).rowcount:
                raise HTTPException(
                    409, "Requires an active agreement and an unassigned open job"
                )
            m.audit(
                c, u, "vendor.remove" if remove else "vendor.assign", key + "/" + job
            )
            return {"saved": True}

    def owned(c, u):
        return [
            dict(r)
            for r in c.execute(
                """SELECT c.id,c.name,c.email,c.created FROM candidates c WHERE c.org=? AND c.actor=? AND NOT EXISTS(SELECT 1 FROM candidate_controls x WHERE x.org=c.org AND x.candidate=c.id AND x.blocked=1) AND NOT EXISTS(SELECT 1 FROM merges g WHERE g.org=c.org AND g.origin=c.id)""",
                (u["org"], u["id"]),
            ).fetchall()
        ]

    @app.get("/v1/partner")
    def dashboard(request: Request):
        with m.transaction() as c:
            u = user(c, request, "Vendor")
            jobs = [
                dict(r)
                for r in c.execute(
                    """SELECT j.id,j.title FROM vendor_assignments a JOIN vendor_profiles p ON p.org=a.org AND p.member=a.member JOIN jobs j ON j.org=a.org AND j.id=a.job WHERE a.org=? AND a.member=? AND p.agreement='Active' AND j.state='Open'""",
                    (u["org"], u["id"]),
                ).fetchall()
            ]
            m.audit(c, u, "partner.view")
            return dict(jobs=jobs, candidates=owned(c, u))

    @app.get("/v1/partner/export")
    def export(request: Request):
        with m.transaction() as c:
            u = user(c, request, "Vendor")
            rows = owned(c, u)
            m.audit(c, u, "partner.export", str(len(rows)))
            return Response(
                tracker.export(rows, ["name", "email"]),
                headers={
                    "Content-Disposition": 'attachment; filename="submissions.xlsx"'
                },
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

    @app.post("/v1/partner/{key}/name")
    def rename(key: str, data: Name, request: Request):
        with m.transaction() as c:
            u = user(c, request, "Vendor")
            if not c.execute(
                "SELECT 1 FROM vendor_profiles WHERE org=? AND member=? AND agreement='Active'",
                (u["org"], u["id"]),
            ).fetchone():
                raise HTTPException(403)
            if not data.name.strip():
                raise HTTPException(422)
            if not c.execute(
                """UPDATE candidates SET name=? WHERE org=? AND actor=? AND id=? AND NOT EXISTS(SELECT 1 FROM candidate_controls WHERE candidate=? AND blocked=1) AND NOT EXISTS(SELECT 1 FROM merges WHERE origin=?)""",
                (data.name.strip(), u["org"], u["id"], key, key, key),
            ).rowcount:
                raise HTTPException(404)
            m.timeline(c, u, key, "profile.update.vendor")
            return {"saved": True}

    @app.get("/v1/bench")
    def bench(request: Request):
        with m.transaction() as c:
            u = user(c, request, "Admin", "Recruiter", "Bench", "Management")
            m.audit(c, u, "bench.view")
            return [
                dict(r)
                for r in c.execute(
                    """SELECT c.id,c.name,b.job,b.stage FROM candidate_controls x JOIN candidates c ON c.org=x.org AND c.id=x.candidate LEFT JOIN bench_links b ON b.org=x.org AND b.candidate=x.candidate WHERE x.org=? AND x.bench=1 AND x.blocked=0 AND NOT EXISTS(SELECT 1 FROM merges WHERE origin=c.id)""",
                    (u["org"],),
                ).fetchall()
            ]

    @app.post("/v1/bench/{key}")
    def submit(key: str, data: Link, request: Request):
        with m.transaction() as c:
            u = user(c, request, "Admin", "Recruiter", "Bench")
            m.require_active(c, u, key)
            if u["role"] == "Recruiter" and data.stage != "Submitted":
                raise HTTPException(403)
            if not c.execute(
                """SELECT 1 FROM candidate_controls x JOIN jobs j ON j.org=x.org WHERE x.org=? AND x.candidate=? AND x.bench=1 AND x.blocked=0 AND j.id=? AND j.state='Open' AND NOT EXISTS(SELECT 1 FROM merges WHERE origin=x.candidate)""",
                (u["org"], key, data.job),
            ).fetchone():
                raise HTTPException(404)
            if data.stage == "Submitted":
                changed = c.execute(
                    "INSERT INTO bench_links VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING",
                    (u["org"], key, data.job, u["id"], data.stage),
                )
            else:
                changed = c.execute(
                    "UPDATE bench_links SET stage=?,actor=? WHERE org=? AND candidate=? AND job=? AND stage='Submitted'",
                    (data.stage, u["id"], u["org"], key, data.job),
                )
            if not changed.rowcount:
                raise HTTPException(409, "Check submission stage")
            m.timeline(c, u, key, "bench." + data.stage, data.job)
            return {"saved": True}

    @app.post("/v1/admin/candidates/{key}/delete")
    def remove(key: str, data: Removal, request: Request):
        with m.transaction() as c:
            u = m.admin(c, request)
            org = u["org"]
            if hasattr(c, "conn"):
                c.execute("SELECT pg_advisory_xact_lock(hashtext(?))", (org,))
                c.execute(
                    "SELECT id FROM candidates WHERE org=? AND id=? FOR UPDATE",
                    (org, key),
                )
            person = m.person_row(c, u, key)
            if data.confirmation != "DELETE " + person["name"]:
                raise HTTPException(422, "Confirm the exact candidate name")
            profile = c.execute(
                "SELECT revision,state FROM profiles WHERE org=? AND candidate=?"
                + (" FOR UPDATE" if hasattr(c, "conn") else ""),
                (org, key),
            ).fetchone()
            if (
                not profile
                or profile["state"] != "Archived"
                or profile["revision"] != data.revision
            ):
                raise HTTPException(
                    409, "Archive and reopen the current profile before deletion"
                )
            if c.execute(
                "SELECT 1 FROM merges WHERE org=? AND (origin=? OR keep_id=?)",
                (org, key, key),
            ).fetchone():
                raise HTTPException(409, "Resolve duplicate links before deletion")
            if c.execute(
                "SELECT 1 FROM archives a JOIN resume_links l ON a.upload=l.upload AND a.org=l.org WHERE l.org=? AND l.candidate=?",
                (org, key),
            ).fetchone():
                raise HTTPException(409, "External archive requires retention review")
            uploads = c.execute(
                "SELECT upload FROM resume_links WHERE org=? AND candidate=?",
                (org, key),
            ).fetchall()
            for row in c.execute(
                "SELECT owner,label,value FROM personal WHERE org=? AND kind='shortlist'",
                (org,),
            ).fetchall():
                ids = m.json.loads(m.vault().decrypt(row["value"]))
                if key in ids:
                    new = m.vault().encrypt(
                        m.json.dumps([v for v in ids if v != key]).encode()
                    )
                    c.execute(
                        "UPDATE personal SET value=? WHERE org=? AND owner=? AND kind='shortlist' AND label=?",
                        (new, org, row["owner"], row["label"]),
                    )
            for table in (
                "resume_links",
                "profile_events",
                "profiles",
                "bench_links",
                "application_stages",
                "candidate_controls",
            ):
                c.execute(
                    f"DELETE FROM {table} WHERE org=? AND candidate=?", (org, key)
                )
            for row in uploads:
                c.execute(
                    "DELETE FROM uploads WHERE org=? AND id=?", (org, row["upload"])
                )
            c.execute("DELETE FROM candidates WHERE org=? AND id=?", (org, key))
            m.audit(c, u, "candidate.delete", key)
            return {"deleted": True}
