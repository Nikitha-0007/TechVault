"""Hybrid, explainable candidate ranking.

Deterministic: identical job spec, weights, candidate data and embedder always produce identical
scores and order (ties break on candidate id). The local LLM is never used to produce a score.

Score = weighted mean of the categories that could be evaluated, scaled by a mild coverage factor so a
nearly empty profile cannot outrank a well-evidenced one. Missing candidate data is reported as
"unknown", never as a mismatch.
"""

import io
import json
import logging
import time
from operator import mul

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, Field

import ai_provider
import ats_norm as norm
import candidate_index
import jobs_ats
from ats_common import admin, reader, writer

log = logging.getLogger("techvault.match")
ALGO = "match-1.0"
DEFAULT_WEIGHTS = dict(skills=35, experience=25, role=15, education=10, projects=10, certifications=5, location=0, availability=0)
CATEGORIES = list(DEFAULT_WEIGHTS)
LABELS = dict(skills="Technical skills", experience="Relevant experience", role="Job role similarity", education="Education",
             projects="Projects and domain", certifications="Certifications", location="Location", availability="Availability")
SECONDARY_CREDIT = 0.8
SEMANTIC_MIN = 0.82
SEMANTIC_CREDIT = 0.7
COVERAGE_FLOOR = 0.9  # a profile with no evaluable criteria keeps at most 90% of its raw score
SENIORITY = {"senior", "sr", "junior", "jr", "lead", "principal", "associate", "staff", "chief", "head", "i", "ii", "iii", "iv", "trainee", "intern"}
ROLE_SYNONYMS = {"developer": "engineer", "programmer": "engineer", "sde": "engineer", "swe": "engineer", "dev": "engineer", "engg": "engineer",
                 "analyst": "analyst", "qa": "tester", "sdet": "tester", "devops": "devops", "sre": "devops"}
# embedder specific calibration of cosine similarity into 0..1 for the projects/domain category
CALIBRATION = {"minilm-l6-v2": (0.15, 0.65), "default": (0.05, 0.45)}


def normalize_weights(raw):
    if not isinstance(raw, dict):
        raise ValueError("Weights must be an object")
    unknown = set(raw) - set(CATEGORIES)
    if unknown:
        raise ValueError("Unknown weight: " + ", ".join(sorted(unknown)))
    w = {k: float(raw.get(k, 0)) for k in CATEGORIES}
    if any(v < 0 or v != v or v > 1000 for v in w.values()):
        raise ValueError("Weights must be between 0 and 1000")
    total = sum(w.values())
    if total <= 0:
        raise ValueError("At least one weight must be positive")
    return {k: round(v * 100 / total, 4) for k, v in w.items()}


def _role_tokens(title):
    out = set()
    for t in norm.tokens(title):
        t = ROLE_SYNONYMS.get(t, t)
        if t not in SENIORITY:
            out.add(t)
    return out


def _cos(a, b):
    return ai_provider.dot(a, b) if a is not None and b is not None and len(a) == len(b) else 0.0


class JobContext:
    """Everything derived from the job once per run."""

    def __init__(self, spec, embedder, weights, skill_sim=None):
        self.spec, self.weights, self.embedder = spec, weights, embedder
        self.required = list(spec.get("required_skills") or [])
        self.preferred = [s for s in (spec.get("preferred_skills") or []) if s not in self.required]
        self.role_tokens = _role_tokens(spec.get("title", ""))
        text = " ".join(filter(None, [spec.get("title"), " ".join(self.required + self.preferred), spec.get("domain"),
                                      " ".join((spec.get("responsibilities") or [])[:5]), (spec.get("description") or "")[:600]]))
        tv, xv = embedder.embed([spec.get("title", ""), text])
        self.title_vec, self.text_vec = tv, xv
        self.skill_sim = skill_sim or {}  # job skill -> {candidate skill: similarity}
        self.min_exp, self.max_exp = spec.get("min_experience"), spec.get("max_experience")
        self.rel_exp = spec.get("relevant_experience")
        self.req_edu = norm.degree_level(spec.get("required_education"))
        self.pref_edu = norm.degree_level(spec.get("preferred_education"))
        self.certs_req = [c for c in spec.get("required_certifications") or []]
        self.certs_pref = [c for c in spec.get("preferred_certifications") or []]
        self.cities = [norm.location_key(x) for x in spec.get("preferred_location") or [] if norm.location_key(x)]
        self.max_notice = spec.get("notice_period_max_days")
        lo, hi = CALIBRATION.get(embedder.id, CALIBRATION["default"])
        self.lo, self.hi = lo, hi
        self.job_skills = set(self.required) | set(self.preferred)
        self.related = {j: [(o, norm.family_credit(j, o)) for o in sorted(norm.RELATED.get(j, ()))] for j in self.job_skills}
        self.job_family = set().union(*(norm.RELATED.get(j, frozenset()) for j in self.job_skills)) if self.job_skills else set()


