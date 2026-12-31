# TechVault ATS API

Base path `/v1/ats`. JSON over HTTPS. Authentication is the existing session cookie (OTP login). **Every non-GET request must send
`X-TechVault: 1`** (CSRF defence, unchanged). Roles: **R** = Admin, Recruiter, Management (read); **W** = Admin, Recruiter (write); **A** = Admin only.
Bench and Vendor roles receive `403`; anonymous callers receive `401`. All data is scoped to the caller's organization. The machine-readable
contract is served at `/openapi.json` (a snapshot is kept in `docs/openapi.json`).

Errors: `{"detail": "<message>"}` with 401/403/404/409 (version or duplicate conflict)/413/422/429/503.

## Operations

| Method & path | Role | Purpose |
|---|---|---|
| GET `/health` | none | Liveness |
| GET `/ready` | none | Readiness (database reachable, schema current) |
| GET `/v1/system/status` | A | DB, key, LLM, embedder, OCR, disk status |
| GET `/v1/ats/session` | any signed-in | `{role, read, write, admin}` used by the UI to show pages |
| POST `/v1/uploads/{id}/reprocess` | uploader roles | Re-run extraction for a file still awaiting review (approved files are never overwritten) |
| **Jobs** | | |
| POST `/jobs/parse` | W | `{text}` → `{spec, method: rules\|rules+llm, llm, warnings}`; nothing saved |
| POST `/jobs` | W | `{spec, status}` → `201 {id, code}`; creates v1 |
| GET `/jobs` | R | List with candidate counts |
| GET `/jobs/{id}` · PUT `/jobs/{id}` | R · W | PUT takes `{spec, base_version}`; stale version → 409; each save is a new version |
| POST `/jobs/{id}/status` | W | Draft, Open, On Hold, Closed, Archived |
| GET `/jobs/{id}/versions` | R | Immutable history |
| **Matching** | | |
| GET · PUT `/weights` | R · A | Weights `{skills, experience, role, education, projects, certifications, location, availability}`; normalised to 100 |
| POST `/index/rebuild` | A | Rebuild the candidate search projection |
| POST `/jobs/{id}/match` | W | `{top≤1000, min_score, mandatory_only, refresh, weights?}` → ranked results with `detail` (per-category scores, matched/missing skills, strengths, gaps, explanation) |
| GET `/jobs/{id}/matches` | R | Latest stored run |
| POST `/compare` | R | `{job, candidates:[2–5]}` |
| GET `/jobs/{id}/matches/export.xlsx` | W | Ranked export (formula-injection safe) |
| **Candidates & pipeline** | | |
| GET `/candidates` | R | Filters `q, phone, skill, min_exp, max_exp, location, title, company, education, availability, employment_type, stage`; `sort, order, page, size≤100` |
| GET `/candidates/{id}/activity` | R | Jobs, stage events, matches, notes |
| POST `/candidates/{id}/notes` | W | `{body}` (stored encrypted) |
| GET · PUT `/pipeline/stages` | R · A | Stage list (must keep Shortlisted and Rejected) |
| POST `/jobs/{job}/candidates` | W | `{candidate, stage?, note?}` assign (409 if already assigned) |
| POST `/jobs/{job}/candidates/{cid}/stage` | W | `{stage, note?}` move |
| DELETE `/jobs/{job}/candidates/{cid}` | W | Remove from the job |
| GET `/jobs/{job}/pipeline` · GET `/shortlist?job=` | R | Board / shortlisted candidates |
| GET `/dashboard` | R | Totals, upload states, experience buckets, top skills, pipeline counts, recent activity, Excel sync counts |
| **Excel master workbook** | | |
| GET `/excel` | R | Status, mapping, counts, failures, `synthetic` flag |
| POST `/excel/master?name=&sheet=&header_row=` | A | Raw `.xlsx`/`.xls` body (≤ limit; virus-scanned; macros rejected) |
| POST `/excel/master/synthetic` | A | Create a clearly-labelled synthetic workbook |
| PUT `/excel/mapping` | A | `{mapping:{header:field\|null}, sheet?, header_row?}` |
| POST `/excel/sync` | W | Append unsynced candidates; returns `{appended, duplicates, failed, pending}` |
| GET `/excel/download?version=` | W | Download current or a historic version |
| GET `/excel/versions` · POST `/excel/restore/{v}` | A | History · restore (current file is snapshotted first) |
| **External sourcing** | | |
| GET `/sourcing/platforms` | R | Honest status per platform |
| PUT `/sourcing/platforms/{id}` · POST `…/{id}/test` | A | Configure / test the licensed provider connector |
| POST `/jobs/{job}/external/search` | W | Generates criteria and links; calls only configured, verified API connectors |
| POST `/external/import` | W | Manual import (https URL on the platform's domain, name, `basis` ≥ 10 chars) |
| GET `/jobs/{job}/external` | R | Staged and recorded external profiles |
| POST `/external/{id}/save` · DELETE `/external/{id}` | W | Save as internal candidate (licence rules apply) · discard |

Rate limits: the existing global throttle plus 10 provider calls/min per organization/platform. Matching 10 000 profiles measured at ≈1.5–2 s warm
(single request, dev laptop); see `docs/benchmark-matching-*.json`.
