# TechVault architecture (ATS extension)

TechVault stays a single FastAPI application with a vanilla-JS single-page UI. The ATS features are **additive modules** installed
through the existing `install(m)` pattern (`ats.install` is called from `main.py`); nothing was replaced and no service was added
beyond optional ones (Ollama, ClamAV, PostgreSQL) that already fit the deployment.

```
Browser (app.js + ats.js, theme.css)  ──HTTPS──▶  FastAPI main.py ─ install ▶ ats.py
                                                     ├ health.py        /health /ready /v1/system/status /v1/ats/session
                                                     ├ jobs_ats.py      job requirements, JD parsing (rules + optional LLM), versions
                                                     ├ matching.py      hybrid explainable ranking, weights, compare, export
                                                     ├ pipeline.py      stages, shortlist, notes, activity, ATS candidate listing
                                                     ├ dashboard.py     recruitment metrics
                                                     ├ excel_master.py  master workbook sync (append-only, versioned)
                                                     └ sourcing.py      connectors, search links, manual import, staging
 storage.py ─ SQLite (pilot) | PostgreSQL (RLS per org)   ◀── numbered migrations 001…014
 worker.py ─ queue → intake.py (isolated subprocess: scan, unpack, text/OCR, extract) → review → approve
 ai_provider.py ─ Ollama (Qwen) · HashEmbedder · MiniLM (via rag/) ; ocr.py ─ Tesseract CLI ; config.py ─ env
```

## Data model (migrations 013 + 014)

`candidates`/`profiles` remain the system of record (name/email in `candidates`; profile JSON Fernet-encrypted).
013 adds a **projection** for fast search: `cand_index` (title, company, location, experience, education level, notice, availability,
encrypted free text, `phone_key` = HMAC for exact phone search), `cand_skill`, `cand_edu`, `cand_job`, `cand_project`, `cand_cert`,
and `index_state` (embedder id + epoch token). The projection is **derived and rebuildable**; it is refreshed only when the
`search_epochs` token changes. 014 adds jobs (`job_specs`, `job_versions`), matching (`match_weights`, `match_runs`, `match_results`),
pipeline (`pipeline_config`, `job_pipeline`, `pipeline_events`, `cand_notes`), Excel (`xl_master`, `xl_versions`, `xl_sync`) and sourcing
(`ext_sources`, `ext_candidates`, `integration_events`). Every new table carries `org`; PostgreSQL gets row-level security policies.

## Matching (`match-1.0`)

Score = Σ weight × category score, categories skills / experience / role / education / projects / certifications (+ optional location, availability).
Defaults 35/25/15/10/10/5, admin-configurable, always normalised to 100. **Unknown ≠ mismatch**: a category with no data is excluded and the
remaining weights are re-normalised, then scaled by a coverage factor `0.9 + 0.1·coverage` so a sparse profile cannot outrank an evidenced one.
Skills use exact canonical matches, related-skill families (partial credit, e.g. MySQL↔PostgreSQL) and — only when MiniLM is active — semantic
similarity ≥ 0.82. Deterministic (no randomness, stable tie-break), so a run is reproducible. Two-phase: a fast numeric pass over all candidates, then full
explanations for the kept top-K. Every result stores run id, algorithm, embedder id, weights and a human-readable explanation.

## Excel master workbook

Append-only: existing rows are never edited or removed. Process lock + OS file lock, write to temp file then atomic `os.replace`,
snapshot to version history after every change (50 kept), dedupe by candidate id / email / phone, formula-injection safe (`=…` stored as text),
xls→xlsx conversion on upload, macro/zip-bomb rejection, per-column mapping editable by admin.

## Security

Existing controls are untouched (OTP login, scrypt, DB sessions, SameSite=Strict cookies, `X-TechVault` CSRF header, signed audit ledger, Fernet field
encryption, virus scan, isolated worker). New: role helpers (`reader` Admin/Recruiter/Management, `writer` Admin/Recruiter, `admin`), org scoping on every query,
SSRF-safe provider client, logs carry no request bodies, queries or résumé text, `TrustedHost` list from `TV_TRUSTED_HOSTS`.

## Known boundaries

* PostgreSQL `pgvector` candidate prefilter is **not** implemented; matching scans the in-process projection (10 k profiles ≈ 1.5–2 s on the dev laptop).
* Migrations 013/014, RLS and the ATS test-suite were run on SQLite and on a scratch PostgreSQL 16 (see TECHVAULT_FINAL_IMPLEMENTATION_REPORT.md §1b). Concurrent index rebuilds are serialized per organization with an advisory lock on PostgreSQL.