class Cand:
    """In-memory candidate features decoded once per cache fill."""

    __slots__ = ("id", "title", "company", "location", "exp", "rel", "level", "degree", "notice", "skills", "secondary", "titles",
                 "certs", "tvec", "xvec", "skillset", "secset", "role_tokens", "allskills", "certs_lower")

    def __init__(self, row):
        self.id = row["candidate"]
        self.title, self.company, self.location = row["title"], row["company"], row["location"]
        self.exp, self.rel, self.level = row["exp_years"], row["relevant_years"], row["degree_level"]
        self.degree, self.notice = row["degree"], row["notice_days"]
        self.skills, self.secondary = json.loads(row["skills"]), json.loads(row["secondary"])
        self.titles, self.certs = json.loads(row["titles"]), json.loads(row["certs"])
        self.tvec = ai_provider.unpack(row["title_vec"]) if row["title_vec"] else None
        self.xvec = ai_provider.unpack(row["text_vec"]) if row["text_vec"] else None
        self.skillset, self.secset = set(self.skills), set(self.secondary)
        self.role_tokens = [_role_tokens(t) for t in self.titles[:4]]
        self.allskills = self.skillset | self.secset
        self.certs_lower = [x.lower() for x in self.certs]


def skill_credit(skill, cand, ctx):
    """(credit 0..1, how) for one job skill against one candidate."""
    if skill in cand.skillset:
        return 1.0, "exact"
    if skill in cand.secset:
        return SECONDARY_CREDIT, "secondary"
    best, how = 0.0, None
    for other, credit in ctx.related.get(skill, ()):  # tiny precomputed family list per job skill
        if credit > best and other in cand.allskills:
            best, how = credit, "related: " + other
    sims = ctx.skill_sim.get(skill)
    if sims and SEMANTIC_CREDIT > best:
        for other in cand.allskills:
            sim = sims.get(other)
            if sim and sim >= SEMANTIC_MIN:
                best, how = SEMANTIC_CREDIT, f"semantic: {other} ({sim:.2f})"
                break
    return best, how


def _range_note(lo, hi):
    return f"{lo:g}-{hi:g} years" if lo is not None and hi is not None else f"{lo:g}+ years" if lo is not None else f"up to {hi:g} years"


