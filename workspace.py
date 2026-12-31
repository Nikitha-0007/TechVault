import csv
import io
import json
from collections import Counter
from typing import Literal

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

import discovery
import intake
import preserve
import search_index
import tracker


class Query(BaseModel):
    query: str = Field(default="", max_length=500)
    filters: dict[str, str] = Field(default_factory=dict)
    minimum: int = Field(default=0, ge=0, le=100)
    order: Literal["name", "created", "score"] = "created"
    offset: int = Field(default=0, ge=0)


class Save(BaseModel):
    kind: Literal["search", "shortlist"]
    label: str = Field(min_length=1, max_length=80)
    query: Query | None = None
    ids: list[str] = Field(default_factory=list, max_length=100)


class Selection(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=100)


class Merge(BaseModel):
    keep: str
    origin: str
    confirm: Literal[True]


class Mapping(BaseModel):
    sheet: str
    header: int
    mapping: dict[str, str]
    direction: Literal["import", "sync", "preserve"]
    review_existing: bool = False
    resolutions: dict[str, Literal["keep", "replace"]] = Field(
        default_factory=dict, max_length=500
    )


def install(m):
    app = m.app

    def pack(obj):
        return m.vault().encrypt(json.dumps(obj).encode())

    def unpack(blob):
        return json.loads(m.vault().decrypt(blob))

    def editor(c, r):
        u = m.authorize(c, r, "w")
        if u["role"] not in ("Admin", "Recruiter"):
            raise HTTPException(403, "Recruiter access required")
        return u

    def records(c, u, subset=None):
        sql = """SELECT c.*,p.details,coalesce(p.state,'New') AS state,l.stack,l.score,l.skills,d.filename AS resume_file,d.created AS upload_date,d.result
        FROM candidates c LEFT JOIN profiles p ON p.org=c.org AND p.candidate=c.id
        LEFT JOIN resume_links l ON l.org=c.org AND l.candidate=c.id AND l.version=(SELECT max(v.version) FROM resume_links v WHERE v.candidate=c.id AND v.org=c.org)
        LEFT JOIN uploads d ON d.org=c.org AND d.id=l.upload
        WHERE c.org=? AND NOT EXISTS(SELECT 1 FROM candidate_controls cc WHERE cc.org=c.org AND cc.candidate=c.id AND cc.blocked=1) AND NOT EXISTS(SELECT 1 FROM merges g WHERE g.org=c.org AND g.origin=c.id) ORDER BY c.id"""
        rows = []
        args = [u["org"]]
        if subset is not None:
            if subset == "extra":
                predicate = "c.id IN (SELECT candidate FROM search_extra WHERE org=?)"
                args.append(u["org"])
            else:
                predicate = "c.id IN (" + ",".join("?" for _ in subset) + ")"
                args.extend(subset)
            sql = sql.replace("ORDER BY c.id", "AND " + predicate + " ORDER BY c.id")
        for item in c.execute(sql, args):
            r = dict(item)
            details = unpack(r.pop("details")) if r["details"] else {}
            r.pop("details", None)
            if r.get("upload_date"):
                from datetime import datetime, timezone

                r["upload_date"] = (
                    datetime.fromtimestamp(r["upload_date"], timezone.utc)
                    .date()
                    .isoformat()
                )
            raw = r.pop("result")
            if raw:
                for f in unpack(raw)["fields"]:
                    if f["field"] in discovery.FILTERS + tracker.COLUMNS:
                        r.setdefault(f["field"], f["value"])
            for k, v in details.get("corrections", {}).items():
                if k in discovery.FILTERS + tracker.COLUMNS + ["primary_skills"]:
                    r[k] = v
            r["skills"] = (
                r.get("primary_skills") or (r.get("skills") or "").replace(" ", ", ")
                if not r.get("stack")
                else r.get("primary_skills")
                or ", ".join(unpack(raw).get("stack", {}).get("evidence", {}))
            )
            r.update(
                tags=details.get("tags", ""), consent=details.get("consent", "Unknown")
            )
            rows.append(r)
        return rows

    # Search only. Commit previews and exports always re-read the source rows.
    import time
    from threading import Lock

    cache = {}
    guard = Lock()

    def snapshot_key(c, u):
        epoch = c.execute(
            "SELECT epoch FROM search_epochs WHERE org=?", (u["org"],)
        ).fetchone()
        return (m.digest(str(m.db)), u["org"], epoch["epoch"] if epoch else "")

    from collections import OrderedDict

    pages = OrderedDict()

    def search_snapshot(c, u):
        key = snapshot_key(c, u)
        with guard:
            hit = cache.get(key)
            if hit and time.monotonic() - hit[0] < 120:
                return hit[1]
            cache.clear()
            rows = records(c, u)
            text = [
                " ".join(
                    str(r[k]) for k in r if k in discovery.FILTERS and r[k]
                ).casefold()
                for r in rows
            ]
            snapshot = (rows, text)
            if len(rows) <= 100000:
                cache[key] = (time.monotonic(), snapshot)
            return snapshot

    def save(c, u, kind, label, value):
        c.execute(
            "INSERT INTO personal VALUES(?,?,?,?,?) ON CONFLICT(owner,kind,label) DO UPDATE SET value=excluded.value",
            (u["org"], u["id"], kind, label, pack(value)),
        )

    @app.get("/v1/admin/activity")
    def activity(request: Request):
        with m.transaction() as c:
            u = m.admin(c, request)
            m.audit(c, u, "audit.view")
            if (
                hasattr(c, "conn")
                and c.execute(
                    "SELECT to_regclass('org_activity') IS NOT NULL AS ok"
                ).fetchone()["ok"]
            ):
                return [
                    dict(r)
                    for r in c.execute(
                        "SELECT * FROM org_activity ORDER BY at DESC LIMIT 200"
                    ).fetchall()
                ]
            return [
                dict(r)
                for r in c.execute(
                    "SELECT a.actor,a.role,a.action,a.resource,a.at FROM audit a JOIN users u ON u.id=a.actor WHERE u.org=? ORDER BY a.at DESC,a.id LIMIT 200",
                    (u["org"],),
                ).fetchall()
            ]

    @app.post("/v1/discover")
    def discover(data: Query, request: Request):
        with m.transaction() as c:
            u = m.authorize(c, request, "r")
            try:
                key = (snapshot_key(c, u), m.digest(data.model_dump_json()))
                with guard:
                    hit = pages.get(key)
                    if hit and time.monotonic() - hit[0] < 60:
                        pages.move_to_end(key)
                    else:
                        hit = None
                if hit:
                    result = hit[1]
                else:
                    result = search_index.query(
                        c, u, data, records
                    ) or discovery.search(*search_snapshot(c, u), **data.model_dump())
                    if len(json.dumps(result)) < 500000:
                        with guard:
                            pages[key] = (time.monotonic(), result)
                            if len(pages) > 32:
                                pages.popitem(last=False)
            except ValueError as exc:
                raise HTTPException(422, str(exc))
            m.audit(c, u, "search")
            return result

    @app.get("/v1/desk")
    def desk(request: Request):
        with m.transaction() as c:
            u = m.authorize(c, request, "r")
            items = [
                dict(kind=x["kind"], label=x["label"], value=unpack(x["value"]))
                for x in c.execute(
                    "SELECT * FROM personal WHERE org=? AND owner=?",
                    (u["org"], u["id"]),
                ).fetchall()
            ]

            def scoped(column):
                return f""" AND (? <> 'Recruiter' OR {column}=? OR {column} IN
                (SELECT t.member FROM staff_teams t JOIN staff_teams mine ON t.team=mine.team AND t.org=mine.org WHERE mine.org=? AND mine.member=? AND mine.team<>'')) """

            scope = (u["role"], u["id"], u["org"], u["id"])
            states = {
                x["state"]: x["n"]
                for x in c.execute(
                    "SELECT coalesce(p.state,'New') AS state,count(*) AS n FROM candidates c LEFT JOIN profiles p ON p.org=c.org AND p.candidate=c.id WHERE c.org=? AND (? <> 'Bench' OR EXISTS(SELECT 1 FROM candidate_controls cc WHERE cc.org=c.org AND cc.candidate=c.id AND cc.bench=1 AND cc.blocked=0)) AND NOT EXISTS(SELECT 1 FROM merges g WHERE g.org=c.org AND g.origin=c.id) "
                    + scoped("c.actor")
                    + " GROUP BY coalesce(p.state,'New')",
                    (u["org"], u["role"], *scope),
                ).fetchall()
            }
            uploads = {
                x["status"]: x["n"]
                for x in c.execute(
                    "SELECT status,count(*) AS n FROM uploads WHERE org=? AND (? <> 'Bench' OR actor=?) "
                    + scoped("actor")
                    + " GROUP BY status",
                    (u["org"], u["role"], u["id"], *scope),
                ).fetchall()
            }
            jobs = [
                dict(x)
                for x in c.execute(
                    "SELECT id,title,state FROM jobs WHERE org=?" + scoped("owner"),
                    (u["org"], *scope),
                ).fetchall()
            ]
            return dict(
                role=u["role"],
                states=states,
                uploads=uploads,
                items=items,
                filters=discovery.FILTERS,
                jobs=jobs,
                can_export=u["role"] in ("Admin", "Recruiter", "Bench"),
                can_manage=u["role"] in ("Admin", "Recruiter"),
                can_report=u["role"] in ("Admin", "Management"),
            )

    @app.get("/v1/report.xlsx")
    def report(request: Request):
        with m.transaction() as c:
            u = m.authorize(c, request, "r")
            if u["role"] not in ("Admin", "Management"):
                raise HTTPException(403)
            counts = Counter(r["state"] for r in records(c, u))
            m.audit(c, u, "report.export")
            return download(
                tracker.export(
                    [dict(state=k, count=v) for k, v in sorted(counts.items())],
                    ["state", "count"],
                ),
                "status.xlsx",
            )

    @app.post("/v1/save")
    def store(data: Save, request: Request):
        with m.transaction() as c:
            u = m.authorize(c, request, "r")
            for key in data.ids:
                m.person_row(c, u, key)
            if data.kind == "search" and not data.query:
                raise HTTPException(422, "Choose a query")
            save(
                c,
                u,
                data.kind,
                data.label,
                data.query.model_dump() if data.kind == "search" else data.ids,
            )
            m.audit(c, u, "save." + data.kind)
            return {"saved": True}

    @app.post("/v1/selection/{action}")
    def selected(
        action: Literal["compare", "csv", "xlsx", "companion"],
        data: Selection,
        request: Request,
    ):
        with m.transaction() as c:
            u = m.authorize(c, request, "r")
            if action != "compare":
                if u["role"] not in ("Admin", "Recruiter", "Bench"):
                    raise HTTPException(403)
                if u["role"] == "Bench" and any(
                    not m.allowed_profile(c, u, k) for k in data.ids
                ):
                    raise HTTPException(403)
            rows = [r for r in records(c, u) if r["id"] in data.ids]
            if len(rows) != len(set(data.ids)):
                raise HTTPException(404, "Selection unavailable")
            m.audit(c, u, "selection." + action, str(len(rows)))
            if action == "compare":
                return rows
            if action == "companion":
                if u["role"] not in ("Admin", "Recruiter"):
                    raise HTTPException(403)
                return download(tracker.companion(rows), "candidate-details.xlsx")
            columns = tracker.COLUMNS
            if action == "xlsx":
                return download(tracker.export(rows, columns), "candidates.xlsx")
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(columns)
            for row in rows:
                writer.writerow([tracker.safe(row.get(k)) for k in columns])
            return download(output.getvalue().encode("utf-8-sig"), "candidates.csv")

    @app.get("/v1/duplicates")
    def duplicates(request: Request):
        with m.transaction() as c:
            u = editor(c, request)
            merged = [
                dict(x)
                for x in c.execute(
                    "SELECT g.origin,g.keep_id,c.name,g.created FROM merges g JOIN candidates c ON c.id=g.origin AND c.org=g.org WHERE g.org=?",
                    (u["org"],),
                ).fetchall()
            ]
            return dict(matches=discovery.duplicates(records(c, u)), merged=merged)

    @app.post("/v1/merges")
    def merge(data: Merge, request: Request):
        with m.transaction() as c:
            u = editor(c, request)
            if data.keep == data.origin:
                raise HTTPException(422, "Select different records")
            if hasattr(c, "conn"):
                c.execute("SELECT pg_advisory_xact_lock(hashtext(?))", (u["org"],))
            for key in (data.origin, data.keep):
                m.person_row(c, u, key)
                m.require_active(c, u, key)
            if c.execute(
                "SELECT 1 FROM merges WHERE org=? AND (origin IN (?,?) OR keep_id=?)",
                (u["org"], data.origin, data.keep, data.origin),
            ).fetchone():
                raise HTTPException(409, "Already grouped")
            c.execute(
                "INSERT INTO merges VALUES(?,?,?,?,?)",
                (u["org"], data.origin, data.keep, u["id"], m.now()),
            )
            m.timeline(c, u, data.keep, "duplicate.link", data.origin)
            return {"linked": True}

    @app.post("/v1/unmerge/{key}")
    def undo(key: str, request: Request):
        with m.transaction() as c:
            u = editor(c, request)
            if not c.execute(
                "DELETE FROM merges WHERE org=? AND origin=?", (u["org"], key)
            ).rowcount:
                raise HTTPException(404, "Link unavailable")
            m.timeline(c, u, key, "duplicate.restore")
            return {"restored": True}

    @app.post("/v1/jobs")
    def job(request: Request, title: str = "", close: str = ""):
        with m.transaction() as c:
            u = editor(c, request)
            if close:
                if not c.execute(
                    "UPDATE jobs SET state='Closed' WHERE org=? AND id=?",
                    (u["org"], close),
                ).rowcount:
                    raise HTTPException(404)
                key = close
            else:
                if not 1 <= len(title.strip()) <= 120:
                    raise HTTPException(422, "Enter a title")
                key = m.uid()
                c.execute(
                    "INSERT INTO jobs VALUES(?,?,?,?,?,?)",
                    (u["org"], key, title, u["id"], "Open", m.now()),
                )
            m.audit(c, u, "job.close" if close else "job.create", key)
            return {"id": key}

    def download(raw, name):
        return Response(
            raw,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    def book(c, u, key):
        row = c.execute(
            "SELECT * FROM books WHERE org=? AND owner=? AND id=?"
            + (" FOR UPDATE" if hasattr(c, "conn") else ""),
            (u["org"], u["id"], key),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Workbook unavailable")
        return row

    def inspect_file(raw, request):
        try:
            intake.scan(raw)
            if request.headers.get("X-Leads-Copy") == "1":
                rows = preserve.inspect(raw)
                meta = dict(preserve=True, rows=len(rows), columns=preserve.FIELDS)
            else:
                meta = tracker.inspect(raw)
        except OSError:
            raise HTTPException(503, "Scanner unavailable")
        except Exception:
            raise HTTPException(422, "Unsafe or unsupported workbook")
        with m.transaction() as c:
            u = editor(c, request)
            key = m.uid()
            c.execute(
                "INSERT INTO books(org,id,owner,created,source) VALUES(?,?,?,?,?)",
                (u["org"], key, u["id"], m.now(), m.vault().encrypt(raw)),
            )
            m.audit(c, u, "workbook.inspect", key)
            return dict(meta, id=key)

    @app.post("/v1/workbooks")
    async def upload(request: Request):
        with m.transaction() as c:
            editor(c, request)
        data = bytearray()
        async for chunk in request.stream():
            if len(chunk) + len(data) > 5000000:
                raise HTTPException(413)
            data.extend(chunk)
        return await run_in_threadpool(inspect_file, bytes(data), request)

    def calculate(c, u, b, options):
        rows = records(c, u)
        try:
            source = m.vault().decrypt(b["source"])
            if options["direction"] == "preserve":
                acts, output = preserve.plan(source, rows, options)
            else:
                acts, output = tracker.plan(source, rows, **options)
        except Exception:
            raise HTTPException(422, "Check sheet, mappings and workbook compatibility")
        fingerprint = m.digest(
            json.dumps([b["id"], b["owner"], rows, options, acts], sort_keys=True)
        )
        return acts, output, fingerprint

    @app.post("/v1/workbooks/{key}/preview")
    def preview(key: str, data: Mapping, request: Request):
        with m.transaction() as c:
            u = editor(c, request)
            b = book(c, u, key)
            if b["report"]:
                raise HTTPException(409, "Already committed")
            options = data.model_dump()
            if options["direction"] != "preserve":
                options.pop("review_existing")
            actions, _, fp = calculate(c, u, b, options)
            c.execute("UPDATE books SET plan=? WHERE id=?", (pack([options, fp]), key))
            return dict(
                token=fp, counts=Counter(a["status"] for a in actions), rows=actions
            )

    @app.post("/v1/workbooks/{key}/commit")
    def commit(key: str, token: str, request: Request):
        with m.transaction() as c:
            u = editor(c, request)
            if hasattr(c, "conn"):
                c.execute("SELECT pg_advisory_xact_lock(hashtext(?))", (u["org"],))
            b = book(c, u, key)
            if b["report"] or not b["plan"]:
                raise HTTPException(409, "Preview required")
            options, fp = unpack(b["plan"])
            acts, output, check = calculate(c, u, b, options)
            if token != fp or fp != check:
                raise HTTPException(409, "Data changed. Preview again.")
            if options["direction"] == "import":
                for a in acts:
                    if a["status"] not in ("create", "update"):
                        continue
                    v = a["values"]
                    cid = a.get("id") or m.uid()
                    if a["status"] == "create":
                        if not c.execute(
                            "INSERT INTO candidates VALUES(?,?,?,?,?,?,?) ON CONFLICT(org,email) DO NOTHING",
                            (
                                cid,
                                u["org"],
                                v["name"],
                                v["email"].lower(),
                                "Excel",
                                u["id"],
                                m.now(),
                            ),
                        ).rowcount:
                            raise HTTPException(409, "Duplicate email")
                    prior = c.execute(
                        "SELECT * FROM profiles WHERE org=? AND candidate=?",
                        (u["org"], cid),
                    ).fetchone()
                    details = unpack(prior["details"]) if prior else {}
                    fixes = details.setdefault("corrections", {})
                    for k, value in v.items():
                        if value and k not in (
                            "name",
                            "email",
                            "score",
                            "stack",
                            "source",
                            "resume_file",
                            "upload_date",
                        ):
                            fixes["primary_skills" if k == "skills" else k] = value
                    c.execute(
                        "INSERT INTO profiles VALUES(?,?,?,1,?) ON CONFLICT(candidate) DO UPDATE SET details=excluded.details,revision=profiles.revision+1",
                        (cid, u["org"], "New", pack(details)),
                    )
                    m.timeline(c, u, cid, "excel." + a["status"], key)
            report = dict(counts=Counter(a["status"] for a in acts), rows=acts)
            c.execute(
                "UPDATE books SET report=?,output=? WHERE id=?",
                (pack(report), m.vault().encrypt(output) if output else None, key),
            )
            m.audit(c, u, "excel." + options["direction"], key)
            return report

    @app.get("/v1/workbooks")
    def books(request: Request):
        with m.transaction() as c:
            u = editor(c, request)
            return [
                dict(
                    id=x["id"],
                    created=x["created"],
                    report=unpack(x["report"]) if x["report"] else None,
                    output=bool(x["ready"]),
                )
                for x in c.execute(
                    "SELECT id,created,report,output IS NOT NULL AS ready FROM books WHERE owner=? AND org=? ORDER BY created DESC LIMIT 30",
                    (u["id"], u["org"]),
                ).fetchall()
            ]

    @app.get("/v1/workbooks/{key}/{part}")
    def get_copy(key: str, part: Literal["source", "output"], request: Request):
        with m.transaction() as c:
            u = editor(c, request)
            raw = book(c, u, key)[part]
            if not raw:
                raise HTTPException(404)
            m.audit(c, u, "excel.download", key)
            data = m.vault().decrypt(raw)
            return download(
                data, part + (".xls" if data.startswith(b"\xd0\xcf") else ".xlsx")
            )
