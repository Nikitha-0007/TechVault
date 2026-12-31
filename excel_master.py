"""Master Excel workbook: the synchronized reporting copy of the candidate database.

The database stays the source of truth. Sync is append-only: it never edits or deletes an existing row,
skips candidates already present (by candidate id, email or phone) and replaces the file atomically after
taking a numbered backup. Concurrent syncs are serialized by a process lock plus an OS file lock.
"""

import hashlib
import io
import json
import logging
import os
import re
import shutil
import threading
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException, Request
from openpyxl import Workbook, load_workbook
from openpyxl.formula.translate import Translator
from pydantic import BaseModel, Field

import ai_provider  # noqa: F401  (keeps import order stable for the embedder cache)
import candidate_index
import config
import matching
from ats_common import admin, reader, writer

log = logging.getLogger("techvault.excel")
MAX_BYTES = 15 * 1024 * 1024
KEEP_VERSIONS = 50

FIELDS = {
    "candidate_id": "Candidate ID", "name": "Full name", "first_name": "First name", "last_name": "Last name", "email": "Email",
    "phone": "Phone", "alternate_phone": "Alternate phone", "location": "Current location", "preferred_location": "Preferred location",
    "linkedin": "LinkedIn", "github": "GitHub", "portfolio": "Portfolio", "title": "Current designation", "company": "Current company",
    "total_experience": "Total experience (years)", "relevant_experience": "Relevant experience (years)", "employment_type": "Employment type",
    "current_ctc": "Current salary", "expected_ctc": "Expected salary", "notice_period": "Notice period", "availability": "Availability",
    "primary_skills": "Primary skills", "secondary_skills": "Secondary skills", "programming_languages": "Programming languages",
    "frameworks": "Frameworks", "libraries": "Libraries", "databases": "Databases", "cloud_platforms": "Cloud platforms",
    "devops_tools": "DevOps tools", "ai_ml_skills": "AI/ML technologies", "degree": "Degree", "specialization": "Specialization",
    "institution": "College/University", "graduation_year": "Graduation year", "score": "CGPA/Percentage", "certifications": "Certifications",
    "projects": "Projects", "previous_companies": "Previous companies", "previous_titles": "Previous roles", "achievements": "Achievements",
    "languages": "Languages known", "summary": "Professional summary", "source": "Source", "upload_date": "Resume upload date",
    "resume_file": "Resume file",
}
SYNONYMS = {
    "candidate_id": "candidate id|id|candidateid|techvault id|ref",
    "name": "name|full name|candidate name|candidate|rname|applicant name",
    "first_name": "first name|firstname|given name", "last_name": "last name|lastname|surname|family name",
    "email": "email|email id|e mail|email address|mail id|mail", "phone": "phone|mobile|contact|contact no|phone number|mobile number|contact number|mobile no",
    "alternate_phone": "alternate phone|alternate contact|alt phone|alternate mobile|alt contact",
    "location": "location|current location|current city|city|place", "preferred_location": "preferred location|preferred city|pref location",
    "linkedin": "linkedin|linkedin url|linkedin profile", "github": "github|github url|github profile", "portfolio": "portfolio|website|portfolio url",
    "title": "designation|current designation|job title|title|role|current role", "company": "company|current company|employer|current employer|organization",
    "total_experience": "experience|total experience|total exp|exp|years of experience|yoe|total experience years",
    "relevant_experience": "relevant experience|relevant exp|rel exp", "employment_type": "employment type|job type|type",
    "current_ctc": "current ctc|ctc|current salary|current package|c ctc", "expected_ctc": "expected ctc|ectc|expected salary|expected package",
    "notice_period": "notice period|np|notice", "availability": "availability|available from|joining",
    "primary_skills": "skills|key skills|primary skills|technical skills|skill set|tech stack",
    "secondary_skills": "secondary skills|other skills", "programming_languages": "programming languages|languages known technical",
    "frameworks": "frameworks", "libraries": "libraries", "databases": "databases|database|db", "cloud_platforms": "cloud|cloud platforms",
    "devops_tools": "devops|devops tools|tools", "ai_ml_skills": "ai ml|ai/ml|ml skills|ai skills", "degree": "degree|qualification|highest qualification|education",
    "specialization": "specialization|specialisation|branch|stream", "institution": "college|university|institution|college university|college/university",
    "graduation_year": "graduation year|passing year|year of passing|grad year", "score": "cgpa|percentage|cgpa percentage|marks|cgpa/percentage",
    "certifications": "certifications|certification|certificates", "projects": "projects|project", "previous_companies": "previous companies|previous company|past companies",
    "previous_titles": "previous roles|previous designations|past roles", "achievements": "achievements|awards", "languages": "languages|languages known|spoken languages",
    "summary": "summary|professional summary|profile summary|about", "source": "source|candidate source|sourced from",
    "upload_date": "upload date|resume upload date|uploaded on|date", "resume_file": "resume|resume file|cv|resume name|file name",
}
_SYN = {}
for _field, _names in SYNONYMS.items():
    for _n in _names.split("|"):
        _SYN.setdefault(re.sub(r"[^a-z0-9]", "", _n), _field)