def score_candidate(ctx, cand, tsim=None, xsim=None, detail=True):
    """Score one candidate. With detail=False only the number and the mandatory flag are produced (fast path for ranking);
    the same arithmetic runs in both modes, so the full explanation of a kept candidate always carries the ranked score."""
    cats, unknown, mandatory = {}, [], {}
    matched, missing_req, missing_pref, strengths, gaps = [], [], [], [], []
    if tsim is None and cand.tvec is not None:
        tsim = _cos(ctx.title_vec, cand.tvec)
    if xsim is None and cand.xvec is not None:
        xsim = _cos(ctx.text_vec, cand.xvec)

    # ---- skills
    if (ctx.required or ctx.preferred) and cand.allskills:
        req = [(s,) + skill_credit(s, cand, ctx) for s in ctx.required]
        pref = [(s,) + skill_credit(s, cand, ctx) for s in ctx.preferred]
        parts = []
        if req:
            parts.append((0.8 if pref else 1.0, sum(x[1] for x in req) / len(req)))
        if pref:
            parts.append((0.2 if req else 1.0, sum(x[1] for x in pref) / len(pref)))
        cats["skills"] = sum(w * v for w, v in parts)
        hit = sum(1 for x in req if x[1] >= SECONDARY_CREDIT)
        mandatory["required skills"] = hit == len(req) if req else None
        if detail:
            for s, credit, how in req + pref:
                if credit > 0:
                    matched.append(dict(skill=s, via=how, credit=round(credit, 2), required=s in ctx.required))
                elif s in ctx.required:
                    missing_req.append(s)
                else:
                    missing_pref.append(s)
            if req:
                names = [x[0] for x in req if x[1] >= SECONDARY_CREDIT]
                (strengths if hit == len(req) else gaps).append(f"{hit} of {len(req)} required skills evidenced" + (f" ({', '.join(names[:6])})" if names else ""))
            if missing_req:
                gaps.append("Missing required: " + ", ".join(missing_req[:8]))
    elif ctx.required or ctx.preferred:
        unknown.append("skills")
        mandatory["required skills"] = None

    # ---- experience
    years = cand.rel if ctx.rel_exp is not None and cand.rel is not None else cand.exp
    if ctx.min_exp is not None or ctx.max_exp is not None or ctx.rel_exp is not None:
        if years is None:
            unknown.append("experience")
            mandatory["minimum experience"] = None
        else:
            lo = ctx.rel_exp if ctx.rel_exp is not None and cand.rel is not None else ctx.min_exp
            hi = ctx.max_exp
            if lo is not None and years < lo:
                v = max(0.0, 1 - (lo - years) / max(lo, 1))
                mandatory["minimum experience"] = False
                if detail:
                    gaps.append(f"{years:g} years of experience is below the {lo:g} required")
            elif hi is not None and years > hi:
                v = max(0.7, 1 - 0.1 * (years - hi) / max(hi, 1))
                mandatory["minimum experience"] = True
                if detail:
                    strengths.append(f"{years:g} years exceeds the {_range_note(ctx.min_exp, hi)} range")
            else:
                v = 1.0
                mandatory["minimum experience"] = True
                if detail:
                    strengths.append(f"{years:g} years meets the {_range_note(ctx.min_exp, hi)} requirement")
            cats["experience"] = v

    # ---- role similarity
    if ctx.role_tokens and ctx.spec.get("title"):
        if not cand.titles:
            unknown.append("role")
        else:
            overlap = max((len(ctx.role_tokens & t) / len(ctx.role_tokens) for t in cand.role_tokens if t), default=0.0)
            cats["role"] = min(1.0, 0.5 * overlap + 0.5 * max(0.0, tsim or 0.0))
            if detail:
                (strengths if cats["role"] >= 0.55 else gaps).append(f"Title '{cand.titles[0]}' vs '{ctx.spec['title']}' ({cats['role'] * 100:.0f}% similar)")

    # ---- education
    wanted = ctx.req_edu or ctx.pref_edu
    if wanted:
        if cand.level is None:
            unknown.append("education")
            mandatory["education"] = None
        else:
            if ctx.req_edu:
                v = 1.0 if cand.level >= ctx.req_edu else 0.5 if cand.level == ctx.req_edu - 1 else 0.2
                mandatory["education"] = cand.level >= ctx.req_edu
            else:
                v = 1.0
            if ctx.pref_edu and cand.level < ctx.pref_edu:
                v *= 0.9
            cats["education"] = v
            if detail:
                (strengths if v >= 0.9 else gaps).append(f"Education: {cand.degree or 'degree level ' + str(cand.level)}")

    # ---- projects and domain
    if xsim is not None:
        cats["projects"] = max(0.0, min(1.0, (xsim - ctx.lo) / (ctx.hi - ctx.lo)))
    else:
        unknown.append("projects")

    # ---- certifications
    wanted_certs = ctx.certs_req + ctx.certs_pref
    if wanted_certs:
        if not cand.certs:
            unknown.append("certifications")
            if ctx.certs_req:
                mandatory["certifications"] = None
        else:
            held = cand.certs_lower
            has = lambda name: any(name.lower() in h or h in name.lower() for h in held)  # noqa: E731
            req_hit = [x for x in ctx.certs_req if has(x)]
            pref_hit = [x for x in ctx.certs_pref if has(x)]
            cats["certifications"] = (len(req_hit) + len(pref_hit)) / len(wanted_certs)
            if ctx.certs_req:
                mandatory["certifications"] = len(req_hit) == len(ctx.certs_req)
            if detail:
                (strengths if req_hit or pref_hit else gaps).append("Certifications matched: " + (", ".join(req_hit + pref_hit) or "none of those requested"))

    # ---- location and availability (informational by default; weights are configurable)
    flags = {}
    if ctx.cities:
        key = norm.location_key(cand.location)
        if key is None:
            unknown.append("location")
        else:
            ok = key in ctx.cities or "remote" in ctx.cities
            cats["location"] = 1.0 if ok else 0.3
            if detail:
                flags["location"] = "match" if ok else f"candidate in {cand.location}"
    if ctx.max_notice is not None:
        if cand.notice is None:
            unknown.append("availability")
        else:
            cats["availability"] = 1.0 if cand.notice <= ctx.max_notice else max(0.0, 1 - (cand.notice - ctx.max_notice) / 90)
            if detail:
                flags["availability"] = f"{cand.notice} day notice"

    # ---- combine
    weights = ctx.weights
    wk = wa = num = 0.0
    for k, w in weights.items():
        if w <= 0:
            continue
        if k in cats:
            wk += w
            wa += w
            num += w * cats[k]
        elif k in unknown:
            wa += w
    if wk > 0:
        coverage = wk / wa if wa else 1.0
        total = num / wk * (COVERAGE_FLOOR + (1 - COVERAGE_FLOOR) * coverage) * 100
    else:
        coverage, total = 0.0, 0.0
    total = round(total, 2)
    mandatory_ok = all(v is not False for v in mandatory.values())
    if not detail:
        return total, mandatory_ok, None
    d = dict(
        categories={k: dict(label=LABELS[k], weight=round(weights[k], 2), score=None if k not in cats else round(cats[k] * 100, 1),
                            status="scored" if k in cats else "unknown" if k in unknown else "not requested") for k in CATEGORIES},
        matched=matched, missing_required=missing_req, missing_preferred=missing_pref, additional=_additional(ctx, cand), unknown=unknown,
        coverage=round(coverage, 3), mandatory=mandatory, strengths=strengths, gaps=gaps, flags=flags,
        experience=dict(candidate_years=years, min=ctx.min_exp, max=ctx.max_exp),
        education=dict(degree=cand.degree, level=cand.level, required=ctx.req_edu, preferred=ctx.pref_edu),
    )
    d["explanation"] = explain(d, total)
    return total, mandatory_ok, d


