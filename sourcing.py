"""External candidate sourcing through authorized channels only.

No platform is scraped. Each connector reports an honest status:
  * LinkedIn and Naukri expose candidate search only to approved partners / paying recruiter accounts, so TechVault
    generates the search criteria and (for LinkedIn) the official search link for the recruiter to open with their own login.
  * Internshala and Wellfound publish no candidate-search API, so only criteria generation and manual import exist.
  * "licensed_api" is a generic connector for any provider the organization is licensed to query. It is the only connector
    that can return results, and only after an administrator configures and tests it.
Results returned by an API connector are staged server-side with their source URL; the browser can only refer to them by id,
so a profile that the source never returned cannot be saved.
"""

import http.client
import ipaddress
import json
import logging
import re
import socket
import threading
import time
from urllib.parse import quote_plus, urlparse

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

import ai_provider
import ats_norm as norm
import config
import jobs_ats
import matching
from ats_common import admin, dec, enc, reader, writer

log = logging.getLogger("techvault.sourcing")
STATUSES = ["Connected", "Available", "Authentication Required", "Partner Access Required", "Not Supported", "Search Link Available", "Temporarily Unavailable"]
RETENTION_DAYS = 7
PLATFORM_HOSTS = {"linkedin": ("linkedin.com",), "naukri": ("naukri.com",), "internshala": ("internshala.com",), "wellfound": ("wellfound.com", "angel.co")}
CLEAN = re.compile(r"[\x00-\x1f\x7f]")


def clean(value, limit=300):
    return CLEAN.sub(" ", str(value))[:limit].strip() if value is not None else None


def criteria(spec):
    """Search criteria derived from a job spec. Pure text; nothing is sent anywhere."""
    req, pref = spec.get("required_skills") or [], spec.get("preferred_skills") or []
    cities = [c.title() for c in spec.get("preferred_location") or []]
    keywords = " ".join(dict.fromkeys([spec.get("title", "")] + req[:5]))
    boolean = " AND ".join(f'"{s}"' for s in req[:5])
    if pref:
        boolean += (" AND " if boolean else "") + "(" + " OR ".join(f'"{s}"' for s in pref[:4]) + ")"
    if cities:
        boolean += (" AND " if boolean else "") + "(" + " OR ".join(f'"{c}"' for c in cities[:4]) + ")"
    return dict(title=spec.get("title"), keywords=keywords.strip(), boolean=boolean, skills=req[:10], preferred=pref[:10], locations=cities,
                min_experience=spec.get("min_experience"), max_experience=spec.get("max_experience"))


# ------------------------------------------------------------------ connectors
class Platform:
    id = name = ""
    status = "Not Supported"
    detail = ""
    capabilities = ("manual_import",)

    def info(self, cfg):
        return dict(id=self.id, name=self.name, status=self.status, detail=self.detail, capabilities=list(self.capabilities), functional=False)

    def links(self, crit):
        return []

    def search(self, crit, cfg, org):
        raise NotImplementedError


class LinkedIn(Platform):
    id, name = "linkedin", "LinkedIn"
    status = "Partner Access Required"
    detail = ("LinkedIn offers candidate search only to approved Talent Solutions partners and Recruiter licences. "
              "Use the generated search link with your own LinkedIn login, then import profiles you may lawfully record.")
    capabilities = ("search_link", "manual_import")

    def links(self, crit):
        if not crit["keywords"]:
            return []
        q = crit["keywords"] + ((" " + crit["locations"][0]) if crit["locations"] else "")
        return [dict(label="Open LinkedIn people search", url="https://www.linkedin.com/search/results/people/?keywords=" + quote_plus(q), opens_in_new_tab=True)]


class Naukri(Platform):
    id, name = "naukri", "Naukri"
    status = "Partner Access Required"
    detail = ("Naukri Resdex is available to subscribed recruiter accounts and has no public candidate-search API. "
              "Copy the generated keywords into Resdex with your account, then import profiles manually.")
    capabilities = ("query_text", "manual_import")