def header_key(text):
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def suggest_mapping(headers):
    used, mapping = set(), {}
    for h in headers:
        f = _SYN.get(header_key(h))
        if f and f not in used:
            mapping[h] = f
            used.add(f)
        else:
            mapping[h] = None
    return mapping


def norm_email(v):
    v = str(v or "").strip().lower()
    return v if "@" in v else None


def norm_phone(v):
    d = re.sub(r"\D", "", str(v or ""))
    return d[-10:] if len(d) >= 10 else None


# ------------------------------------------------------------------ locking and files
_process_locks = {}
_guard = threading.Lock()


@contextmanager
def exclusive(path, timeout=60):
    """Process-wide lock plus an OS-level lock file, so separate workers cannot interleave appends."""
    with _guard:
        lock = _process_locks.setdefault(str(path), threading.Lock())
    if not lock.acquire(timeout=timeout):
        raise TimeoutError("Another workbook update is still running")
    handle = None
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        handle = open(path, "a+b")
        deadline = time.time() + timeout
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > deadline:
                    raise TimeoutError("Another process is updating the workbook")
                time.sleep(0.05)
        yield
    finally:
        if handle:
            try:
                if os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            handle.close()
        lock.release()


def org_dir(org):
    d = config.data_dir() / "excel" / hashlib.sha256(org.encode()).hexdigest()[:16]
    (d / "backups").mkdir(parents=True, exist_ok=True)
    return d


def sha_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def atomic_write(path, data):
    tmp = Path(str(path) + f".tmp-{os.getpid()}-{threading.get_ident()}")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def check_workbook_bytes(raw):
    """Structural checks before openpyxl sees the file. Returns 'xlsx' or 'xls'."""
    if len(raw) > MAX_BYTES or len(raw) < 100:
        raise ValueError("Workbook size is outside the supported range")
    if raw.startswith(b"\xd0\xcf\x11\xe0"):
        return "xls"
    if not raw.startswith(b"PK\x03\x04"):
        raise ValueError("Not an Excel workbook")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        if "xl/workbook.xml" not in names:
            raise ValueError("Not an Excel workbook")
        if any(n.lower().endswith("vbaproject.bin") for n in names):
            raise ValueError("Macro-enabled workbooks are not accepted")
        if sum(i.file_size for i in z.infolist()) > 200 * 1024 * 1024 or len(names) > 2000:
            raise ValueError("Workbook is too large when expanded")
    return "xlsx"


def xls_to_xlsx(raw):
    """One-time conversion of a legacy .xls master. Values are kept; legacy formatting is not."""
    import xlrd

    book = xlrd.open_workbook(file_contents=raw, formatting_info=False)
    out = Workbook()
    out.remove(out.active)
    for sheet in book.sheets():
        ws = out.create_sheet(sheet.name[:31] or "Sheet")
        for r in range(sheet.nrows):
            row = []
            for cidx in range(sheet.ncols):
                cell = sheet.cell(r, cidx)
                v = cell.value
                if cell.ctype == xlrd.XL_CELL_DATE:
                    v = xlrd.xldate.xldate_as_datetime(v, book.datemode)
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    v = bool(v)
                elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    v = None
                elif cell.ctype == xlrd.XL_CELL_NUMBER and float(v).is_integer():
                    v = int(v)
                row.append(v)
            ws.append(row)
    buf = io.BytesIO()
    out.save(buf)
    return buf.getvalue()


