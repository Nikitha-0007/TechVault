"""ATS dashboard aggregates computed from the live tables (no cached or fabricated figures)."""

from fastapi import Request

import matching
from ats_common import reader

PROCESSED = {"review", "linked", "approved", "expanded"}
BUSY = {"queued", "processing"}


def install(m):
    app = m.app

    @app.get("/v1/ats/dashboard")
    def dashboard(request: Request):
        with m.transaction() as c:
            u = reader(m, c, request)
            org = u["org"]
            matching.ensure_fresh(c, m, org)
            week = m.now() - 7 * 86400
            one = lambda sql, *a: c.execute(sql, (org, *a)).fetchone()["n"]
            statuses = {r["status"]: r["n"] for r in c.execute("SELECT status,count(*) AS n FROM uploads WHERE org=? GROUP BY status", (org,)).fetchall()}
            buckets = dict(unknown=0, **{"0-2": 0, "3-5": 0, "6-10": 0, "10+": 0})
            for r in c.execute("SELECT exp_years FROM cand_index WHERE org=?", (org,)).fetchall():
                y = r["exp_years"]
                buckets["unknown" if y is None else "0-2" if y <= 2 else "3-5" if y <= 5 else "6-10" if y <= 10 else "10+"] += 1
            skills = [dict(skill=r["skill"], candidates=r["n"]) for r in c.execute(
                "SELECT skill,count(*) AS n FROM cand_skill WHERE org=? GROUP BY skill ORDER BY n DESC,skill LIMIT 15", (org,)).fetchall()]
            recent_uploads = [dict(filename=r["filename"], status=r["status"], created=r["created"]) for r in c.execute(
                "SELECT filename,status,created FROM uploads WHERE org=? ORDER BY created DESC,id LIMIT 8", (org,)).fetchall()]
            stages = {r["stage"]: r["n"] for r in c.execute("SELECT stage,count(*) AS n FROM job_pipeline WHERE org=? GROUP BY stage", (org,)).fetchall()}
            activity = [dict(job=r["job"], candidate=r["candidate"], to_stage=r["to_stage"], created=r["created"], name=r["name"]) for r in c.execute(
                "SELECT e.job,e.candidate,e.to_stage,e.created,c.name FROM pipeline_events e JOIN candidates c ON c.id=e.candidate WHERE e.org=? "
                "ORDER BY e.created DESC,e.id LIMIT 10", (org,)).fetchall()]
            sync = {r["status"]: r["n"] for r in c.execute("SELECT status,count(*) AS n FROM xl_sync WHERE org=? GROUP BY status", (org,)).fetchall()}
            m.audit(c, u, "dashboard.view")
            return dict(
                totals=dict(
                    candidates=one("SELECT count(*) AS n FROM cand_index WHERE org=?"),
                    new_this_week=one("SELECT count(*) AS n FROM candidates WHERE org=? AND created>=?", week),
                    processed_resumes=sum(n for s, n in statuses.items() if s in PROCESSED),
                    in_progress=sum(n for s, n in statuses.items() if s in BUSY),
                    failed_resumes=sum(n for s, n in statuses.items() if s not in PROCESSED | BUSY | {"duplicate"}),
                    active_jobs=one("SELECT count(*) AS n FROM job_specs WHERE org=? AND status='Open'"),
                    shortlisted=one("SELECT count(DISTINCT candidate) AS n FROM job_pipeline WHERE org=? AND stage='Shortlisted'"),
                ),
                upload_statuses=statuses, by_experience=buckets, top_skills=skills, pipeline=stages,
                recent_uploads=recent_uploads, recent_activity=activity, excel_sync=sync,
            )