class Internshala(Platform):
    id, name = "internshala", "Internshala"
    status = "Not Supported"
    detail = "Internshala is a postings marketplace without a public candidate-search API. Manual import of a candidate you were introduced to is supported."


class Wellfound(Platform):
    id, name = "wellfound", "Wellfound"
    status = "Not Supported"
    detail = "Wellfound does not publish a candidate-search API for third-party tools. Manual import is supported."


class LicensedAPI(Platform):
    """Any provider the organization is licensed to query, speaking the JSON contract in docs/EXTERNAL_SOURCING.md."""

    id, name = "licensed_api", "Licensed provider API"
    capabilities = ("api_search", "manual_import")

    def info(self, cfg):
        base = dict(id=self.id, name=self.name, capabilities=list(self.capabilities), functional=False)
        if not cfg or not cfg.get("enabled"):
            return dict(base, status="Available", detail="Not configured. An administrator can connect a provider the organization is licensed to use.")
        if not cfg.get("api_key") or not cfg.get("base_url"):
            return dict(base, status="Authentication Required", detail="Base URL and API key are required.")
        if cfg.get("last_error"):
            return dict(base, status="Temporarily Unavailable", detail=cfg["last_error"])
        if cfg.get("verified"):
            return dict(base, status="Connected", detail=f"Verified {time.strftime('%Y-%m-%d %H:%M', time.gmtime(cfg['verified']))} UTC", functional=True,
                        provider=cfg.get("label"), allow_save=bool(cfg.get("allow_save")))
        return dict(base, status="Authentication Required", detail="Configured but not yet verified. Run the connection test.")


PLATFORMS = {p.id: p for p in (LinkedIn(), Naukri(), Internshala(), Wellfound(), LicensedAPI())}


def safe_url(url):
    """Admin-supplied endpoint must be http(s) and must not reach link-local, multicast or (unless allowed) private/loopback hosts."""
    p = urlparse(url)
    if p.scheme not in ("https", "http") or not p.hostname:
        raise ValueError("Use an http(s) URL")
    if p.scheme == "http" and not config.flag("TV_SOURCING_ALLOW_INSECURE"):
        raise ValueError("Use https")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError:
        raise ValueError("Host cannot be resolved")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            raise ValueError("Address is not allowed")
        if (ip.is_private or ip.is_loopback) and not config.flag("TV_SOURCING_ALLOW_PRIVATE"):
            raise ValueError("Private addresses are disabled (TV_SOURCING_ALLOW_PRIVATE)")
    return p


class RateLimited(Exception):
    pass


_buckets, _bucket_lock = {}, threading.Lock()


def take_token(org, platform, per_minute=10):
    now = time.monotonic()
    with _bucket_lock:
        hits = [t for t in _buckets.get((org, platform), []) if now - t < 60]
        if len(hits) >= per_minute:
            _buckets[(org, platform)] = hits
            raise RateLimited(int(60 - (now - hits[0])) + 1)
        hits.append(now)
        _buckets[(org, platform)] = hits


def call_provider(cfg, path, body, attempts=3, timeout=15):
    """POST JSON with retry/backoff on 429, 5xx and network errors. Returns parsed JSON. Never follows redirects."""
    p = safe_url(cfg["base_url"])
    last = "unknown error"
    for attempt in range(attempts):
        conn = (http.client.HTTPSConnection if p.scheme == "https" else http.client.HTTPConnection)(p.hostname, p.port, timeout=timeout)
        try:
            conn.request("POST", p.path.rstrip("/") + path, json.dumps(body),
                         {"Content-Type": "application/json", "Authorization": "Bearer " + cfg["api_key"], "Accept": "application/json"})
            res = conn.getresponse()
            raw = res.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError("Provider response too large")
            if res.status == 200:
                return json.loads(raw)
            if res.status in (401, 403):
                raise PermissionError(f"Provider rejected the credentials ({res.status})")
            last = f"provider returned {res.status}"
            if res.status == 429 or res.status >= 500:
                delay = min(float(res.getheader("Retry-After") or 0) or 0.4 * 2 ** attempt, 5)
                time.sleep(delay)
                continue
            raise ValueError(last)
        except (OSError, http.client.HTTPException) as exc:
            last = type(exc).__name__
            time.sleep(0.4 * 2 ** attempt)
        finally:
            conn.close()
    raise ConnectionError(last)


