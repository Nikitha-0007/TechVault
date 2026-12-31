# EXISTING_PROJECT_AUDIT.md

Audit date: 2026-12-30. Scope: `d:\TechVault` (read-only inspection; no source file was modified).
Evidence: code reading, `docs/*`, and one baseline run of the existing unit tests.

## 0. Headline findings

1. **This is not a generic "website" to extend.** TechVault is already a security-focused, local-first recruiting platform (FastAPI + SQLite/PostgreSQL, vanilla-JS SPA, local Qwen via Ollama, MiniLM embeddings, pgvector RAG). Roughly 40-50% of the requested scope already exists in some form. The plan must be **extend, not rebuild**.
2. **There are two codebases glued together:** the original app (`main.py`, `workspace.py`, `intake.py`, `app.js`, SQLite-first with PG support) and the newer `rag/` package (PostgreSQL-only, pgvector, React "Bank" UI) which mounts onto the same `main.app`.
3. **Biggest gaps vs. your brief:** no job-requirement/JD-parsing module, no weighted explainable matching engine, no external sourcing, no master-Excel *append* sync (existing Excel code is a conservative, copy-only "Leads" updater that never adds rows), no OCR, no `.rtf`, no API versioned docs endpoint (docs/openapi are disabled in-app).
4. **Baseline test status: 84 tests, 1 failure, 4 skipped** (`test_release.test_profile_audit`: expected 17 events, got 31). Must be understood before changing anything near profile events.
5. **Live data caution:** `D:\TechVault-Data` holds a real PostgreSQL cluster and DPAPI-sealed keys with ~2,500 imported real resumes (per `rag/BANK_PROGRESS.md`). All development must use a separate synthetic database; I will never point tests at that data.
6. **I could not find your master Excel workbook.** The only .xlsx found is `D:\Office - intern\Resume_Bank_4_Month_Plan_2_Developers.xlsx`, which looks like a project plan, not a candidate sheet. The README references a confirmed "Leads" tracker (name in C, mobile in D, email in E) that is not in the repo. **I need the real workbook path before Stage 5.**

## 1. Current technology stack

| Layer | Technology | Notes |
|---|---|---|
| Language/runtime | Python 3.11.2 (system), venvs under `.local/release-env`, `.local/rag-env` | No `.venv` at root; README expects one |
| Web/API | FastAPI 0.136.3, Pydantic 2.13.4, Uvicorn 0.49.0 | Docs/OpenAPI/Redoc disabled; static `docs/openapi.json` exported separately |
| Primary DB | SQLite (WAL, FTS5, generated columns) for local pilot; PostgreSQL 16 for Compose and the live laptop cluster (loopback :55462) | `storage.py` wraps both behind one `connect()` with `?`→`%s` translation |
| Vector/RAG | PostgreSQL + pgvector (384-dim, HNSW) | `rag/schema.sql`, RLS policies per role |
| Embeddings | `all-MiniLM-L6-v2`, ONNX, checksum-pinned, in `.local/rag-minilm` | 384-dim, CPU, English-centric |
| LLM | Ollama + `qwen2.5:1.5b` (resume parsing in `resume6.py`; answers in `rag/answer.py`) | Model name hard-coded in two places |
| ML (classical) | Hand-exported multinomial logistic regression (`extractor.json`, `local_model.py`) + rule/layout rankers (`profile_rank.py`) | |
| Documents | `pypdf`, `defusedxml` (DOCX via ZIP/XML), `olefile` (legacy DOC/XLS), `xlrd`, `openpyxl` | No OCR, no RTF, PyMuPDF/Tika not used |
| Frontend | Vanilla JS SPA (`app.js`, 1,117 lines), `theme.css`, static HTML shells; `rag/ui` React + esbuild bundle for Bank/Names pages | Two UI technologies |
| Security tooling | ClamAV (clamd) or Windows Defender scan before parse; Fernet field encryption; signed audit ledger | |
| Storage | Encrypted blobs in DB (`uploads.payload`), optional S3 archive (`boto3`), S3 presigned quarantine upload (`transfers.py`) | No plain file store |
| Deploy | `Dockerfile` (python:3.11-slim, non-root), `compose.yaml` (db, scanner, migrate, api, worker; read-only FS, cap_drop ALL) | Ollama/pgvector/RAG not in Compose |
| CI | GitHub Actions: node --check, acceptance reconcile, unittest, ruff, PG16 tests | |
| Tests | 84 unittest tests plus ~30 `check_*.py` scripts (browser, load, TLS, scanner, PG) | |

