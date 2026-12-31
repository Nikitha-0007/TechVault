"""Normalized, searchable projection of each candidate (tables cand_*).

The source of truth stays the encrypted profile and resume parse. This projection holds only
professional attributes needed for ranking and filtering. Names and contact data are never copied;
free text (summary, project descriptions) is stored encrypted.
"""

import hashlib
import json

import ai_provider
import ats_norm as norm

INDEX_VERSION = "idx-1"
SKILL_FIELDS = {
    "primary_skills": "primary",
    "programming_languages": "language",
    "frameworks": "framework",
    "databases": "database",
    "cloud_platforms": "cloud",
    "devops_tools": "devops",
    "ai_ml_skills": "ai_ml",
    "tools": "other",
    "testing_tools": "testing",
    "tech_stack": "other",
    "erp_skills": "other",
    "cybersecurity_skills": "other",
}
STACK_KEYS = {"languages": "language", "frameworks": "framework", "databases": "database", "cloud": "cloud",
              "devops": "devops", "testing": "testing", "other": "other"}


def _list(value):
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [p.strip() for p in str(value).replace("\n", ";").replace(",", ";").split(";") if p.strip()]


def flatten(parsed, details):
    """Merge rule-extracted fields, structured model output and reviewer corrections (corrections win)."""
    flat = {}
    for f in (parsed or {}).get("fields", []):
        flat.setdefault(f["field"], f["value"])
    p6 = (parsed or {}).get("profile6") or {}
    for key in ("location", "preferred_location", "notice_period", "summary", "certifications"):
        if p6.get(key) and key not in flat:
            flat[key] = p6[key]
    for key, value in (details or {}).get("corrections", {}).items():
        if value not in (None, ""):
            flat[key] = value
    return flat


def build_features(flat, parsed=None, listed_skills=""):
    """Pure function: normalised features from one candidate's merged fields. Unknown stays None/empty."""
    parsed = parsed or {}
    p6 = parsed.get("profile6") or {}
    kinds = {}

    def add(items, kind):
        for s in norm.split_skills(items):
            kinds.setdefault(s, kind if kind != "primary" else norm.category(s))

    for field, kind in SKILL_FIELDS.items():
        add(flat.get(field), kind)
    add(listed_skills, "primary")
    for s in p6.get("skills") or []:
        add([s.get("name") or s.get("raw_text")], s.get("category") or "other")
    for key, kind in STACK_KEYS.items():
        add((p6.get("tech_stack") or {}).get(key), kind)
    add(list((parsed.get("stack") or {}).get("evidence", {}).keys()), "primary")
    secondary = [s for s in norm.split_skills(flat.get("secondary_skills")) if s not in kinds]
    for s in secondary:
        kinds[s] = "secondary"

    jobs = []
    for i, job in enumerate(p6.get("professional_experience") or []):
        jobs.append(dict(seq=i, title=job.get("title"), company=job.get("company"), start=job.get("start_date"),
                         end=job.get("end_date"), months=None, current=int(bool(job.get("is_current")))))
    exp = norm.years(flat.get("total_experience"))
    if exp is None and p6.get("experience_months"):
        exp = round(p6["experience_months"] / 12, 2)
    relevant = norm.years(flat.get("relevant_experience"))

    edu = []
    for i, e in enumerate(p6.get("education") or []):
        edu.append(dict(seq=i, degree=e.get("degree"), specialization=e.get("specialization"),
                        institution=e.get("institution") or e.get("university"),
                        year=int(e["end_year"]) if str(e.get("end_year") or "").isdigit() else None,
                        score=e.get("score")))
    if not edu and (flat.get("degree") or flat.get("institution")):
        edu.append(dict(seq=0, degree=flat.get("degree"), specialization=flat.get("specialization"),
                        institution=flat.get("institution"),
                        year=int(flat["graduation_year"]) if str(flat.get("graduation_year") or "").isdigit() else None,
                        score=None))
    levels = [norm.degree_level(e["degree"]) for e in edu if e.get("degree")]
    levels = [lv for lv in levels if lv]
    top = max(edu, key=lambda e: norm.degree_level(e.get("degree")) or 0, default=None)

    titles = []
    for t in [flat.get("title")] + _list(flat.get("previous_titles")) + [j["title"] for j in jobs]:
        if t and t not in titles:
            titles.append(t)
    certs = list(dict.fromkeys(_list(flat.get("certifications")) + _list(p6.get("certifications"))))
    projects = []
    for i, pr in enumerate(p6.get("projects") or []):
        projects.append(dict(seq=i, name=pr.get("name"), technologies=", ".join(pr.get("technologies") or []),
                             description=pr.get("description") or ""))
    if not projects and flat.get("project_name"):
        projects.append(dict(seq=0, name=flat.get("project_name"), technologies=flat.get("technologies") or "",
                             description=flat.get("project_description") or ""))
    for pr in projects:  # technologies named in projects count as (weaker) skill evidence
        for s in norm.split_skills(pr["technologies"]):
            kinds.setdefault(s, norm.category(s))
    domain = " ".join(x for x in [flat.get("summary"), flat.get("industry"), flat.get("domain"), flat.get("project_domain"),
                                  *[f"{p['name'] or ''} {p['description']}" for p in projects]] if x)[:4000]
    return dict(
        phone=flat.get("phone") or next(iter(p6.get("phones") or []), None),
        title=flat.get("title") or (titles[0] if titles else None),
        company=flat.get("company"),
        location=flat.get("location"),
        exp_years=exp,
        relevant_years=relevant,
        degree_level=max(levels) if levels else norm.degree_level(flat.get("degree")),
        degree=(top or {}).get("degree") or flat.get("degree"),
        specialization=(top or {}).get("specialization") or flat.get("specialization"),
        notice_days=norm.notice_days(flat.get("notice_period")),
        availability=flat.get("availability"),
        employment_type=flat.get("employment_type"),
        skills=[s for s in kinds if kinds[s] != "secondary"],
        secondary=secondary,
        kinds=kinds,
        titles=titles,
        certs=certs,
        jobs=jobs,
        edu=edu,
        projects=projects,
        domain=domain,
    )