def detect_header_row(ws):
    for r in range(1, min(ws.max_row, 15) + 1):
        values = [c.value for c in ws[r]]
        if sum(1 for v in values if isinstance(v, str) and v.strip()) >= 3:
            return r
    return 1


def read_headers(ws, header_row):
    return [(i + 1, str(c.value).strip()) for i, c in enumerate(ws[header_row]) if c.value not in (None, "") and str(c.value).strip()]


def synthetic_workbook():
    wb = Workbook()
    ws = wb.active
    ws.title = "Candidates (SYNTHETIC)"
    ws.append(["SYNTHETIC TEST WORKBOOK. Replace with the real master workbook in Excel Management."])
    ws.append(["Candidate ID", "Name", "Email", "Mobile", "Designation", "Current Company", "Experience", "Skills", "Location", "Notice Period", "Education", "Source"])
    ws.append(["SAMPLE", "Sample Existing Person", "sample.existing@example.org", "9000000001", "Test Engineer", "Example Co", 3, "Selenium, Python", "Pune", "30 days", "B.Tech", "Synthetic"])
    wb.properties.title = "SYNTHETIC TechVault master workbook"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------------ candidate rows
def export_rows(c, m, org, ids):
    """Field dictionaries for the given candidates, built from the same merged data the ATS uses."""
    vault = m.vault()
    rows = candidate_index._rows(c, org, ids)
    by_id = {r["id"]: r for r in rows}
    basics = {}
    if ids:
        marks = ",".join("?" for _ in ids)
        for r in c.execute(f"SELECT c.id,c.name,c.email,c.source,c.created,d.filename,d.created AS uploaded FROM candidates c "
                           f"LEFT JOIN resume_links l ON l.org=c.org AND l.candidate=c.id AND l.version=(SELECT max(v.version) FROM resume_links v WHERE v.candidate=c.id AND v.org=c.org) "
                           f"LEFT JOIN uploads d ON d.id=l.upload AND d.org=l.org WHERE c.org=? AND c.id IN ({marks})", [org, *ids]).fetchall():
            basics[r["id"]] = r
    out = {}
    for cid in ids:
        r = by_id.get(cid)
        if r is None or cid not in basics:
            continue
        parsed = json.loads(vault.decrypt(r["result"])) if r["result"] else {}
        details = json.loads(vault.decrypt(r["details"])) if r["details"] else {}
        flat = candidate_index.flatten(parsed, details)
        f = candidate_index.build_features(flat, parsed, r["listed"] or "")
        p6 = parsed.get("profile6") or {}
        b = basics[cid]
        kinds = f["kinds"]

        def of(*wanted):
            return ", ".join(s for s, k in kinds.items() if k in wanted) or None

        name = b["name"] if b["name"] and not b["name"].lower().startswith("unverified applicant") else flat.get("name")
        parts = (name or "").split()
        phones = p6.get("phones") or []
        out[cid] = dict(
            candidate_id=cid, name=name, first_name=parts[0] if parts else None, last_name=parts[-1] if len(parts) > 1 else None,
            email=b["email"], phone=flat.get("phone") or (phones[0] if phones else None),
            alternate_phone=flat.get("alternate_phone") or (phones[1] if len(phones) > 1 else None),
            location=f["location"], preferred_location=flat.get("preferred_location"), linkedin=flat.get("linkedin"), github=flat.get("github"),
            portfolio=flat.get("portfolio"), title=f["title"], company=f["company"], total_experience=f["exp_years"],
            relevant_experience=f["relevant_years"], employment_type=f["employment_type"], current_ctc=flat.get("current_ctc"),
            expected_ctc=flat.get("expected_ctc"), notice_period=flat.get("notice_period"), availability=f["availability"],
            primary_skills=", ".join(f["skills"][:20]) or None, secondary_skills=", ".join(f["secondary"]) or None,
            programming_languages=of("language"), frameworks=of("framework"), libraries=of("library"), databases=of("database"),
            cloud_platforms=of("cloud"), devops_tools=of("devops"), ai_ml_skills=of("ai_ml"), degree=f["degree"], specialization=f["specialization"],
            institution=(f["edu"][0]["institution"] if f["edu"] else flat.get("institution")),
            graduation_year=(f["edu"][0]["year"] if f["edu"] and f["edu"][0]["year"] else flat.get("graduation_year")),
            score=(f["edu"][0]["score"] if f["edu"] else None), certifications=", ".join(f["certs"]) or None,
            projects="; ".join(p["name"] for p in f["projects"] if p["name"]) or None,
            previous_companies=flat.get("previous_companies") or (", ".join(dict.fromkeys(j["company"] for j in f["jobs"] if j["company"])) or None),
            previous_titles=", ".join(f["titles"][1:6]) or None, achievements="; ".join(p6.get("achievements") or []) or flat.get("achievements"),
            languages=", ".join(p6.get("languages_spoken") or []) or flat.get("languages"), summary=(flat.get("summary") or "")[:500] or None,
            source=b["source"], resume_file=b["filename"],
            upload_date=time.strftime("%Y-%m-%d", time.gmtime(b["uploaded"] or b["created"])) if (b["uploaded"] or b["created"]) else None,
        )
    return out