def _additional(ctx, cand):
    out = []
    for s in cand.skills:
        if s in ctx.job_skills or s in out:
            continue
        if ctx.job_family & norm.RELATED.get(s, frozenset()):
            out.append(s)
        if len(out) == 8:
            break
    return out


def explain(d, total):
    """Deterministic plain-language summary of why the score is what it is."""
    parts = [f"Overall {total:.1f}/100."]
    scored = [(v["label"], v["score"], v["weight"]) for v in d["categories"].values() if v["status"] == "scored" and v["weight"] > 0]
    if scored:
        parts.append("Strongest: " + ", ".join(f"{n} ({s:.0f}%)" for n, s, _ in sorted(scored, key=lambda x: (-x[1], x[0]))[:2]) + ".")
        weakest = sorted(scored, key=lambda x: (x[1], x[0]))[0]
        if weakest[1] < 70:
            parts.append(f"Weakest: {weakest[0]} ({weakest[1]:.0f}%).")
    if d["missing_required"]:
        parts.append("Missing required skills: " + ", ".join(d["missing_required"][:5]) + ".")
    if d["unknown"]:
        parts.append("Not evaluated because the profile lacks data: " + ", ".join(d["unknown"]) + ".")
    failed = [k for k, v in d["mandatory"].items() if v is False]
    if failed:
        parts.append("Does not meet mandatory: " + ", ".join(failed) + ".")
    parts.append("This is a recommendation for human review, not a hiring decision.")
    return " ".join(parts)


# ------------------------------------------------------------------ candidate cache
_cache = {}


def ensure_fresh(c, m, org, force=False):
    """Rebuild the projection only when the organization's search epoch or candidate count changed."""
    emb = ai_provider.embedder()
    epoch = c.execute("SELECT epoch FROM search_epochs WHERE org=?", (org,)).fetchone()
    count = c.execute("SELECT count(*) AS n FROM candidates WHERE org=?", (org,)).fetchone()["n"]
    token = f"{epoch['epoch'] if epoch else ''}:{count}:{candidate_index.INDEX_VERSION}"
    state = c.execute("SELECT token,embedder FROM index_state WHERE org=?", (org,)).fetchone()
    if not force and state and state["token"] == token and state["embedder"] == emb.id:
        return 0
    n = candidate_index.reindex(c, m, org, force=force)
    c.execute("DELETE FROM index_state WHERE org=?", (org,))
    c.execute("INSERT INTO index_state VALUES(?,?,?,?)", (org, token, emb.id, int(time.time())))
    return n