def phone_key(m, value):
    """Keyed hash of the last ten digits: lets recruiters search by phone without storing the number."""
    import hmac

    digits = "".join(ch for ch in str(value or "") if ch.isdigit())[-10:]
    if len(digits) < 7:
        return None
    key = hashlib.sha256(b"tv-phone-index" + m.os.environ["TECHVAULT_KEY"].encode()).digest()
    return hmac.new(key, digits.encode(), "sha256").hexdigest()[:32]


def signature(feat, embedder_id):
    blob = json.dumps({k: v for k, v in feat.items() if k not in ("kinds", "phone")} | {"phone": bool(feat.get("phone"))}, sort_keys=True, default=str)
    phone = "".join(ch for ch in str(feat.get("phone") or "") if ch.isdigit())[-10:]
    return hashlib.sha256((INDEX_VERSION + embedder_id + blob + hashlib.sha256(phone.encode()).hexdigest()).encode()).hexdigest()[:32]


def _rows(c, org, ids=None):
    sql = """SELECT c.id,coalesce(p.state,'New') AS state,p.details,d.result,l.skills AS listed
      FROM candidates c LEFT JOIN profiles p ON p.org=c.org AND p.candidate=c.id
      LEFT JOIN resume_links l ON l.org=c.org AND l.candidate=c.id AND l.version=(SELECT max(v.version) FROM resume_links v WHERE v.candidate=c.id AND v.org=c.org)
      LEFT JOIN uploads d ON d.org=c.org AND d.id=l.upload
      WHERE c.org=? AND NOT EXISTS(SELECT 1 FROM candidate_controls cc WHERE cc.org=c.org AND cc.candidate=c.id AND cc.blocked=1)
      AND NOT EXISTS(SELECT 1 FROM merges g WHERE g.org=c.org AND g.origin=c.id) AND coalesce(p.state,'New')<>'Archived'"""
    args = [org]
    if ids is not None:
        ids = list(ids)
        if not ids:
            return []
        sql += " AND c.id IN (" + ",".join("?" for _ in ids) + ")"
        args += ids
    return c.execute(sql + " ORDER BY c.id", args).fetchall()