def normalize(item):
    """Map one provider record to the fields TechVault stores. Records without a verifiable source URL are rejected."""
    if not isinstance(item, dict):
        return None
    url = clean(item.get("profile_url"), 500)
    u = urlparse(url or "")
    if u.scheme not in ("http", "https") or not u.hostname:
        return None
    skills = norm.split_skills([clean(s, 60) for s in (item.get("skills") or [])[:50] if isinstance(s, str)])
    exp = norm.years(item.get("experience_years"))
    contact = item.get("contact") if isinstance(item.get("contact"), dict) else {}
    return dict(external_id=clean(item.get("id"), 120), name=clean(item.get("name"), 120), headline=clean(item.get("headline"), 200),
                skills=skills, location=clean(item.get("location"), 120), experience=exp, profile_url=url,
                email=clean(contact.get("email"), 200) if contact.get("email") else None,
                phone=clean(contact.get("phone"), 40) if contact.get("phone") else None)


def external_cand(ctx, profile):
    emb = ctx.embedder
    title = profile.get("headline") or ""
    tv, xv = emb.embed([title, " ".join(filter(None, [title, " ".join(profile["skills"][:30])]))])
    row = dict(candidate="ext", title=title or None, company=None, location=profile.get("location"), exp_years=profile.get("experience"),
               relevant_years=None, degree_level=None, degree=None, notice_days=None, skills=json.dumps(profile["skills"]), secondary="[]",
               titles=json.dumps([title] if title else []), certs="[]", title_vec=ai_provider.pack(tv) if title else None,
               text_vec=ai_provider.pack(xv) if (title or profile["skills"]) else None)
    return matching.Cand(row)


def score_external(c, m, org, job_spec, profiles):
    emb = ai_provider.embedder()
    ctx = matching.JobContext(job_spec, emb, matching.get_weights(c, org))
    out = []
    for p in profiles:
        score, ok, detail = matching.score_candidate(ctx, external_cand(ctx, p))
        out.append((score, ok, detail))
    return out


# ------------------------------------------------------------------ API
class PlatformConfig(BaseModel):
    enabled: bool = False
    label: str = Field("", max_length=60)
    base_url: str = Field("", max_length=300)
    api_key: str | None = Field(None, max_length=400)  # omit to keep the stored key
    allow_save: bool = False


class SearchRequest(BaseModel):
    limit: int = Field(25, ge=1, le=100)
    platforms: list[str] | None = None