Dependencies are pinned, `pip check` is clean. Several are behind latest (e.g. FastAPI 0.136→0.170, cryptography 48→51, uvicorn 0.49→0.58); none was assessed as vulnerable, but an `pip-audit` run is not yet done.

## 2. Existing modules and responsibilities

| Module | Responsibility | Reuse verdict |
|---|---|---|
| `main.py` (1,346 lines) | App, middleware, auth, sessions, candidates CRUD, uploads queue, review/approve, profile edit, documents, taxonomy, weights | **Keep.** Candidate for later split into routers |
| `access.py`, `transfers.py`, `workspace.py` | Teams/vendors/bench, S3 upload tickets, discovery/export/tracker workspace; `install(m)` pattern attaches routes | Keep; follow the same `install` pattern for new modules |
| `intake.py`, `resume_text.py`, `legacy.py`, `sections.py` | Bounded ZIP/PDF/DOCX/DOC/TXT intake, scanner call, text extraction, section split | **Extend** (add RTF, OCR) |
| `resume6.py`, `local_model.py`, `profile_rank.py`, `auto_profile.py`, `attributes.py` | Structured extraction (LLM + rules + layout rankers), provenance offsets, field schema | **Core of Stage 4.** Schema is narrower than your list in places (no GitHub/portfolio? has linkedin/github/portfolio; has no secondary skills/per-category tech split beyond taxonomy) |
| `intelligence.py`, `discovery.py`, `search_index.py` | Skill stacks/aliases, Boolean search with filters, FTS5 index, duplicate suggestions | Keep; basis for candidate search |
| `tracker.py`, `leads_copy.py`, `leads_match.py`, `preserve.py` | Read/inspect Excel, copy-only sync, 26-column details export | **Partial** for Stage 5 (see gap) |
| `worker.py` | Queue worker (isolated subprocess parse), retries | Keep; this is already the background queue |
| `audit_retention.py`, `archive_store.py`, `antivirus.py` | Signed/encrypted audit, Object-Lock retention, scanners | Keep |
| `rag/*` | Ingest PDFs to chunks+embeddings, hybrid retrieval, Qwen answers with citations, JD coverage, identity/name review, bank DB view | Keep; reuse embeddings for matching |
| `deploy_roles.py`, `api_role.sql` | DB least-privilege roles | Keep |

## 3. Authentication and authorization (existing, to be extended)

- Email + password (scrypt, n=2^15, r=8, p=3) + **one-time code** (TOTP via `pyotp`; in local mode the code is printed to the terminal, in HTTPS mode sent by SMTP). Lockout counter, login/forgot/activate rate limiting (DB `throttle`).
- Sessions: random token, HttpOnly + SameSite=Strict cookie, DB-backed, refresh/renewal tokens, "logout everywhere".
- Invite, forgot-password and activation flows exist (`/v1/invite`, `/v1/forgot`, `/v1/activate`).
- CSRF: all POSTs require `x-techvault: 1` header + SameSite=Strict.
- Roles: **Admin, Recruiter, Management (read), Bench (read), Vendor** with per-org grants (`grants_local`) and a 48-operation permission test matrix. Org-level tenancy on every table.
- Brief's roles map as: Admin→Admin, HR/Recruiter→Recruiter, Viewer→Management/Bench. **No new role system is needed.**

Limitations: local-mode login code printed to terminal is not a real second factor (documented by the project itself); TrustedHost is hard-coded to `127.0.0.1` (must be configurable for deployment).

## 4. Database and storage

- Schema is 12 numbered SQL migrations run by `storage.migrate` (`schema_history` table) — real migration system, but raw SQL, dual-dialect hand-maintained, no ORM.
- Tables: users, sessions, factors, candidates, uploads, profiles (encrypted JSON blob), resume_links, profile_events, audit + audit_signatures, jobs (id/title/state only), application_stages, bench_links, candidate_controls, taxonomy, scoring, books (workbook sync records), vendor/team tables, throttle, archives, rag.* (documents, chunks, candidate_access, query_embeddings).
- **Candidate PII (profile details, resume bytes) is Fernet-encrypted inside BLOB columns.** Good for privacy; cost: no SQL-level filtering on those fields (explains the in-process evaluation and FTS5 workaround) and a lost `TECHVAULT_KEY` means unrecoverable data.
- Original resumes are kept as encrypted blobs with SHA-256 fingerprint, versioned links, optional S3 archive.