def load_candidates(c, m, org):
    emb = ai_provider.embedder()
    stamp = c.execute("SELECT count(*) AS n,max(updated) AS u FROM cand_index WHERE org=? AND embedder=?", (org, emb.id)).fetchone()
    key = (str(m.db), org, emb.id, stamp["n"], stamp["u"])
    if key in _cache:
        return _cache[key]
    rows = c.execute("SELECT * FROM cand_index WHERE org=? AND embedder=? ORDER BY candidate", (org, emb.id)).fetchall()
    cands = [Cand(r) for r in rows]
    for k in [k for k in _cache if k[:3] == key[:3]]:
        del _cache[k]
    _cache[key] = cands
    return cands


def semantic_map(c, org, ctx_skills, cands, emb):
    """Job skill -> {candidate skill: cosine}, only with a true semantic embedder. Vocabulary vectors are cached in the DB."""
    if not emb.id.startswith("minilm"):
        return {}
    vocab = sorted({s for cd in cands for s in cd.skills + cd.secondary})
    vocab_set = set(vocab)
    have = {r["skill"]: ai_provider.unpack(r["vec"]) for r in c.execute("SELECT skill,vec FROM skill_vocab WHERE embedder=?", (emb.id,)).fetchall()}
    missing = [s for s in vocab if s not in have]
    for i in range(0, len(missing), 128):
        chunk = missing[i:i + 128]
        for s, v in zip(chunk, emb.embed(chunk)):
            blob = ai_provider.pack(v)
            c.execute("INSERT INTO skill_vocab VALUES(?,?,?) ON CONFLICT DO NOTHING", (emb.id, s, blob))
            have[s] = ai_provider.unpack(blob)
    out = {}
    if ctx_skills:
        for js, jv in zip(ctx_skills, emb.embed(list(ctx_skills))):
            sims = {}
            for s, v in have.items():
                if s in vocab_set and s != js:
                    sim = _cos(jv, v)
                    if sim >= SEMANTIC_MIN:
                        sims[s] = round(sim, 4)
            out[js] = sims
    return out


def _dots(query, vectors):
    """Cosines of one query against many stored vectors; None where a candidate has no vector."""
    try:
        import numpy as np

        have = [i for i, v in enumerate(vectors) if v is not None]
        out = [None] * len(vectors)
        if have:
            sims = np.asarray([vectors[i] for i in have], dtype="float32") @ np.asarray(query, dtype="float32")
            for i, x in zip(have, sims.tolist()):
                out[i] = x
        return out
    except ImportError:
        q = list(query)
        return [None if v is None or len(v) != len(q) else sum(map(mul, v, q)) for v in vectors]


def rank(ctx, cands, min_score=0.0, mandatory_only=False, keep=None):
    """Rank every candidate with the fast path, then build full explanations only for the rows that are kept."""
    tsims, xsims = _dots(ctx.title_vec, [cd.tvec for cd in cands]), _dots(ctx.text_vec, [cd.xvec for cd in cands])
    scored = []
    for i, cd in enumerate(cands):
        total, ok, _ = score_candidate(ctx, cd, tsims[i], xsims[i], detail=False)
        scored.append((total, ok, cd.id, i))
    scored.sort(key=lambda x: (-x[0], x[2]))
    passed = [x for x in scored if x[0] >= min_score and (x[1] or not mandatory_only)]
    out = []
    for total, ok, cid, i in (passed if keep is None else passed[:keep]):
        t2, ok2, detail = score_candidate(ctx, cands[i], tsims[i], xsims[i], detail=True)
        if (t2, ok2) != (total, ok):
            raise RuntimeError("scoring paths diverged")
        out.append((total, ok, cid, detail))
    return out, len(scored), len(passed)


# ------------------------------------------------------------------ API
class MatchRequest(BaseModel):
    top: int = Field(10, ge=1, le=1000)
    min_score: float = Field(0, ge=0, le=100)
    mandatory_only: bool = False
    refresh: bool = False
    weights: dict[str, float] | None = None


class WeightsUpdate(BaseModel):
    weights: dict[str, float]


def get_weights(c, org):
    row = c.execute("SELECT weights FROM match_weights WHERE org=?", (org,)).fetchone()
    return normalize_weights(json.loads(row["weights"])) if row else normalize_weights(DEFAULT_WEIGHTS)


