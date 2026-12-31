# TechVault design and release contract

Recruiters need one verified record across direct intake, partner submissions, bench assignments and historical applications. A person can have many applications and document versions. Ownership applies to a submission. Management measures outcomes without gaining edit rights. The database governs changes. Excel is a reviewed exchange format.

Read reference.md by slide. Slide 3 is the cumulative feature inventory, 4 the V1 contract, 7 the field policy, 13 the agent registry and 19 the role matrix. backlog.csv joins requirements to proposed tests. Slide dates describe historical planning assumptions only. Proposed extensions from the brief include device revocation, suppression lists, privacy case handling, detailed assistant rubrics, cost controls and recovery automation.

## Dependencies, risks and acceptance

Enter A with an empty repository. Each later phase requires the previous exit plus its inputs below. Every exit requires the corresponding matrix cases, UI demonstration, persistence, error handling, audit and denial tests. Record actual evidence separately. Release requires product owner acceptance.

|Phase|Input and principal risk|Exit demonstration|
|---|---|---|
|A|Local tools. Identity bypass or secret leakage|Deny anonymous deep links and files. Check OTP expiry and replay, every role and organization, configuration audit and CI migrations|
|B|Scanner, versioned storage and labelled samples. Loss or invented values|Ingest mixed ZIP, isolate corrupt items, retrieve originals, verify 60 fields, taxonomy, quality repeatability, review and undo merge with history. Show basic jobs and passive search|
|C|Representative tracker copy. Manual edits lost|Boolean exclusions, facets and export respect scope. Demonstrate ZIP to workbook, conflict resolution and rollback before V1 signoff|
|D|Ownership terms and SMTP sandbox. Partner leaks|Two vendors submit same person without learning identity or notes. Move application through stages, suppress opted-out follow-up and reconcile dashboard|
|E|Allocation feed. Stale availability|Import bench, test 15/30/31 day boundaries and reproduce slide 9 with explicit role evidence|
|F|Approved provider and evaluation set. Prompt injection|Review JD, edit interpreted filters, deduplicate pools, explain missing requirements and compare cited evidence without sending|
|G|Staging and encrypted backups. Unverified recovery|Run slides 16–18 checks, restore and reconcile database and objects, obtain explicit production approval|

Slide 4 requires under 500 ms at 500k while slide 16 specifies p95 under 1 s at 50k. Run both and leave release threshold open for owner decision. Capture hardware, cold and warm cache, p50/p95/errors at 50 concurrent recruiters and twice load. Measure 100-file ZIP end to end. For 100 representative consented resumes stratified by format, two reviewers reconcile gold labels before evaluation. Report normalized exact accuracy on present fields for email/phone (98% each), name/company (90% each), canonical skill micro F1 (85%) and false fills on missing values separately. Synthetic samples only prove mechanics.

## Target design

~~~mermaid
flowchart LR
 InternalReact --> Gateway
 VendorReact --> Gateway
 Gateway --> FastAPI
 FastAPI --> PostgreSQL
 PostgreSQL --> Outbox --> Redis --> Workers
 Workers --> Quarantine --> Scanner --> VersionedS3
 Workers --> AIGateway --> Providers
 Workers --> WorkbookCopies
 Workers --> NotificationQueue --> SMTP
~~~

Keep one modular process and separately isolated file workers. Split only under measured contention or trust requirements. PostgreSQL schemas own writes. Each mutation commits audit and outbox together. Consumers claim unique event IDs, retry three times then quarantine. Search indexes are rebuildable projections with tenant filters applied before facets. Redis never owns identity or candidate facts.

~~~mermaid
erDiagram
 Organization ||--o{ User : scopes
 User ||--o{ Session : controls
 User }o--o{ Role : has
 Role }o--o{ Permission : grants
 Organization ||--o{ Candidate : owns
 Candidate ||--o{ Contact : identifies
 Candidate ||--o{ DocumentVersion : retains
 DocumentVersion ||--o{ ExtractedField : supports
 Candidate }o--o{ Skill : demonstrates
 Candidate ||--o{ Application : pursues
 Job ||--o{ Application : receives
 Vendor ||--o{ Submission : attributes
 Application ||--o{ Submission : tracks
 Candidate ||--o{ Allocation : deploys
 Candidate ||--o{ Consent : records
 WorkbookVersion ||--o{ SyncConflict : flags
~~~

Use UUIDs, tenant composite foreign keys, revision numbers, actor and timestamps. Contact stores kind, normalized lookup and verified flag. DocumentVersion holds immutable object key, digest and scan state. ExtractedField holds path, value, span, confidence and model version. Keep experience intervals, projects, education, certifications, notes and status events as candidate children. Application owns stage history and interviews. Submission links assignment and ownership decision. Allocation holds percentage and release interval. Match snapshots pin job, evidence and weight versions. Consent records purpose, source and withdrawal. Workbook versions track mapping, prior cell fingerprints and backup key.

## Contracts and controls

Version REST under /v1. POST login then verify, GET and POST candidates. Planned POST uploads returns 202 and job ID, GET jobs/{id}/events streams progress, PATCH candidates/{id} requires If-Match, POST merges and imports/{id}/commit require approval bound to preview digest. Return 401 for missing identity, 403 for forbidden capability, 404 for hidden objects, 409 for stale or duplicate requests and 422 for invalid fields. Generate clients from OpenAPI. Require idempotency keys for queued writes.

Critical controls before real data include TLS, encrypted backups, managed keys, gateway throttling, short JWTs with rotating refresh, service checks, tenant and vendor row policies, redacted logs and externally sealed audit. Scope vendor reads to assigned projections. Deny exports by default. Test expired links, malicious ZIP paths, formula injection and cross-tenant IDs. High priority inputs are anonymized tracker, volumes and approved SMTP/model region. Recommended work includes restore rehearsals and recruiter accessibility sessions. Future options follow slide 23.

Excel starts with synthetic copies per brief §9.8. Inventory sheets, headers, formulas and formats. Reject unsupported features. Confirm mappings, dry run and approve digest. Under single-writer lock back up, compare against last sync, match normalized email then phone then LinkedIn, review ambiguous name/company. Preserve manual cells and formulas, union skills, never blank data. Append styled rows, reopen and validate before promoting a version. Report added, updated, unchanged, skipped, conflict and failed separately.

## Agent control

Use slide 13 roles as read-only schema contracts. Intake → isolated text extraction → parser → normalizer and verifier → duplicate review → validated candidate service → approved sync. Mapper only proposes fields. Engagement only drafts. JD analyst → recruiter validation → sourcing across permitted pools → deduplication → deterministic eligibility and ranking → explanation → assistant comparison → human decision. Require approval for submission, merge and communication.

Proposed prompt registry extract.v1 returns value and literal span or unknown, explain.v1 cites only supplied score components, draft.v1 returns unsent text. Treat documents as data. Reject unsupported spans, protected traits and tool requests. Gateway filters PII, validates schemas, records run state, model, prompt hash, latency and budget, times out and opens circuit on repeated failure. No fallback outside approved region. Never equate quality (slide 5) with job fit (slide 9). Show mandatory gaps independently of score.