## 5. External/API integrations

Present: ClamAV, Windows Defender, SMTP (OTP), S3 (optional), Ollama (loopback). **None** for LinkedIn/Naukri/Internshala/Wellfound or any job board (`grep` finds only skill-keyword mentions). No cloud LLM dependency (matches your preference).

## 6. UI/UX

Vanilla JS SPA with a coherent design (`theme.css`), screens for sign-in, overview, upload queue/review, discovery (search + filters), candidate profile, operations (Excel), help, plus the React Bank/Names pages. Mobile (375 px) and Edge-driven browser checks exist. `app.js` uses no `innerHTML` (0 occurrences), a good XSS posture. **Design language must be preserved** for all new pages.

## 7. Requirement coverage matrix

| Your requirement | State |
|---|---|
| PDF/DOCX/DOC/TXT upload, validation, dedupe, bulk (ZIP), status, retry | **Done** (SHA-256 dedupe, ZIP bomb limits, scanner) |
| RTF, image/scanned OCR | **Missing** (scanned PDFs fail with "needs OCR") |
| Drag-drop UI, progress bar | **Verify in UI** (not yet confirmed) |
| LLM structured extraction, nulls not fabricated, provenance offsets, manual edit | **Done/largely** (resume6 + grounded checks; edits with revisions) |
| Extraction confidence score | **Partial** (ranker probabilities exist; no unified per-field confidence in schema) |
| ≥95% accuracy on critical fields | **Unproven.** Docs state no independently labelled corpus; self-reported agreement ~97-99% for email/phone only on explicit-label subsets; name/company ~90% |
| Excel: configurable mapping, append rows, backups, locking, `.xls` | **Mostly missing.** Existing: copy-only fill of blank cells, 26-col export, Leads-layout mode, history of copies. It deliberately **never adds rows** and never overwrites the original. Needs a new append-sync service |
| DB as source of truth + Excel as export | **Matches existing architecture** |
| Dashboard, candidate table, filters, shortlist/stage, notes, history | **Largely done**; need to check against the exact filter list |
| Job requirements + JD parsing | **Mostly missing** (`jobs` table is a stub; RAG has JD "coverage" scoring by terms) |
| Weighted hybrid match score, explainability, configurable weights, comparison view | **Missing** (existing `scoring` weights are a resume *quality* score, not job fit) |
| External sourcing | **Missing** |
| Local LLM/embeddings, health checks, fallback | **Partial** (Ollama+MiniLM work; model names hard-coded; no health endpoint or provider abstraction) |
| Roles/auth/reset | **Done** |
| Modular architecture, API versioning, structured logging, health checks | **Partial** (`/v1` prefix yes; no `/health`; logging minimal; `main.py` is monolithic) |
| Audit log, retention, deletion | **Done/partial** (signed audit; deletion is explicitly "not a complete erasure workflow"; DPDP policy not documented) |
| Docker/Compose/`.env.example`/docs | **Partial** (no `.env.example`; Compose omits Ollama and RAG; docs exist but are scattered) |

## 8. Technical debt and security issues

Security (none critical found by inspection; no scan tool run yet):
1. `TrustedHostMiddleware` fixed to `127.0.0.1` and CSP `style-src 'unsafe-inline'`.
2. Local OTP delivered to the terminal; documented as non-independent.
3. PII-bearing artifacts committed locally: `TechVault-*.zip` (up to 39 MB), `.local/`, `__pycache__`. `.gitignore` covers `.local/` and `*.db*` but **not `*.zip`**, and the folder is not yet a git repository. Must audit those zips for real data before any `git init`/push.
4. Rate limiting only on auth endpoints; no global/API throttling for search, upload or new endpoints.
5. Dependencies several majors behind (cryptography 48 vs 51); no `pip-audit` in CI.
6. Deletion is not full erasure (audit copies, backups, workbook copies remain), which conflicts with DPDP right-to-erasure expectations unless a retention/erasure policy is formalised.