def present(c, run, rows):
    ids = [r["candidate"] for r in rows]
    names = {}
    if ids:
        for r in c.execute("SELECT c.id,c.name,c.email,i.title,i.company,i.location,i.exp_years FROM candidates c LEFT JOIN cand_index i ON i.candidate=c.id AND i.org=c.org "
                           "WHERE c.org=? AND c.id IN (" + ",".join("?" for _ in ids) + ")", [run["org"], *ids]).fetchall():
            names[r["id"]] = dict(r)
    out = []
    for r in rows:
        detail = json.loads(r["detail"])
        info = names.get(r["candidate"], {})
        out.append(dict(rank=r["rank"], candidate=r["candidate"], name=info.get("name"), email=info.get("email"), title=info.get("title"),
                        company=info.get("company"), location=info.get("location"), experience=info.get("exp_years"),
                        score=r["score"], mandatory_ok=bool(r["mandatory_ok"]), detail=detail))
    return out


def install(m):
    app = m.app

    @app.get("/v1/ats/weights")
    def weights(request: Request):
        with m.transaction() as c:
            u = reader(m, c, request)
            return dict(weights=get_weights(c, u["org"]), defaults=normalize_weights(DEFAULT_WEIGHTS), labels=LABELS, algo=ALGO)

    @app.put("/v1/ats/weights")
    def set_weights(data: WeightsUpdate, request: Request):
        try:
            clean = normalize_weights(data.weights)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        with m.transaction() as c:
            u = admin(m, c, request)
            c.execute("DELETE FROM match_weights WHERE org=?", (u["org"],))
            c.execute("INSERT INTO match_weights VALUES(?,?,?,?)", (u["org"], json.dumps(clean), m.now(), u["id"]))
            m.audit(c, u, "match.weights.update")
            return dict(weights=clean)

    @app.post("/v1/ats/index/rebuild")
    def rebuild(request: Request):
        with m.transaction() as c:
            u = admin(m, c, request)
            n = ensure_fresh(c, m, u["org"], force=True)
            m.audit(c, u, "match.index.rebuild")
            return dict(rebuilt=n)

    @app.post("/v1/ats/jobs/{key}/match")
    def run(key: str, data: MatchRequest, request: Request):
        started = time.perf_counter()
        with m.transaction() as c:
            u = writer(m, c, request)
            job = jobs_ats.load(m, c, u["org"], key)
            if job["status"] in ("Archived",):
                raise HTTPException(409, "Archived jobs cannot be matched")
            try:
                weights = normalize_weights(data.weights) if data.weights else get_weights(c, u["org"])
            except ValueError as exc:
                raise HTTPException(422, str(exc))
            ensure_fresh(c, m, u["org"], force=data.refresh)
            emb = ai_provider.embedder()
            cands = load_candidates(c, m, u["org"])
            spec = job["spec"]
            needed = list(dict.fromkeys(spec.get("required_skills", []) + spec.get("preferred_skills", [])))
            ctx = JobContext(spec, emb, weights, semantic_map(c, u["org"], needed, cands, emb))
            kept, total, passed = rank(ctx, cands, data.min_score, data.mandatory_only, keep=data.top)
            run_id = m.uid()
            ms = int((time.perf_counter() - started) * 1000)
            c.execute("INSERT INTO match_runs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      (run_id, u["org"], key, job["version"], ALGO, json.dumps(weights), emb.id,
                       json.dumps(dict(top=data.top, min_score=data.min_score, mandatory_only=data.mandatory_only)), total, ms, u["id"], m.now()))
            for i, (score, ok, cid, detail) in enumerate(kept, 1):
                c.execute("INSERT INTO match_results VALUES(?,?,?,?,?,?,?)", (run_id, u["org"], cid, i, score, int(ok), json.dumps(detail)))
            m.audit(c, u, "match.run", key)
            rows = c.execute("SELECT * FROM match_results WHERE run=? ORDER BY rank", (run_id,)).fetchall()
            run_row = dict(org=u["org"])
            results = present(c, run_row, rows)
        return dict(run=run_id, job=key, job_version=job["version"], algo=ALGO, embedder=emb.id, weights=weights,
                    evaluated=total, matching=passed, returned=len(results), ms=ms,
                    semantic=emb.id.startswith("minilm"), results=results)

    @app.get("/v1/ats/jobs/{key}/matches")
    def latest(key: str, request: Request, run: str = "", offset: int = 0, limit: int = 50):
        limit = max(1, min(limit, 200))
        with m.transaction() as c:
            u = reader(m, c, request)
            jobs_ats.load(m, c, u["org"], key)
            row = (c.execute("SELECT * FROM match_runs WHERE org=? AND id=? AND job=?", (u["org"], run, key)).fetchone() if run else
                   c.execute("SELECT * FROM match_runs WHERE org=? AND job=? ORDER BY created DESC,id LIMIT 1", (u["org"], key)).fetchone())
            if not row:
                return dict(run=None, results=[])
            rows = c.execute("SELECT * FROM match_results WHERE run=? ORDER BY rank LIMIT ? OFFSET ?", (row["id"], limit, max(0, offset))).fetchall()
            m.audit(c, u, "match.view", key)
            return dict(run=row["id"], job_version=row["job_version"], algo=row["algo"], embedder=row["embedder"],
                        weights=json.loads(row["weights"]), evaluated=row["candidates"], ms=row["ms"], created=row["created"],
                        results=present(c, dict(org=u["org"]), rows))

    @app.post("/v1/ats/compare")
    def compare(data: dict, request: Request):
        job, ids = data.get("job"), data.get("candidates") or []
        if not isinstance(job, str) or not isinstance(ids, list) or not 2 <= len(ids) <= 5 or not all(isinstance(i, str) for i in ids):
            raise HTTPException(422, "Choose a job and two to five candidates")
        with m.transaction() as c:
            u = reader(m, c, request)
            spec = jobs_ats.load(m, c, u["org"], job)["spec"]
            ensure_fresh(c, m, u["org"])
            emb = ai_provider.embedder()
            cands = {cd.id: cd for cd in load_candidates(c, m, u["org"])}
            if any(i not in cands for i in ids):
                raise HTTPException(404, "Candidate unavailable")
            ctx = JobContext(spec, emb, get_weights(c, u["org"]))
            rows = []
            for i in ids:
                score, ok, detail = score_candidate(ctx, cands[i])
                rows.append(dict(rank=0, candidate=i, score=score, mandatory_ok=int(ok), detail=json.dumps(detail)))
            out = present(c, dict(org=u["org"]), rows)
            out.sort(key=lambda r: (-r["score"], r["candidate"]))
            m.audit(c, u, "match.compare", job)
            return dict(job=job, algo=ALGO, results=out)

    @app.get("/v1/ats/jobs/{key}/matches/export.xlsx")
    def export(key: str, request: Request, run: str = ""):
        from openpyxl import Workbook

        with m.transaction() as c:
            u = writer(m, c, request)
            job = jobs_ats.load(m, c, u["org"], key)
            row = (c.execute("SELECT * FROM match_runs WHERE org=? AND id=? AND job=?", (u["org"], run, key)).fetchone() if run else
                   c.execute("SELECT * FROM match_runs WHERE org=? AND job=? ORDER BY created DESC,id LIMIT 1", (u["org"], key)).fetchone())
            if not row:
                raise HTTPException(404, "No matching run for this job")
            rows = c.execute("SELECT * FROM match_results WHERE run=? ORDER BY rank", (row["id"],)).fetchall()
            results = present(c, dict(org=u["org"]), rows)
            m.audit(c, u, "match.export", key)
        wb = Workbook()
        ws = wb.active
        ws.title = "Matches"
        ws.append(["Rank", "Name", "Email", "Title", "Company", "Location", "Experience (yrs)", "Score", "Meets mandatory", "Matched skills",
                   "Missing required", "Strengths", "Gaps", "Job", "Algorithm", "Run"])

        def safe(v):  # block spreadsheet formula injection
            return "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v

        for r in results:
            d = r["detail"]
            ws.append([safe(x) for x in [r["rank"], r["name"], r["email"], r["title"], r["company"], r["location"], r["experience"], r["score"],
                                         "Yes" if r["mandatory_ok"] else "No", ", ".join(x["skill"] for x in d["matched"]),
                                         ", ".join(d["missing_required"]), "; ".join(d["strengths"]), "; ".join(d["gaps"]),
                                         job["code"] + " " + job["spec"]["title"], row["algo"], row["id"]]])
        buf = io.BytesIO()
        wb.save(buf)
        return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="matches-{job["code"]}.xlsx"'})