def set_cell(cell, value):
    """Write a value; text that looks like a formula is stored as literal text (no formula injection)."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        cell.value = value
        cell.data_type = "s"
        cell.quotePrefix = True
    else:
        cell.value = value


def last_data_row(ws, header_row, columns):
    for r in range(ws.max_row, header_row, -1):
        if any(ws.cell(r, col).value not in (None, "") for col in columns):
            return r
    return header_row


# ------------------------------------------------------------------ core operations
def config_row(c, org):
    row = c.execute("SELECT * FROM xl_master WHERE org=?", (org,)).fetchone()
    return row


def next_version(c, org):
    return (c.execute("SELECT max(version) AS v FROM xl_versions WHERE org=?", (org,)).fetchone()["v"] or 0) + 1


def count_rows(path):
    """Non-empty rows below the first row of the first sheet (a version note, not used for logic)."""
    try:
        wb = load_workbook(path, read_only=True)
        try:
            ws = wb[wb.sheetnames[0]]
            return sum(1 for row in ws.iter_rows(min_row=2, values_only=True) if any(v not in (None, "") for v in row))
        finally:
            wb.close()
    except Exception:  # noqa: BLE001
        return 0


def record_version(c, m, org, actor, path, reason):
    """Snapshot the file as it is now. History therefore holds every state the master has been in."""
    v = next_version(c, org)
    backup = org_dir(org) / "backups" / f"master-v{v:04d}.xlsx"
    shutil.copyfile(path, backup)
    c.execute("INSERT INTO xl_versions VALUES(?,?,?,?,?,?,?,?,?)",
              (m.uid(), org, v, str(backup.relative_to(config.data_dir())), sha_of(backup), count_rows(backup), reason, actor, m.now()))
    for r in c.execute("SELECT version,file FROM xl_versions WHERE org=? ORDER BY version DESC", (org,)).fetchall()[KEEP_VERSIONS:]:
        try:
            (config.data_dir() / r["file"]).unlink()
        except OSError:
            pass
        c.execute("DELETE FROM xl_versions WHERE org=? AND version=?", (org, r["version"]))
    return v


def data_row_count(path, sheet, header_row, mapping):
    wb = load_workbook(path, read_only=True)
    try:
        ws = wb[sheet]
        cols = [i + 1 for i, h in enumerate(next(ws.iter_rows(min_row=header_row, max_row=header_row, values_only=True), [])) if h in mapping]
        n = 0
        for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
            if any(row[i - 1] not in (None, "") for i in cols if i - 1 < len(row)):
                n += 1
        return n
    finally:
        wb.close()


def configure(c, m, u, raw, filename, sheet=None, header_row=None, synthetic=False):
    kind = check_workbook_bytes(raw)
    original = raw
    if kind == "xls":
        raw = xls_to_xlsx(raw)
    try:
        wb = load_workbook(io.BytesIO(raw), keep_vba=False)
    except Exception:
        raise ValueError("The workbook could not be read")
    names = wb.sheetnames
    sheet = sheet or names[0]
    if sheet not in names:
        raise ValueError("Sheet not found")
    ws = wb[sheet]
    header_row = header_row or detect_header_row(ws)
    headers = [h for _, h in read_headers(ws, header_row)]
    if len(headers) < 2:
        raise ValueError("No column headers found in the header row")
    if len(set(headers)) != len(headers):
        raise ValueError("Duplicate column headers; make each header unique")
    mapping = suggest_mapping(headers)
    org = u["org"]
    d = org_dir(org)
    master = d / "master.xlsx"
    with exclusive(d / "master.lock"):
        previous = config_row(c, org)
        if master.exists() and previous and sha_of(master) != previous["sha"]:
            record_version(c, m, org, u["id"], master, "external edit before replacement")
        if kind == "xls":
            atomic_write(d / "original-upload.xls", original)
        atomic_write(master, raw)
        c.execute("DELETE FROM xl_master WHERE org=?", (org,))
        c.execute("INSERT INTO xl_master VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (org, filename[:120], sheet, header_row, json.dumps(mapping), "master.xlsx", sha_of(master), int(synthetic), m.now(), u["id"]))
        c.execute("DELETE FROM xl_sync WHERE org=?", (org,))  # every candidate re-checks against the new file; present ones are skipped
        record_version(c, m, org, u["id"], master, "configured" + (" (converted from .xls)" if kind == "xls" else "") + (" synthetic" if synthetic else ""))
        rows = data_row_count(master, sheet, header_row, {h: 1 for h in headers})
    return dict(name=filename, sheet=sheet, sheets=names, header_row=header_row, headers=headers, mapping=mapping, rows=rows,
                converted_from_xls=kind == "xls", synthetic=synthetic)


def sync(c, m, org, actor=None, limit=500):
    """Append every candidate not yet in the master workbook. Returns counts; never raises for per-candidate problems."""
    if hasattr(c, "conn"):  # PostgreSQL row-level security scope for background callers
        c.execute("SELECT set_config('techvault.org', ?, true)", (org,))
    cfg = config_row(c, org)
    if not cfg:
        return dict(configured=False, appended=0, duplicates=0, failed=0, pending=0)
    matching.ensure_fresh(c, m, org)
    mapping = {h: f for h, f in json.loads(cfg["mapping"]).items() if f}
    if not mapping:
        return dict(configured=True, appended=0, duplicates=0, failed=0, pending=0, error="No columns are mapped")
    d = org_dir(org)
    master = d / cfg["file"]
    done = {r["candidate"] for r in c.execute("SELECT candidate FROM xl_sync WHERE org=? AND status IN ('synced','duplicate')", (org,)).fetchall()}
    todo = [r["candidate"] for r in c.execute("SELECT i.candidate FROM cand_index i JOIN candidates k ON k.id=i.candidate WHERE i.org=? ORDER BY k.created,k.id", (org,)).fetchall()
            if r["candidate"] not in done][:limit]
    result = dict(configured=True, appended=0, duplicates=0, failed=0, pending=0)
    if not todo:
        return result
    try:
        with exclusive(d / "master.lock"):
            if not master.exists():
                raise FileNotFoundError("The master workbook file is missing")
            current = sha_of(master)
            if current != cfg["sha"]:  # edited outside TechVault: keep it, snapshot it, carry on
                record_version(c, m, org, actor, master, "external edit detected")
                log.warning("master workbook changed outside TechVault")
            wb = load_workbook(master, keep_links=True)
            ws = wb[cfg["sheet"]]
            hr = cfg["header_row"]
            heads = {str(cell.value).strip(): cell.column for cell in ws[hr] if cell.value not in (None, "")}
            missing = [h for h in mapping if h not in heads]
            if missing:
                raise ValueError("Mapped columns are missing from the workbook: " + ", ".join(missing[:5]))
            cols = {heads[h]: f for h, f in mapping.items()}
            id_cols = [col for col, f in cols.items() if f in ("candidate_id", "email", "phone")]
            if not id_cols:
                raise ValueError("Map at least one of candidate ID, email or phone so duplicates can be detected")
            last = last_data_row(ws, hr, list(cols))
            seen = {"candidate_id": {}, "email": {}, "phone": {}}
            for r in range(hr + 1, last + 1):
                for col, f in cols.items():
                    if f in seen:
                        v = ws.cell(r, col).value
                        key = str(v).strip() if f == "candidate_id" and v else norm_email(v) if f == "email" else norm_phone(v) if f == "phone" else None
                        if key:
                            seen[f].setdefault(key, r)
            rows = export_rows(c, m, org, todo)
            status, appended_rows = {}, 0
            style_row = last if last > hr else None
            row_no = last
            for cid in todo:
                data = rows.get(cid)
                if data is None:
                    status[cid] = ("failed", None, "Candidate data unavailable")
                    continue
                hit = (seen["candidate_id"].get(cid) or (seen["email"].get(norm_email(data["email"])) if norm_email(data["email"]) else None)
                       or (seen["phone"].get(norm_phone(data["phone"])) if norm_phone(data["phone"]) else None))
                if hit:
                    status[cid] = ("duplicate", hit, "Already present in the workbook")
                    continue
                row_no += 1
                for col, f in cols.items():
                    cell = ws.cell(row_no, col)
                    set_cell(cell, data.get(f))
                    if style_row:
                        src = ws.cell(style_row, col)
                        if src.has_style:
                            cell._style = src._style
                if style_row:  # carry formulas in unmapped columns (serial numbers, derived values)
                    for col in range(1, ws.max_column + 1):
                        if col in cols:
                            continue
                        src = ws.cell(style_row, col)
                        if isinstance(src.value, str) and src.value.startswith("="):
                            ws.cell(row_no, col).value = Translator(src.value, origin=src.coordinate).translate_formula(ws.cell(row_no, col).coordinate)
                            ws.cell(row_no, col)._style = src._style
                        elif src.has_style:
                            ws.cell(row_no, col)._style = src._style
                for f, key in (("candidate_id", cid), ("email", norm_email(data["email"])), ("phone", norm_phone(data["phone"]))):
                    if key:
                        seen[f].setdefault(key, row_no)
                status[cid] = ("synced", row_no, None)
                appended_rows += 1
            if appended_rows:
                for table in ws.tables.values():  # keep Excel tables and filters covering the new rows
                    first, _, end = table.ref.partition(":")
                    end_row = int(re.sub(r"\D", "", end)) if end else 0
                    if end_row in (last, hr) or end_row < row_no:
                        table.ref = f"{first}:{re.sub(r'[0-9]+', '', end)}{row_no}"
                        if table.autoFilter is not None:
                            table.autoFilter.ref = table.ref
                if ws.auto_filter.ref:
                    a, _, b = ws.auto_filter.ref.partition(":")
                    ws.auto_filter.ref = f"{a}:{re.sub(r'[0-9]+', '', b)}{row_no}"
                buf = io.BytesIO()
                wb.save(buf)
                new = buf.getvalue()
                verify = load_workbook(io.BytesIO(new), read_only=True)
                try:
                    vws = verify[cfg["sheet"]]
                    for cid, (st, rn, _) in status.items():
                        if st == "synced":
                            for col, f in cols.items():
                                if f == "candidate_id" and str(vws.cell(rn, col).value) != cid:
                                    raise ValueError("Post-write verification failed")
                finally:
                    verify.close()
                before = sha_of(master)
                try:
                    atomic_write(master, new)
                except PermissionError:
                    raise PermissionError("The master workbook is open in another program. Close it and retry.")
                if sha_of(master) == before:
                    raise OSError("Workbook replacement did not take effect")
                c.execute("UPDATE xl_master SET sha=?,updated=? WHERE org=?", (sha_of(master), m.now(), org))
                record_version(c, m, org, actor, master, f"appended {appended_rows} candidate(s)")
            elif current != cfg["sha"]:
                c.execute("UPDATE xl_master SET sha=?,updated=? WHERE org=?", (current, m.now(), org))
    except Exception as exc:  # noqa: BLE001 - every failure is recorded per candidate and retryable
        reason = (str(exc) or type(exc).__name__)[:300]
        log.error("excel sync failed: %s", type(exc).__name__)
        for cid in todo:
            attempts = (c.execute("SELECT attempts FROM xl_sync WHERE org=? AND candidate=?", (org, cid)).fetchone() or {"attempts": 0})["attempts"]
            c.execute("DELETE FROM xl_sync WHERE org=? AND candidate=?", (org, cid))
            c.execute("INSERT INTO xl_sync VALUES(?,?,?,?,?,?,?)", (org, cid, "failed", None, attempts + 1, reason, m.now()))
        m.audit(c, {"id": actor, "role": None, "org": org} if actor else None, "excel.sync.failed")
        return dict(configured=True, appended=0, duplicates=0, failed=len(todo), pending=0, error=reason)
    for cid, (st, rn, err) in status.items():
        attempts = (c.execute("SELECT attempts FROM xl_sync WHERE org=? AND candidate=?", (org, cid)).fetchone() or {"attempts": 0})["attempts"]
        c.execute("DELETE FROM xl_sync WHERE org=? AND candidate=?", (org, cid))
        c.execute("INSERT INTO xl_sync VALUES(?,?,?,?,?,?,?)", (org, cid, st, rn, attempts + 1 if st == "failed" else attempts, err if st != "synced" else None, m.now()))
        result["appended" if st == "synced" else "duplicates" if st == "duplicate" else "failed"] += 1
    return result


def status_of(c, org):
    cfg = config_row(c, org)
    if not cfg:
        return dict(configured=False)
    counts = {r["status"]: r["n"] for r in c.execute("SELECT status,count(*) AS n FROM xl_sync WHERE org=? GROUP BY status", (org,)).fetchall()}
    indexed = c.execute("SELECT count(*) AS n FROM cand_index WHERE org=?", (org,)).fetchone()["n"]
    failures = [dict(candidate=r["candidate"], error=r["error"], attempts=r["attempts"]) for r in
                c.execute("SELECT candidate,error,attempts FROM xl_sync WHERE org=? AND status='failed' ORDER BY updated DESC LIMIT 50", (org,)).fetchall()]
    path = org_dir(org) / cfg["file"]
    return dict(configured=True, name=cfg["name"], sheet=cfg["sheet"], header_row=cfg["header_row"], mapping=json.loads(cfg["mapping"]),
                synthetic=bool(cfg["synthetic"]), updated=cfg["updated"], exists=path.exists(),
                externally_modified=path.exists() and sha_of(path) != cfg["sha"],
                counts=dict(synced=counts.get("synced", 0), duplicate=counts.get("duplicate", 0), failed=counts.get("failed", 0),
                            pending=max(0, indexed - sum(counts.values()))), failures=failures, fields=FIELDS)


class MappingUpdate(BaseModel):
    mapping: dict[str, str | None]
    sheet: str | None = None
    header_row: int | None = Field(None, ge=1, le=100)


def install(m):
    app = m.app

    def autosync(org, actor=None):
        """Best-effort follow-up after a profile is committed. Failures are recorded and retried by the next sync."""
        if not config.flag("TV_EXCEL_AUTOSYNC", True):
            return None
        try:
            with m.transaction() as c:
                return sync(c, m, org, actor)
        except Exception as exc:  # noqa: BLE001
            log.error("excel autosync error: %s", type(exc).__name__)
            return None

    m.excel_autosync = autosync

    @app.get("/v1/ats/excel")
    def status(request: Request):
        with m.transaction() as c:
            u = reader(m, c, request)
            matching.ensure_fresh(c, m, u["org"])
            return status_of(c, u["org"])

    async def body(request, limit=MAX_BYTES):
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > limit:
                raise HTTPException(413, "Workbook is too large")
            data.extend(chunk)
        return bytes(data)

    @app.post("/v1/ats/excel/master", status_code=201)
    async def upload(request: Request, name: str = "master.xlsx", sheet: str = "", header_row: int = 0):
        raw = await body(request)
        from starlette.concurrency import run_in_threadpool

        def work():
            import intake

            with m.transaction() as c:
                u = admin(m, c, request)
                try:
                    intake.scan(raw)
                except OSError:
                    raise HTTPException(503, "Scanner unavailable")
                except ValueError:
                    raise HTTPException(422, "The scanner rejected this file")
                try:
                    out = configure(c, m, u, raw, Path(name).name or "master.xlsx", sheet or None, header_row or None)
                except ValueError as exc:
                    raise HTTPException(422, str(exc))
                m.audit(c, u, "excel.master.configure")
                return out

        return await run_in_threadpool(work)

    @app.post("/v1/ats/excel/master/synthetic", status_code=201)
    def make_synthetic(request: Request):
        with m.transaction() as c:
            u = admin(m, c, request)
            out = configure(c, m, u, synthetic_workbook(), "SYNTHETIC-master.xlsx", None, None, synthetic=True)
            m.audit(c, u, "excel.master.synthetic")
            return out

    @app.put("/v1/ats/excel/mapping")
    def set_mapping(data: MappingUpdate, request: Request):
        with m.transaction() as c:
            u = admin(m, c, request)
            cfg = config_row(c, u["org"])
            if not cfg:
                raise HTTPException(404, "No master workbook configured")
            wb = load_workbook(org_dir(u["org"]) / cfg["file"], read_only=True)
            try:
                sheet = data.sheet or cfg["sheet"]
                if sheet not in wb.sheetnames:
                    raise HTTPException(422, "Sheet not found")
                hr = data.header_row or cfg["header_row"]
                headers = [str(v).strip() for v in next(wb[sheet].iter_rows(min_row=hr, max_row=hr, values_only=True), []) if v not in (None, "")]
            finally:
                wb.close()
            if any(h not in headers for h in data.mapping):
                raise HTTPException(422, "Mapping refers to a column that does not exist")
            if any(f is not None and f not in FIELDS for f in data.mapping.values()):
                raise HTTPException(422, "Unknown candidate field")
            chosen = [f for f in data.mapping.values() if f]
            if len(chosen) != len(set(chosen)):
                raise HTTPException(422, "Each candidate field can be mapped to one column only")
            if not {"candidate_id", "email", "phone"} & set(chosen):
                raise HTTPException(422, "Map candidate ID, email or phone so duplicates can be detected")
            mapping = {h: data.mapping.get(h) for h in headers}
            c.execute("UPDATE xl_master SET mapping=?,sheet=?,header_row=?,updated=? WHERE org=?", (json.dumps(mapping), sheet, hr, m.now(), u["org"]))
            m.audit(c, u, "excel.mapping.update")
            return dict(mapping=mapping, sheet=sheet, header_row=hr)

    @app.post("/v1/ats/excel/sync")
    def run_sync(request: Request):
        with m.transaction() as c:
            u = writer(m, c, request)
            out = sync(c, m, u["org"], u["id"])
            m.audit(c, u, "excel.sync")
            return out

    @app.get("/v1/ats/excel/download")
    def download(request: Request, version: int = 0):
        from fastapi.responses import Response

        with m.transaction() as c:
            u = writer(m, c, request)
            cfg = config_row(c, u["org"])
            if not cfg:
                raise HTTPException(404, "No master workbook configured")
            path = org_dir(u["org"]) / cfg["file"]
            if version:
                row = c.execute("SELECT file FROM xl_versions WHERE org=? AND version=?", (u["org"], version)).fetchone()
                if not row:
                    raise HTTPException(404, "Version unavailable")
                path = config.data_dir() / row["file"]
                if not path.resolve().is_relative_to(config.data_dir().resolve()):
                    raise HTTPException(404)
            if not path.exists():
                raise HTTPException(404, "Workbook file is missing")
            m.audit(c, u, "excel.download", str(version or "current"))
            return Response(path.read_bytes(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            headers={"Content-Disposition": f'attachment; filename="{re.sub(r"[^A-Za-z0-9._-]", "_", cfg["name"])}"'})

    @app.get("/v1/ats/excel/versions")
    def versions(request: Request):
        with m.transaction() as c:
            u = admin(m, c, request)
            return [dict(version=r["version"], reason=r["reason"], created=r["created"], sha=r["sha"][:12], actor=r["actor"]) for r in
                    c.execute("SELECT * FROM xl_versions WHERE org=? ORDER BY version DESC LIMIT 100", (u["org"],)).fetchall()]

    @app.post("/v1/ats/excel/restore/{version}")
    def restore(version: int, request: Request):
        with m.transaction() as c:
            u = admin(m, c, request)
            cfg, row = config_row(c, u["org"]), c.execute("SELECT * FROM xl_versions WHERE org=? AND version=?", (u["org"], version)).fetchone()
            if not cfg or not row:
                raise HTTPException(404, "Version unavailable")
            d = org_dir(u["org"])
            src = config.data_dir() / row["file"]
            with exclusive(d / "master.lock"):
                if sha_of(d / cfg["file"]) != cfg["sha"]:
                    record_version(c, m, u["org"], u["id"], d / cfg["file"], "external edit before restore")
                atomic_write(d / cfg["file"], src.read_bytes())
                c.execute("UPDATE xl_master SET sha=?,updated=? WHERE org=?", (sha_of(d / cfg["file"]), m.now(), u["org"]))
                record_version(c, m, u["org"], u["id"], d / cfg["file"], f"restored v{version}")
                c.execute("DELETE FROM xl_sync WHERE org=?", (u["org"],))  # re-verify every candidate against the restored file
            m.audit(c, u, "excel.restore", str(version))
            return dict(restored=version)