class ManualProfile(BaseModel):
    job: str | None = None
    platform: str = Field(max_length=40)
    profile_url: str = Field(max_length=500)
    name: str = Field(min_length=2, max_length=120)
    headline: str = Field("", max_length=200)
    skills: list[str] = Field(default_factory=list, max_length=50)
    location: str = Field("", max_length=120)
    experience_years: float | None = Field(None, ge=0, le=60)
    email: str | None = Field(None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    phone: str | None = Field(None, max_length=40)
    basis: str = Field(min_length=10, max_length=500)


def install(m):
    app = m.app

    def load_cfg(c, org, platform):
        row = c.execute("SELECT * FROM ext_sources WHERE org=? AND platform=?", (org, platform)).fetchone()
        if not row:
            return None
        cfg = dec(m, row["config"]) or {}
        cfg["enabled"] = bool(row["enabled"])
        return cfg

    def save_cfg(c, org, platform, cfg):
        enabled = int(bool(cfg.get("enabled")))
        c.execute("DELETE FROM ext_sources WHERE org=? AND platform=?", (org, platform))
        c.execute("INSERT INTO ext_sources VALUES(?,?,?,?,?)", (org, platform, enabled, enc(m, cfg), m.now()))

    def event(c, org, platform, kind, ok, detail=""):
        c.execute("INSERT INTO integration_events VALUES(?,?,?,?,?,?,?)", (m.uid(), org, platform, kind, int(ok), clean(detail, 300), m.now()))

    def purge(c, org):
        cutoff = m.now() - RETENTION_DAYS * 86400
        c.execute("DELETE FROM ext_candidates WHERE org=? AND origin='api' AND imported_candidate IS NULL AND created<?", (org, cutoff))

    @app.get("/v1/ats/sourcing/platforms")
    def platforms(request: Request):
        with m.transaction() as c:
            u = reader(m, c, request)
            out = [p.info(load_cfg(c, u["org"], p.id)) for p in PLATFORMS.values()]
            return dict(platforms=out, statuses=STATUSES)

    @app.put("/v1/ats/sourcing/platforms/{pid}")
    def configure(pid: str, data: PlatformConfig, request: Request):
        if pid != "licensed_api":
            raise HTTPException(422, "Only the licensed provider connector is configurable. Other platforms have no API TechVault may call.")
        if data.base_url:
            try:
                safe_url(data.base_url)
            except ValueError as exc:
                raise HTTPException(422, str(exc))
        with m.transaction() as c:
            u = admin(m, c, request)
            old = load_cfg(c, u["org"], pid) or {}
            cfg = dict(label=data.label, base_url=data.base_url, allow_save=data.allow_save, enabled=data.enabled,
                       api_key=data.api_key if data.api_key else old.get("api_key"))
            if (old.get("base_url"), old.get("api_key")) == (cfg["base_url"], cfg["api_key"]):
                cfg["verified"] = old.get("verified")
            save_cfg(c, u["org"], pid, cfg)
            m.audit(c, u, "sourcing.configure." + pid)  # secrets are never logged
            return PLATFORMS[pid].info(cfg)

    @app.post("/v1/ats/sourcing/platforms/{pid}/test")
    def test(pid: str, request: Request):
        if pid != "licensed_api":
            raise HTTPException(422, "Nothing to test for this platform")
        with m.transaction() as c:
            u = admin(m, c, request)
            cfg = load_cfg(c, u["org"], pid)
            if not cfg or not cfg.get("base_url") or not cfg.get("api_key"):
                raise HTTPException(422, "Configure the base URL and API key first")
            try:
                call_provider(cfg, "/search", dict(keywords="connection test", limit=1), attempts=2, timeout=10)
                cfg.update(verified=m.now(), last_error=None)
                event(c, u["org"], pid, "test", True)
            except Exception as exc:  # noqa: BLE001
                cfg.update(verified=None, last_error="Connection test failed: " + clean(str(exc), 120))
                event(c, u["org"], pid, "test", False, str(exc))
            save_cfg(c, u["org"], pid, cfg)
            m.audit(c, u, "sourcing.test." + pid)
            return PLATFORMS[pid].info(cfg)

    @app.post("/v1/ats/jobs/{job}/external/search")
    def search(job: str, data: SearchRequest, request: Request):
        with m.transaction() as c:
            u = writer(m, c, request)
            org = u["org"]
            spec = jobs_ats.load(m, c, org, job)["spec"]
            crit = criteria(spec)
            purge(c, org)
            wanted = data.platforms or list(PLATFORMS)
            listing, found, errors = [], [], []
            for pid in wanted:
                platform = PLATFORMS.get(pid)
                if not platform:
                    continue
                cfg = load_cfg(c, org, pid)
                info = platform.info(cfg)
                info["links"] = platform.links(crit)
                listing.append(info)
                if not info["functional"]:
                    continue
                try:
                    take_token(org, pid)
                    reply = call_provider(cfg, "/search", dict(keywords=crit["keywords"], boolean=crit["boolean"], skills=crit["skills"],
                                                               locations=crit["locations"], min_experience=crit["min_experience"],
                                                               max_experience=crit["max_experience"], limit=data.limit))
                    profiles, dropped = [], 0
                    for item in (reply.get("results") or [])[:data.limit]:
                        n = normalize(item)
                        if n:
                            profiles.append(n)
                        else:
                            dropped += 1
                    scored = score_external(c, m, org, spec, profiles)
                    for p, (score, ok, detail) in sorted(zip(profiles, scored), key=lambda t: (-t[1][0], t[0]["profile_url"])):
                        known = c.execute("SELECT id,imported_candidate FROM ext_candidates WHERE org=? AND profile_url=?", (org, p["profile_url"])).fetchone()
                        if known and known["imported_candidate"]:  # already saved earlier: show it, flagged, without re-staging
                            found.append(dict(id=known["id"], source=pid, source_name=platform.name, score=score, detail=detail, already_saved=True,
                                              candidate=known["imported_candidate"], **public(p, False)))
                            continue
                        c.execute("DELETE FROM ext_candidates WHERE org=? AND profile_url=?", (org, p["profile_url"]))
                        rid = m.uid()
                        c.execute("INSERT INTO ext_candidates VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                  (rid, org, job, pid, p["profile_url"], "api", enc(m, p), score, json.dumps(detail), "provider API", None, u["id"], m.now()))
                        found.append(dict(id=rid, source=pid, source_name=platform.name, score=score, detail=detail, already_saved=False,
                                          **public(p, bool(info.get("allow_save")))))
                    event(c, org, pid, "search", True, f"{len(profiles)} results, {dropped} rejected without a source URL")
                    if dropped:
                        errors.append(dict(platform=pid, message=f"{dropped} result(s) were ignored because they had no verifiable profile URL"))
                except RateLimited as exc:
                    errors.append(dict(platform=pid, message=f"Rate limit reached. Try again in {exc.args[0]} seconds."))
                except PermissionError as exc:
                    cfg.update(verified=None, last_error=str(exc)[:120])
                    save_cfg(c, org, pid, cfg)
                    errors.append(dict(platform=pid, message=str(exc)))
                    event(c, org, pid, "search", False, str(exc))
                except Exception as exc:  # noqa: BLE001
                    errors.append(dict(platform=pid, message="Provider unavailable: " + clean(str(exc), 100)))
                    event(c, org, pid, "search", False, str(exc))
            m.audit(c, u, "sourcing.search", job)
            found.sort(key=lambda r: (-r["score"], r["profile_url"]))
            return dict(criteria=crit, platforms=listing, results=found, errors=errors, origin="external")

    def public(p, can_save):
        return dict(name=p["name"], headline=p["headline"], skills=p["skills"], location=p["location"], experience=p["experience"],
                    profile_url=p["profile_url"], contact=dict(email=p["email"], phone=p["phone"]) if (p["email"] or p["phone"]) else None,
                    can_save=can_save and bool(p["name"]))

    @app.post("/v1/ats/external/import", status_code=201)
    def manual_import(data: ManualProfile, request: Request):
        host = urlparse(data.profile_url)
        if host.scheme != "https" or not host.hostname:
            raise HTTPException(422, "Enter the https profile URL you took this information from")
        allowed = PLATFORM_HOSTS.get(data.platform)
        if allowed and not any(host.hostname == h or host.hostname.endswith("." + h) for h in allowed):
            raise HTTPException(422, f"The URL must belong to {data.platform}")
        if not allowed and data.platform not in ("other", "referral", "licensed_api"):
            raise HTTPException(422, "Choose linkedin, naukri, internshala, wellfound, referral or other")
        profile = dict(external_id=None, name=clean(data.name, 120), headline=clean(data.headline, 200), skills=norm.split_skills(data.skills),
                       location=clean(data.location, 120), experience=data.experience_years, profile_url=data.profile_url,
                       email=data.email, phone=clean(data.phone, 40) if data.phone else None)
        with m.transaction() as c:
            u = writer(m, c, request)
            org = u["org"]
            score, detail = None, None
            if data.job:
                spec = jobs_ats.load(m, c, org, data.job)["spec"]
                (score, _, detail), = score_external(c, m, org, spec, [profile])
            if c.execute("SELECT 1 FROM ext_candidates WHERE org=? AND profile_url=?", (org, data.profile_url)).fetchone():
                raise HTTPException(409, "This profile was already recorded")
            rid = m.uid()
            c.execute("INSERT INTO ext_candidates VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (rid, org, data.job, data.platform, data.profile_url, "manual", enc(m, profile), score, json.dumps(detail) if detail else None,
                       clean(data.basis, 500), None, u["id"], m.now()))
            m.audit(c, u, "external.import", rid)
            return dict(id=rid, score=score)

    @app.get("/v1/ats/jobs/{job}/external")
    def staged(job: str, request: Request):
        with m.transaction() as c:
            u = reader(m, c, request)
            jobs_ats.load(m, c, u["org"], job)
            out = []
            for r in c.execute("SELECT * FROM ext_candidates WHERE org=? AND job=? ORDER BY score DESC,profile_url LIMIT 200", (u["org"], job)).fetchall():
                p = dec(m, r["details"])
                out.append(dict(id=r["id"], source=r["platform"], origin=r["origin"], score=r["score"], detail=json.loads(r["breakdown"]) if r["breakdown"] else None,
                                imported_candidate=r["imported_candidate"], created=r["created"], **public(p, r["origin"] == "manual")))
            return dict(origin="external", results=out)

    @app.post("/v1/ats/external/{rid}/save")
    def save(rid: str, request: Request):
        with m.transaction() as c:
            u = writer(m, c, request)
            org = u["org"]
            r = c.execute("SELECT * FROM ext_candidates WHERE org=? AND id=?", (org, rid)).fetchone()
            if not r:
                raise HTTPException(404, "External profile unavailable")
            if r["imported_candidate"]:
                raise HTTPException(409, "Already saved as an internal candidate")
            if r["origin"] == "api":
                cfg = load_cfg(c, org, r["platform"]) or {}
                if not cfg.get("allow_save"):
                    raise HTTPException(403, "Saving this provider's profiles is not enabled for your licence")
            p = dec(m, r["details"])
            if not p.get("name"):
                raise HTTPException(422, "The source did not provide a name, so this profile cannot be saved")
            if p.get("email") and c.execute("SELECT 1 FROM candidates WHERE org=? AND email=?", (org, p["email"].lower())).fetchone():
                raise HTTPException(409, "A candidate with this email already exists")
            key = m.uid()
            c.execute("INSERT INTO candidates VALUES(?,?,?,?,?,?,?)", (key, org, p["name"], (p.get("email") or "").lower() or None, "External: " + r["platform"], u["id"], m.now()))
            corrections = {k: v for k, v in dict(title=p.get("headline"), location=p.get("location"), primary_skills=", ".join(p["skills"]) or None,
                                                 total_experience=f"{p['experience']:g} years" if p.get("experience") is not None else None,
                                                 phone=p.get("phone"), source="External: " + r["platform"] + " " + r["profile_url"][:200]).items() if v}
            details = dict(corrections=corrections, tags="external-import", consent="Unknown", external=dict(url=r["profile_url"], platform=r["platform"], basis=r["basis"]))
            c.execute("INSERT INTO profiles VALUES(?,?,?,1,?)", (key, org, "New", m.vault().encrypt(json.dumps(details).encode())))
            m.timeline(c, u, key, "profile.update.External import", f"Imported from {r['platform']}: {r['profile_url']}")
            c.execute("UPDATE ext_candidates SET imported_candidate=? WHERE id=?", (key, rid))
            m.audit(c, u, "external.save", key)
            return dict(candidate=key)

    @app.delete("/v1/ats/external/{rid}")
    def forget(rid: str, request: Request):
        with m.transaction() as c:
            u = writer(m, c, request)
            if not c.execute("DELETE FROM ext_candidates WHERE org=? AND id=? AND imported_candidate IS NULL", (u["org"], rid)).rowcount:
                raise HTTPException(404, "External profile unavailable or already saved")
            m.audit(c, u, "external.delete", rid)
            return dict(deleted=True)