def reindex(c, m, org, ids=None, force=False):
    """Bring cand_index up to date for an organization. Returns the number of candidates rebuilt."""
    if hasattr(c, "conn"):  # PostgreSQL: concurrent rebuilds of one org would collide on the primary keys; serialize them per org until commit
        c.execute("SELECT pg_advisory_xact_lock(hashtext(?))", ("tv-index:" + org,))
    emb = ai_provider.embedder()
    vault = m.vault()
    existing = {r["candidate"]: (r["sig"], r["embedder"]) for r in c.execute(
        "SELECT candidate,sig,embedder FROM cand_index WHERE org=?", (org,)).fetchall()}
    rows = _rows(c, org, ids)
    pending = []
    for r in rows:
        parsed = json.loads(vault.decrypt(r["result"])) if r["result"] else {}
        details = json.loads(vault.decrypt(r["details"])) if r["details"] else {}
        feat = build_features(flatten(parsed, details), parsed, r["listed"] or "")
        sig = signature(feat, emb.id)
        if force or existing.get(r["id"]) != (sig, emb.id):
            pending.append((r["id"], feat, sig))
    for start in range(0, len(pending), 64):
        batch = pending[start:start + 64]
        title_texts = [" ; ".join(f["titles"][:3]) or (f["title"] or "") for _, f, _ in batch]
        text_texts = [" ".join(filter(None, [f["title"], " ".join(f["skills"][:30]), f["domain"][:600]])) for _, f, _ in batch]
        tv, xv = emb.embed(title_texts), emb.embed(text_texts)
        for (cid, f, sig), a, b in zip(batch, tv, xv):
            write(c, vault, org, cid, f, sig, emb.id, ai_provider.pack(a), ai_provider.pack(b), m)
    keep = {r["id"] for r in rows} if ids is None else None
    if keep is not None:
        for stale in set(existing) - keep:
            c.execute("DELETE FROM cand_index WHERE org=? AND candidate=?", (org, stale))
            for table in ("cand_skill", "cand_edu", "cand_job", "cand_project", "cand_cert"):
                c.execute(f"DELETE FROM {table} WHERE org=? AND candidate=?", (org, stale))
    return len(pending)


def write(c, vault, org, cid, f, sig, embedder_id, title_vec, text_vec, m=None):
    import time

    for table in ("cand_index", "cand_skill", "cand_edu", "cand_job", "cand_project", "cand_cert"):
        c.execute(f"DELETE FROM {table} WHERE org=? AND candidate=?", (org, cid))
    c.execute(
        "INSERT INTO cand_index(org,candidate,sig,title,company,location,exp_years,relevant_years,degree_level,degree,specialization,"
        "notice_days,phone_key,availability,employment_type,skills,secondary,titles,certs,domain,title_vec,text_vec,embedder,updated) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (org, cid, sig, f["title"], f["company"], f["location"], f["exp_years"], f["relevant_years"], f["degree_level"],
         f["degree"], f["specialization"], f["notice_days"], (phone_key(m, f.get("phone")) if m else None), f["availability"], f["employment_type"],
         json.dumps(f["skills"]), json.dumps(f["secondary"]), json.dumps(f["titles"]), json.dumps(f["certs"]),
         vault.encrypt(f["domain"].encode()) if f["domain"] else None, title_vec, text_vec, embedder_id, int(time.time())),
    )
    for skill, kind in f["kinds"].items():
        c.execute("INSERT INTO cand_skill VALUES(?,?,?,?)", (org, cid, skill, kind))
    for e in f["edu"]:
        c.execute("INSERT INTO cand_edu VALUES(?,?,?,?,?,?,?,?)",
                  (org, cid, e["seq"], e["degree"], e["specialization"], e["institution"], e["year"], e["score"]))
    for j in f["jobs"]:
        c.execute("INSERT INTO cand_job VALUES(?,?,?,?,?,?,?,?,?)",
                  (org, cid, j["seq"], j["title"], j["company"], j["start"], j["end"], j["months"], j["current"]))
    for p in f["projects"]:
        c.execute("INSERT INTO cand_project VALUES(?,?,?,?,?,?)",
                  (org, cid, p["seq"], p["name"], p["technologies"], vault.encrypt(p["description"].encode()) if p["description"] else None))
    for cert in f["certs"]:
        c.execute("INSERT INTO cand_cert VALUES(?,?,?) ON CONFLICT DO NOTHING", (org, cid, cert[:200]))