Technical debt:
- 12 un-namespaced `.sql` files, ~35 `check_*.py` and one-off scripts (`pilot6.py`, `recheck6.py`, `resume6-unverified-draft.py`) in the project root alongside production code.
- `.local/` contains 26k files (venvs, node_modules, many `before-*` snapshots) that obscure the real tree.
- Dual DB dialect via string replacement; two UI stacks; model names hard-coded; `rag` imports `main` and mutates `main.app` at import time.
- One failing test (see headline 4).
- `resume6.py` is the active parser but is paired with an "unverified draft" file; its accuracy status is unproven.

## 9. Recommended implementation approach

**Principle:** add new capabilities as new `install(m)`-style modules and new numbered migrations (013+), reuse auth/roles/audit/queue/encryption, do not move or rewrite working files.

Stages (matches your list, adjusted to what exists):

1. **Stage 1 (this document)**, then fix/understand the failing test and get a clean baseline.
2. **Stage 2 Foundation:** add `/health` and `/ready`, configurable trusted hosts, structured logging, `.env.example`, config module, model-provider abstraction (Ollama/llama.cpp, health check, fallback), enable OpenAPI behind Admin only. Authentication itself: **no new system.**
3. **Stage 3 Ingestion:** add `.rtf`, OCR (Tesseract via `pytesseract`/`ocrmypdf`, optional dependency, degrade gracefully), keep scanner and bounds.
4. **Stage 4 Extraction:** align schema to your A-E field groups (add secondary skills, per-category tech lists, employment type, availability), per-field confidence, build and publish a small *labelled evaluation harness*; report real accuracy only from it.
5. **Stage 5 Excel master sync:** new `excel_master` service: admin sets workbook, configurable header→field mapping stored in DB, **append-only** rows keyed by candidate id (hidden id column or companion sheet), file lock + atomic temp-write-and-replace, timestamped backups, `.xls` accepted by one-time conversion to `.xlsx` (with a copy kept), dedupe by normalised email/phone. Reconciliation job to prove DB == workbook. Reuse `tracker.py` for reading/inspection.
6. **Stage 6 Dashboard/search:** gap-fill against your filter and action list; reuse `discovery.py`.
7. **Stage 7 Jobs:** extend `jobs` with full requirement schema (migration), LLM + rules JD parser, UI form.
8. **Stage 8 Matching:** deterministic scorer (skills exact + alias via `intelligence.ALIASES` + embedding similarity, experience, education, title similarity, certs, location), configurable weights per org, missing-data = "unknown" not mismatch, explanations; MiniLM embeddings cached in pgvector; benchmark on synthetic 10k profiles and publish measured numbers only.
9. **Stage 9 External sourcing:** implement a connector interface with honest status per platform. Realistically: **LinkedIn** (Talent/RSC APIs require partner approval) and **Naukri** (RMS/API for customers only) → "search-link + query generator + manual import" until credentials exist; **Wellfound/Internshala** have no public candidate-search API → same. Only genuinely callable official APIs will be marked functional; none are assumed.
10. **Stage 10 Hardening/Deploy:** pip-audit, tests for all new modules, Compose with Ollama + pgvector, DPDP retention/erasure doc, deployment guide.

## 10. Decisions and risks I need you to confirm

1. **Excel workbook:** please give me the real master workbook path (or confirm a copy I can use). Without it I'll build against a synthetic stand-in.
2. **Database:** continue with the existing SQLite+PostgreSQL dual mode and use **PostgreSQL as the target for new features** (required for pgvector). OK?
3. **Hardware** (RAM/CPU/GPU) for the model choice. The existing 1.5B Qwen is CPU-friendly; a 3B-7B model would improve extraction but needs measuring.
4. **Real resumes:** I will test only on synthetic data and never touch `D:\TechVault-Data`. Acknowledge if you want any exception.
5. **Measurable targets** (95% accuracy, 10k matching in 5 s, 90% coverage) will only be reported from tests I actually run; accuracy needs a labelled resume set that you or your team supply.

## 11. Next step

On your go-ahead I will start **Stage 2** (after diagnosing the one failing baseline test), changing only additive files and migrations.
