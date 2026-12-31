# TechVault ATS extension — final implementation report

Date: 2026-12-31 · Dev machine: Windows 11, Intel i5-1335U-class (12 threads), Python 3.11 (tests) / 3.12 (MiniLM), 8 GB class hardware.
Scope respected: existing application extended, not rebuilt; `D:\TechVault-Data` never touched; synthetic data only; no live database used; no existing archive or résumé file removed or overwritten.

## 1. What was verified (measured, this session)

| Check | Result |
|---|---|
| Full unit/integration suite (`unittest discover`, SQLite) | **130 tests, all pass, 4 skipped** (the same 4 skipped as the baseline of 84 tests / 4 skipped; two of them are PostgreSQL-only tests that need `TV_TEST_PG`). Final re-run after the PostgreSQL fixes below (≈6 min) |
| Route/role policy matrix (`test_permissions`) | Extended to every new route: anonymous → 401, wrong role → 403, allowed role → no 401/403/500, for Admin, Recruiter, Bench, Management, Vendor — pass |
| End-to-end acceptance journey (`test_ats_acceptance`) | **Pass**: 10 synthetic résumés (txt/docx/rtf) → worker → approve → Excel sync (10 rows, idempotent) → search → job from JD → match → compare → shortlist → external links + manual import + save → activity → admin status |
| Real-browser smoke (`check_ats_browser.py`, headless Edge) | **Pass**: sign-in, all 9 Recruitment pages, filters, drawer, JD → job, matching, explanation dialog, shortlist, compare, pipeline, sourcing statuses, synthetic Excel + sync, system status; zero page errors / console errors. The existing `check_browser.py` still passes |
| Lint / syntax | `ruff --select F,I` clean on all new modules; `node --check app.js ats.js` clean |
| Matching speed, 10 000 synthetic profiles, single request | hash embedder: warm median **1.98 s**, cold 3.69 s · MiniLM: warm median **1.47 s**, cold 3.34 s. Target ≤ 5 s met. **No concurrent-load test** (`docs/benchmark-matching-*.json`) |
| Matching quality (`eval_matching.py`, 300 synthetic candidates, 6 jobs, generator-labelled) | Mean P@5 1.00, P@10 1.00, NDCG@5 **0.974**, NDCG@10 **0.935** vs. naive keyword-count baseline NDCG@5 0.773 / NDCG@10 0.768 (P@5 0.967, P@10 0.933). Synthetic profiles are clean: treat as a regression gauge, not real-world accuracy |
| Extraction accuracy (`eval_extraction.py`, 60 synthetic résumés, 3 layouts × txt/docx/rtf, rules + logistic + layout models, no LLM) | name 0.90, email 1.00, phone 1.00, title 0.90, graduation year 0.67; skills P 0.978 / R 1.00 / F1 0.989. **Known weak spots:** ALL-CAPS name header layout (name/title 0.70) and a "Qualification: B.Tech (2015)" line (graduation year 0.0). Not tuned on this set |
| Bulk intake, 100 synthetic résumés through the real upload + isolated worker | all 100 reach `review`; enqueue 3–7 s; extraction **82–141 s** sequentially (single worker, ~0.8–1.4 s each; varied with machine load) |
| Excel locking | 3 OS processes × 8 appends = 24 rows, none lost; 4 concurrent syncs, no duplicates |

### 1b. PostgreSQL 16 (fresh scratch cluster in a temp folder, never `D:\TechVault-Data`)
Migrations 013/014, the RLS `org_scope` policies and **46 ATS tests** (jobs, matching, pipeline, Excel incl. concurrent sync, sourcing, acceptance journey, intake, AI/mock-Ollama, UI assets) **pass** against it (`TV_TEST_PG`; tables truncated per class on the scratch cluster only).
The PostgreSQL run found two defects SQLite had hidden, both fixed: NULL ordering in the candidate sort, and concurrent index rebuilds colliding on the `cand_index` primary key (now serialized per organization with `pg_advisory_xact_lock`, the pattern `access.py` already uses).
Not run on PostgreSQL: the full legacy suite (`test_main` etc.) beyond what already existed, `test_permissions` (SQLite only), and any load/concurrency beyond the 4-way sync test. pgvector (extension) was not installed in the scratch cluster; nothing in the shipped code depends on it yet.

## 2. Defects found and fixed along the way (all by tests, not assumed)
* JD parser put "Required skills: … Preferred: …" on one line entirely into *preferred* — now classified per sentence.
* `app.js` page toggling hid the shared ATS host for every page except the last → fixed to compute the visible set first.
* ATS status badge class `off` collided with the app's `.off{display:none}`, hiding "Not Supported" → renamed.
* Candidate sort placed unknown (NULL) values first on PostgreSQL → `ORDER BY (col IS NULL), col`.
* Concurrent syncs rebuilt the search projection simultaneously and hit a primary-key collision on PostgreSQL (a 500) → per-organization advisory lock.
* `test_permissions` route matrix extended (it correctly failed until every new route was declared with its roles).
* Two stale pre-existing test expectations updated (`test_profile_audit` event count; `test_migrate_rollback` now uses `storage.LATEST`) — no assertion about security behaviour was weakened.
* Performance: initial 10 k ranking missed the 5 s target (7.5–9 s); fixed with a precomputed related-skill map, two-phase scoring and numpy-optional dot products.

## 3. Feature acceptance matrix

Statuses: **FIT** Fully Implemented and Tested · **CRED** Implemented but Requires External Credentials · **PART** Partially Implemented · **NI** Not Implemented · **BLOCK** Blocked by External Dependency.

