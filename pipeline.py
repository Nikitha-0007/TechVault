"""Recruitment pipeline per job, recruiter notes, candidate database listing and candidate activity."""

import json

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

import ats_norm as norm
import candidate_index
import jobs_ats
import matching
from ats_common import admin, dec, enc, reader, writer

DEFAULT_STAGES = ["New", "Processing", "Available", "Matched", "Shortlisted", "Contacted", "Screening", "Interview", "Selected", "Rejected", "On Hold"]
REQUIRED_STAGES = ("Shortlisted", "Rejected")
SORTS = dict(name="c.name", experience="i.exp_years", title="i.title", company="i.company", location="i.location", updated="i.updated")
LEVELS = {"diploma": 1, "bachelor": 2, "master": 3, "doctorate": 4, "phd": 4}


class StageConfig(BaseModel):
    stages: list[str] = Field(min_length=2, max_length=20)


class Assign(BaseModel):
    candidate: str
    stage: str | None = None
    note: str = Field("", max_length=2000)


class Move(BaseModel):
    stage: str
    note: str = Field("", max_length=2000)


class Note(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


def stages_for(c, org):
    row = c.execute("SELECT stages FROM pipeline_config WHERE org=?", (org,)).fetchone()
    return json.loads(row["stages"]) if row else list(DEFAULT_STAGES)


def install(m):
    app = m.app

    def require_candidate(c, org, cid):
        if not c.execute("SELECT 1 FROM candidates WHERE org=? AND id=?", (org, cid)).fetchone():
            raise HTTPException(404, "Candidate unavailable")

    def record(c, u, job, cid, old, new, note):
        c.execute("INSERT INTO pipeline_events VALUES(?,?,?,?,?,?,?,?,?)",
                  (m.uid(), u["org"], job, cid, old, new, u["id"], enc(m, note) if note else None, m.now()))
        m.audit(c, u, "pipeline." + new.replace(" ", "_"), f"{job}/{cid}")

    @app.get("/v1/ats/pipeline/stages")
    def get_stages(request: Request):
        with m.transaction() as c:
            u = reader(m, c, request)
            return dict(stages=stages_for(c, u["org"]), defaults=DEFAULT_STAGES)

    @app.put("/v1/ats/pipeline/stages")
    def set_stages(data: StageConfig, request: Request):
        clean = list(dict.fromkeys(s.strip() for s in data.stages if 0 < len(s.strip()) <= 40))
        if any(r not in clean for r in REQUIRED_STAGES) or len(clean) < 3:
            raise HTTPException(422, "Stages must include Shortlisted and Rejected")
        with m.transaction() as c:
            u = admin(m, c, request)
            c.execute("DELETE FROM pipeline_config WHERE org=?", (u["org"],))
            c.execute("INSERT INTO pipeline_config VALUES(?,?)", (u["org"], json.dumps(clean)))
            m.audit(c, u, "pipeline.stages.update")
            return dict(stages=clean)

    @app.post("/v1/ats/jobs/{job}/candidates", status_code=201)
    def assign(job: str, data: Assign, request: Request):
        with m.transaction() as c:
            u = writer(m, c, request)
            jobs_ats.load(m, c, u["org"], job)
            require_candidate(c, u["org"], data.candidate)
            stage = data.stage or "New"
            if stage not in stages_for(c, u["org"]):
                raise HTTPException(422, "Unknown stage")
            if c.execute("SELECT 1 FROM job_pipeline WHERE job=? AND candidate=?", (job, data.candidate)).fetchone():
                raise HTTPException(409, "Candidate already assigned to this job")
            c.execute("INSERT INTO job_pipeline VALUES(?,?,?,?,?,?)", (u["org"], job, data.candidate, stage, m.now(), u["id"]))
            record(c, u, job, data.candidate, None, stage, data.note)
            return dict(job=job, candidate=data.candidate, stage=stage)

    @app.post("/v1/ats/jobs/{job}/candidates/{cid}/stage")
    def move(job: str, cid: str, data: Move, request: Request):
        with m.transaction() as c:
            u = writer(m, c, request)
            if data.stage not in stages_for(c, u["org"]):
                raise HTTPException(422, "Unknown stage")
            row = c.execute("SELECT stage FROM job_pipeline WHERE org=? AND job=? AND candidate=?" + (" FOR UPDATE" if hasattr(c, "conn") else ""),
                            (u["org"], job, cid)).fetchone()
            if not row:
                raise HTTPException(404, "Candidate is not assigned to this job")
            if row["stage"] == data.stage:
                raise HTTPException(409, "Candidate is already in this stage")
            c.execute("UPDATE job_pipeline SET stage=?,updated=?,actor=? WHERE org=? AND job=? AND candidate=?",
                      (data.stage, m.now(), u["id"], u["org"], job, cid))
            record(c, u, job, cid, row["stage"], data.stage, data.note)
            return dict(job=job, candidate=cid, stage=data.stage, previous=row["stage"])

    @app.delete("/v1/ats/jobs/{job}/candidates/{cid}")
    def unassign(job: str, cid: str, request: Request):
        with m.transaction() as c:
            u = writer(m, c, request)
            row = c.execute("SELECT stage FROM job_pipeline WHERE org=? AND job=? AND candidate=?", (u["org"], job, cid)).fetchone()
            if not row:
                raise HTTPException(404, "Candidate is not assigned to this job")
            c.execute("DELETE FROM job_pipeline WHERE org=? AND job=? AND candidate=?", (u["org"], job, cid))
            c.execute("INSERT INTO pipeline_events VALUES(?,?,?,?,?,?,?,?,?)", (m.uid(), u["org"], job, cid, row["stage"], "Removed", u["id"], None, m.now()))
            m.audit(c, u, "pipeline.remove", f"{job}/{cid}")
            return dict(removed=True)

    @app.get("/v1/ats/jobs/{job}/pipeline")
    def board(job: str, request: Request):
        with m.transaction() as c:
            u = reader(m, c, request)
            jobs_ats.load(m, c, u["org"], job)
            run = c.execute("SELECT id FROM match_runs WHERE org=? AND job=? ORDER BY created DESC,id LIMIT 1", (u["org"], job)).fetchone()
            rows = c.execute(
                "SELECT p.candidate,p.stage,p.updated,c.name,c.email,i.title,i.company,i.exp_years,r.score FROM job_pipeline p JOIN candidates c ON c.id=p.candidate "
                "LEFT JOIN cand_index i ON i.org=p.org AND i.candidate=p.candidate LEFT JOIN match_results r ON r.run=? AND r.candidate=p.candidate "
                "WHERE p.org=? AND p.job=? ORDER BY p.updated DESC,p.candidate", (run["id"] if run else "", u["org"], job)).fetchall()
            stages = stages_for(c, u["org"])
            return dict(stages=stages, columns={s: [dict(r) for r in rows if r["stage"] == s] for s in stages})

    @app.get("/v1/ats/shortlist")
    def shortlist(request: Request, job: str = ""):
        with m.transaction() as c:
            u = reader(m, c, request)
            sql = ("SELECT p.job,s.code,j.title AS job_title,p.candidate,c.name,c.email,i.title,i.company,i.exp_years,p.updated FROM job_pipeline p "
                   "JOIN candidates c ON c.id=p.candidate JOIN jobs j ON j.id=p.job JOIN job_specs s ON s.job=p.job "
                   "LEFT JOIN cand_index i ON i.org=p.org AND i.candidate=p.candidate WHERE p.org=? AND p.stage='Shortlisted'")
            args = [u["org"]]
            if job:
                sql += " AND p.job=?"
                args.append(job)
            return [dict(r) for r in c.execute(sql + " ORDER BY p.updated DESC LIMIT 500", args).fetchall()]

    # ------------------------------------------------------------ notes and activity
    @app.post("/v1/ats/candidates/{cid}/notes", status_code=201)
    def add_note(cid: str, data: Note, request: Request):
        with m.transaction() as c:
            u = writer(m, c, request)
            require_candidate(c, u["org"], cid)
            key = m.uid()
            c.execute("INSERT INTO cand_notes VALUES(?,?,?,?,?,?)", (key, u["org"], cid, u["id"], enc(m, data.body), m.now()))
            m.audit(c, u, "candidate.note", cid)  # body deliberately not logged
            return dict(id=key)

    @app.get("/v1/ats/candidates/{cid}/activity")
    def activity(cid: str, request: Request):
        with m.transaction() as c:
            u = reader(m, c, request)
            require_candidate(c, u["org"], cid)
            notes = [dict(id=r["id"], author=r["author"], created=r["created"], body=dec(m, r["body"])) for r in
                     c.execute("SELECT * FROM cand_notes WHERE org=? AND candidate=? ORDER BY created DESC LIMIT 200", (u["org"], cid)).fetchall()]
            events = [dict(job=r["job"], from_stage=r["from_stage"], to_stage=r["to_stage"], actor=r["actor"], created=r["created"],
                           note=dec(m, r["note"])) for r in
                      c.execute("SELECT * FROM pipeline_events WHERE org=? AND candidate=? ORDER BY created DESC,id LIMIT 200", (u["org"], cid)).fetchall()]
            jobs = [dict(r) for r in c.execute(
                "SELECT p.job,s.code,j.title,p.stage,p.updated FROM job_pipeline p JOIN jobs j ON j.id=p.job JOIN job_specs s ON s.job=p.job "
                "WHERE p.org=? AND p.candidate=? ORDER BY p.updated DESC", (u["org"], cid)).fetchall()]
            history = [dict(r) for r in c.execute(
                "SELECT x.job,s.code,r.score,r.rank,x.created,x.algo FROM match_results r JOIN match_runs x ON x.id=r.run JOIN job_specs s ON s.job=x.job "
                "WHERE r.org=? AND r.candidate=? ORDER BY x.created DESC LIMIT 50", (u["org"], cid)).fetchall()]
            m.audit(c, u, "candidate.activity.view", cid)
            return dict(notes=notes, events=events, jobs=jobs, matches=history)

    # ------------------------------------------------------------ candidate database
    @app.get("/v1/ats/candidates")
    def listing(request: Request, q: str = "", phone: str = "", skill: str = "", min_exp: float | None = None, max_exp: float | None = None,
                location: str = "", title: str = "", company: str = "", education: str = "", availability: str = "", employment_type: str = "",
                stage: str = "", sort: str = "updated", order: str = "desc", page: int = 1, size: int = 25, refresh: bool = False):
        size = max(1, min(size, 100))
        page = max(1, page)
        with m.transaction() as c:
            u = reader(m, c, request)
            matching.ensure_fresh(c, m, u["org"], force=refresh)
            where, args = ["c.org=?"], [u["org"]]

            def like(column, value):
                esc = value.replace("!", "!!").replace("%", "!%").replace("_", "!_")
                where.append(f"lower(coalesce({column},'')) LIKE lower(?) ESCAPE '!'")
                args.append(f"%{esc}%")

            if q:
                esc = q.replace("!", "!!").replace("%", "!%").replace("_", "!_")
                where.append("(lower(c.name) LIKE lower(?) ESCAPE '!' OR lower(coalesce(c.email,'')) LIKE lower(?) ESCAPE '!')")
                args += [f"%{esc}%"] * 2
            if phone:
                key = candidate_index.phone_key(m, phone)
                where.append("i.phone_key=?")
                args.append(key or "-")
            for s in norm.split_skills(skill):
                where.append("EXISTS(SELECT 1 FROM cand_skill k WHERE k.org=i.org AND k.candidate=i.candidate AND k.skill=?)")
                args.append(s)
            if min_exp is not None:
                where.append("i.exp_years>=?")
                args.append(min_exp)
            if max_exp is not None:
                where.append("i.exp_years<=?")
                args.append(max_exp)
            for column, value in (("i.location", location), ("i.title", title), ("i.company", company), ("i.employment_type", employment_type)):
                if value:
                    like(column, value)
            if education:
                level = LEVELS.get(education.lower()) or norm.degree_level(education)
                if level:
                    where.append("i.degree_level>=?")
                    args.append(level)
                else:
                    like("i.degree", education)
            if availability:
                days = norm.notice_days(availability)
                if days is not None:
                    where.append("i.notice_days<=?")
                    args.append(days)
                else:
                    like("i.availability", availability)
            if stage:
                where.append("EXISTS(SELECT 1 FROM job_pipeline p WHERE p.org=c.org AND p.candidate=c.id AND p.stage=?)")
                args.append(stage)
            column = SORTS.get(sort, SORTS["updated"])
            direction = "ASC" if order.lower() == "asc" else "DESC"
            base = " FROM cand_index i JOIN candidates c ON c.id=i.candidate AND c.org=i.org WHERE " + " AND ".join(where)
            total = c.execute("SELECT count(*) AS n" + base, args).fetchone()["n"]
            rows = c.execute(f"SELECT c.id,c.name,c.email,c.created,i.title,i.company,i.location,i.exp_years,i.degree,i.degree_level,i.notice_days,i.availability,"
                             f"i.employment_type,i.skills,i.updated{base} ORDER BY ({column} IS NULL),{column} {direction},c.id LIMIT ? OFFSET ?", [*args, size, (page - 1) * size]).fetchall()
            ids = [r["id"] for r in rows]
            status, uploaded, phones = {}, {}, {}
            if ids:
                marks = ",".join("?" for _ in ids)
                for r in c.execute(f"SELECT candidate,stage FROM job_pipeline WHERE org=? AND candidate IN ({marks}) ORDER BY updated", [u["org"], *ids]).fetchall():
                    status[r["candidate"]] = r["stage"]
                for r in c.execute(f"SELECT l.candidate,d.created,d.status,d.result FROM resume_links l JOIN uploads d ON d.id=l.upload AND d.org=l.org "
                                   f"WHERE l.org=? AND l.candidate IN ({marks}) ORDER BY l.version", [u["org"], *ids]).fetchall():
                    uploaded[r["candidate"]] = (r["created"], r["status"])
                    if r["result"]:
                        for f in json.loads(m.vault().decrypt(r["result"])).get("fields", []):
                            if f["field"] == "phone":
                                phones[r["candidate"]] = f["value"]
            m.audit(c, u, "candidate.ats.list")
            items = [dict(id=r["id"], name=r["name"], email=r["email"], phone=phones.get(r["id"]), title=r["title"], company=r["company"],
                          location=r["location"], experience=r["exp_years"], education=r["degree"], availability=r["availability"],
                          notice_days=r["notice_days"], employment_type=r["employment_type"], skills=json.loads(r["skills"])[:12],
                          uploaded=(uploaded.get(r["id"]) or (r["created"], None))[0],
                          processing=(uploaded.get(r["id"]) or (None, "Manual entry"))[1] or "Processed", recruitment=status.get(r["id"], "New"))
                     for r in rows]
            return dict(total=total, page=page, size=size, items=items)