| # | Requirement | Status | Evidence / limits |
|---|---|---|---|
| 1 | Résumé upload: PDF/DOC/DOCX/TXT/ZIP | FIT | Existing pipeline, regression suite passes |
| 2 | RTF ingestion | FIT | `rtf_text.py`, `test_ats_intake` (upload → review) |
| 3 | OCR for scanned PDF/images | **PART / BLOCK** | Code + wiring tested with a **stub** engine and the "needs OCR" hold/retry path. **Tesseract is not installed; real OCR accuracy never measured** |
| 4 | Drag-drop, progress, failed tracking, retry, reprocess, dedupe | FIT (API) / PART (UI) | Dedupe, retry, reprocess, 100-file bulk tested; drag-drop UI is the pre-existing intake page, re-exercised by `check_browser.py` |
| 5 | Structured extraction w/ confidence + traceability + manual edit/history | PART | Field spans/method recorded; confidence is the existing "unverified until reviewed" scheme; edit history existing. Measured accuracy on **synthetic** data only; no real labelled set |
| 6 | LLM-assisted extraction (Qwen) | **BLOCK** | Existing bridge untouched; no Ollama here, never run against a real model |
| 7 | Normalised candidate DB (PostgreSQL + SQLite) | FIT | Migrations 013/014, projection tables, RLS policies; ATS tests pass on SQLite and on a scratch PostgreSQL 16 (§1b) |
| 8 | Master Excel sync (append-only, locking, atomic, backups, versions, xls/xlsx, retry, mapping) | PART | All mechanics tested on a **synthetic** workbook. **Real workbook not supplied → integration is NOT complete.** UI labels synthetic workbooks |
| 9 | ATS dashboard + candidate DB UI (17 required pages) | PART | 9 new Recruitment pages + existing pages (overview, bank, uploads, discover, settings, guide, operations); browser-tested. Not every page of the 17-page list exists as a separate page (e.g. no standalone "audit log" or "user management" page beyond the existing Operations/Settings) |
| 10 | Job requirement module: JD parse, versions, recruiter review | FIT (rules) / BLOCK (LLM refinement) | LLM path tested only against a mock Ollama |
| 11 | Hybrid explainable matching, configurable weights, missing ≠ mismatch, reproducible | FIT | `test_ats_match`; see §1 for speed and quality |
| 12 | Compare, shortlist, export, pipeline stages, notes, activity | FIT | Tests + browser |
| 13 | Precision@K / NDCG@K evaluation | FIT (synthetic) | Real-data evaluation requires labelled recruiter judgments |
| 14 | External sourcing connectors with honest status; no scraping; no fabrication | FIT | LinkedIn/Naukri = Partner Access Required + search link/criteria; Internshala/Wellfound = Not Supported; licensed-API connector tested against a mock provider only |
| 15 | Licensed provider integration with a real vendor | **CRED / BLOCK** | No vendor credentials; only the generic contract (`docs/EXTERNAL_SOURCING.md`) |
| 16 | Local AI: provider abstraction, health checks, fallbacks, circuit breaker | FIT (mock) | Real-model benchmarking **not done** (see `MODEL_CONFIGURATION.md`) |
| 17 | RBAC (Admin/Recruiter/Management/Bench/Vendor) | FIT | Full route × role matrix |
| 18 | Audit trail, org isolation | FIT | Existing signed ledger + new audit events; cross-org isolation tested |
| 19 | Security / DPDP basics | PART | Field encryption, hashed phone key, SSRF guards, no body logging; erasure of rows already in the Excel master is manual (documented) |
| 20 | Docker/Compose with Ollama + pgvector | **PART — unverified** | Files updated (pgvector image, `ai` profile, volumes, env). **Docker is not installed here; not built or run.** pgvector *prefilter* is not implemented |
| 21 | Documentation set | FIT | README, ARCHITECTURE, API_DOCUMENTATION, DEPLOYMENT_GUIDE, TESTING_GUIDE, MODEL_CONFIGURATION, docs/EXTERNAL_SOURCING, `.env.example` |
| 22 | Final acceptance scenario as an integration test | FIT | `test_ats_acceptance` (SQLite); browser smoke covers the UI half |

## 4. Not done / explicitly out of scope of what was verified
* Real master workbook (not supplied) — **Excel integration must not be called complete**.
* Real Ollama/Qwen, real Tesseract, MiniLM-vs-hash quality comparison, alternative-model benchmark.
* Real-world extraction and matching accuracy (needs consented, human-labelled résumés and recruiter relevance judgments).
* Docker build/run; TLS; ClamAV in containers.
* pgvector prefilter; concurrent-user load test of matching.
* Mobile/responsive and accessibility audit of the new pages beyond the headless desktop run.
* Two extraction weaknesses listed in §1.

## 5. Files
New: `ats.py ats_common.py ats_norm.py ats.js ai_provider.py config.py health.py jobs_ats.py matching.py pipeline.py dashboard.py excel_master.py sourcing.py candidate_index.py ocr.py rtf_text.py 013.sql 014.sql`,
tests/tools `ats_testkit.py test_ats_*.py eval_matching.py eval_extraction.py bench_matching.py check_ats_browser.py`, docs listed in §3.
Modified (additive): `main.py storage.py intake.py worker.py app.js bank.html shell.html theme.css api_role.sql test_main.py test_release.py test_permissions.py Dockerfile compose.yaml .dockerignore .gitignore requirements-ai.txt README.md`.
Test-only packages added to `.local/release-env`: xlwt, python-docx, ruff, playwright (all already pinned in `requirements-test.txt`).
