
## Slide 1 

TechVault
AI-powered recruitment and talent management platform
Implementation plan and feature comparison · December 2026
V1 Resume Bank
V2 Vendor Network
V3 Bench
V4 AI Sourcing

## Slide 2 

Four versions, one platform
Each version adds a module on the same candidate database, so nothing is rebuilt later
V1
Resume Bank
Days 1–13
Bulk + ZIP upload
AI resume parsing
Tech stack + ATS score
Boolean candidate search
Existing Excel sync
Profiles + duplicates
Main users
Recruiters, Admin
Gate: V1 acceptance checklist
V2
Vendor Network
Days 14–17
Vendor management
Vendor portal + login
Data isolation per vendor
Passive candidate pool
Email templates
Main users
Vendors, Recruiters
Gate: vendor isolation tests
V3
Bench Management
Days 18–20
Bench records + statuses
Release-date alerts
Bench Link matcher
Match % + missing skills
Bench analytics
Main users
Bench Managers
Gate: match scores reviewed
V4
AI Sourcing
Days 21–24
JD upload + parsing
Hybrid AI matching
Natural-language search
Candidate comparison
Recruiter assistant
Main users
Recruiters, Management
Final: full rollout
2

## Slide 3 

How each feature grows across versions
Read across a row to see what a feature does in each version; — means not part of that version
Feature
V1 Resume Bank
V2 Vendor Network
V3 Bench
V4 AI Sourcing
Resume upload + ZIP
Full: drag-drop, bulk, ZIP, history
Vendor uploads
Bench list import
JD upload
AI resume parsing
Full: all fields + confidence
—
—
JD parsing (same engine)
Candidate tech stack
Full: grouped stack, years, label
Shown on vendor submissions
Bench skills view
Used in AI matching
ATS resume score
Full: 0–100 score + fix list
Average ATS per vendor
—
Job-match ATS score
Candidate search
Boolean + 20 filters + facets
+ passive pool
+ bench filters
+ natural language, semantic
Excel integration
Full: map, import, write-back, sync
—
Bench list import
—
Duplicate detection
Email, phone, name, resume similarity
Cross-vendor ownership
—
AI duplicate flags
Candidate profiles
Full: 13 sections, versions, notes
Vendor attribution
Bench record
AI summary
Job requirements
Basic
Assign vendors
Bench Link
JD intake + AI match
Recruitment pipeline
Basic stages
Full, customisable
Deployment tracking
—
Vendor portal
—
Full, isolated per vendor
—
—
Passive candidates
Stored + searchable
Engagement + reminders
—
Historical matching
Bench management
—
—
Full + analytics
Included in sourcing
Matching / scoring
—
Keyword
Weighted rules, match %
Hybrid AI + explanations
Analytics
Core dashboard
Vendor performance
Bench analytics
Sourcing insights
Notifications + email
In-app
Email templates (SMTP)
Release alerts
Match alerts
Main delivery
Extension
3
Feature | V1 Resume Bank | V2 Vendor Network | V3 Bench | V4 AI Sourcing
Resume upload + ZIP | Full: drag-drop, bulk, ZIP, history | Vendor uploads | Bench list import | JD upload
AI resume parsing | Full: all fields + confidence | — | — | JD parsing (same engine)
Candidate tech stack | Full: grouped stack, years, label | Shown on vendor submissions | Bench skills view | Used in AI matching
ATS resume score | Full: 0–100 score + fix list | Average ATS per vendor | — | Job-match ATS score
Candidate search | Boolean + 20 filters + facets | + passive pool | + bench filters | + natural language, semantic
Excel integration | Full: map, import, write-back, sync | — | Bench list import | —
Duplicate detection | Email, phone, name, resume similarity | Cross-vendor ownership | — | AI duplicate flags
Candidate profiles | Full: 13 sections, versions, notes | Vendor attribution | Bench record | AI summary
Job requirements | Basic | Assign vendors | Bench Link | JD intake + AI match
Recruitment pipeline | Basic stages | Full, customisable | Deployment tracking | —
Vendor portal | — | Full, isolated per vendor | — | —
Passive candidates | Stored + searchable | Engagement + reminders | — | Historical matching
Bench management | — | — | Full + analytics | Included in sourcing
Matching / scoring | — | Keyword | Weighted rules, match % | Hybrid AI + explanations
Analytics | Core dashboard | Vendor performance | Bench analytics | Sourcing insights
Notifications + email | In-app | Email templates (SMTP) | Release alerts | Match alerts

## Slide 4 

Version 1 features: what, how, and the target
Version 1 is complete and production-usable before Version 2 starts
Feature
What it does
How it is built
Acceptance target
Resume upload
PDF, DOC, DOCX, TXT, XLS(X), ZIP; drag-drop, bulk, progress, history
Pre-signed S3 upload, virus scan, zip-bomb limits, async workers
100-resume ZIP processed < 10 min
AI parsing
60+ fields: personal, professional, skills, education, projects
Regex pass + LLM JSON schema + skill normaliser; source span per value
Email/phone 98%, name/company 90%, skills 85%
Tech stack
Grouped stack, years per skill, last used, stack label
Derived from parsed jobs + skills taxonomy; editable
Shown on every profile and in search
ATS score
0–100 resume score with per-check scores and fix list
Deterministic checks; LLM writes fix text
Same file always gets same score
Resume storage
Original file kept, versions, preview, download, replace
Versioned encrypted S3; signed URLs; DOC→PDF previews
Every resume retrievable in original format
Candidate search
Boolean AND/OR/NOT, 20+ filters, facets, saved searches, export
PostgreSQL full-text + trigram + pgvector, keyset pagination
< 500 ms over 500k candidates
Excel integration
Reads your workbook, maps columns, adds/updates rows, syncs
openpyxl in place, backups, dry run, conflict detection
Existing data and formatting untouched
Candidate profiles
13 sections, 13 statuses, notes, activity, archive/restore
Candidate service + activity feed + RBAC
Every change logged with who and when
Duplicate detection
Hard + soft matches, review queue, merge screen
Email/phone/LinkedIn keys + fuzzy + embedding similarity
Merges reversible for 30 days
Auth + RBAC
Sign-in gate with OTP before any page; 5 roles, audit log
Route guard + gateway + service checks, JWT
Role tests pass for every endpoint
4
Feature | What it does | How it is built | Acceptance target
Resume upload | PDF, DOC, DOCX, TXT, XLS(X), ZIP; drag-drop, bulk, progress, history | Pre-signed S3 upload, virus scan, zip-bomb limits, async workers | 100-resume ZIP processed < 10 min
AI parsing | 60+ fields: personal, professional, skills, education, projects | Regex pass + LLM JSON schema + skill normaliser; source span per value | Email/phone 98%, name/company 90%, skills 85%
Tech stack | Grouped stack, years per skill, last used, stack label | Derived from parsed jobs + skills taxonomy; editable | Shown on every profile and in search
ATS score | 0–100 resume score with per-check scores and fix list | Deterministic checks; LLM writes fix text | Same file always gets same score
Resume storage | Original file kept, versions, preview, download, replace | Versioned encrypted S3; signed URLs; DOC→PDF previews | Every resume retrievable in original format
Candidate search | Boolean AND/OR/NOT, 20+ filters, facets, saved searches, export | PostgreSQL full-text + trigram + pgvector, keyset pagination | < 500 ms over 500k candidates
Excel integration | Reads your workbook, maps columns, adds/updates rows, syncs | openpyxl in place, backups, dry run, conflict detection | Existing data and formatting untouched
Candidate profiles | 13 sections, 13 statuses, notes, activity, archive/restore | Candidate service + activity feed + RBAC | Every change logged with who and when
Duplicate detection | Hard + soft matches, review queue, merge screen | Email/phone/LinkedIn keys + fuzzy + embedding similarity | Merges reversible for 30 days
Auth + RBAC | Sign-in gate with OTP before any page; 5 roles, audit log | Route guard + gateway + service checks, JWT | Role tests pass for every endpoint

## Slide 5 

New in Version 1: tech stack and ATS score per candidate
Both are calculated automatically on upload and can be searched, filtered and exported
Tech Stack card (example)
Java backend: Java, Spring Boot, Microservices, Kafka, AWS
Languages
Java  6 yrs
Python  2 yrs
Frameworks
Spring Boot  5 yrs
Hibernate  4 yrs
Cloud + DevOps
AWS  3 yrs
Docker  3 yrs
Jenkins  2 yrs
Databases
PostgreSQL  4 yrs
MongoDB  1 yr
80–100
Excellent
60–79
Good
40–59
Needs work
< 40
Poor
5
ATS score: weight of each check (%)




Weight / Parseability + format / Skills + keywords / Contact + essentials / Section structure / Experience detail / Length + readability / 25 / 20 / 15 / 15 / 15 / 10

## Slide 6 

Excel integration: three steps, database stays the master
Nothing is built until your real workbook has been inspected; every write is backed up first
1
Import and map
Upload XLS/XLSX, all sheets
Detect header row and types
Auto-map columns (synonyms + AI)
You confirm or edit the mapping
Dry run: create / update / skip counts
2
Write back
Backup saved as a new version
Only mapped columns are written
New rows appended with same style
Formulas, formats, sheets kept
Re-open and validate after write
3
Keep in sync
App → Excel after each upload
Excel → App when you upload edits
Conflicts shown, never overwritten
History: success, failed, skipped
Download latest workbook anytime
6

## Slide 7 

Resume to Excel: extract, check, then update or add
Every resume ends as exactly one up-to-date row in your workbook; nothing existing is blanked or overwritten blindly
1  Extract
Name, email, phone + key fields
2  Read workbook
All rows, values normalised
3  Check
Email, then phone, then name + company
4  Update or add
Found: update row. New: append row
5  Report
Added, Updated, Unchanged, Conflict
Extracted field
Typical Excel column
Used to match?
If candidate already in Excel
First name, last name
First Name, Last Name
With company
Fill if empty
Email
Email, Email ID
Yes, first
Fill if empty; extra email to alternate column
Phone, alternate phone
Mobile, Phone, Contact No
Yes, second
Fill if empty; new number to alternate column
Location, preferred location
Location, Current City
No
Update to newer value
Total + relevant experience
Experience, Total Exp
No
Update to newer value
Current company, designation
Company, Designation
With name
Update to newer value
Skills, tech stack
Skills, Key Skills
No
Merge: add new, keep existing
CTC, expected CTC, notice
CTC, ECTC, Notice Period
No
Update to newer value
Qualification, university, year
Qualification, Education
No
Fill if empty
LinkedIn, GitHub
LinkedIn
Yes (LinkedIn)
Fill if empty
ATS score, resume file, upload date
If the column exists
No
Always update
A cell edited by hand in Excel since the last sync is flagged as a conflict, never overwritten. A backup is saved before every write.
7
Extracted field | Typical Excel column | Used to match? | If candidate already in Excel
First name, last name | First Name, Last Name | With company | Fill if empty
Email | Email, Email ID | Yes, first | Fill if empty; extra email to alternate column
Phone, alternate phone | Mobile, Phone, Contact No | Yes, second | Fill if empty; new number to alternate column
Location, preferred location | Location, Current City | No | Update to newer value
Total + relevant experience | Experience, Total Exp | No | Update to newer value
Current company, designation | Company, Designation | With name | Update to newer value
Skills, tech stack | Skills, Key Skills | No | Merge: add new, keep existing
CTC, expected CTC, notice | CTC, ECTC, Notice Period | No | Update to newer value
Qualification, university, year | Qualification, Education | No | Fill if empty
LinkedIn, GitHub | LinkedIn | Yes (LinkedIn) | Fill if empty
ATS score, resume file, upload date | If the column exists | No | Always update

## Slide 8 

Versions 2 and 3: vendors and bench
Both reuse the V1 candidate record: a vendor submission or bench entry is never a second copy
Version 2: Vendor Network
What it gives you
Vendor management
Profiles, contacts, agreements, payment terms, rating
Vendor dashboard
Submitted, shortlisted, selected, conversion, ranking
Vendor portal
Own login; upload, submit, track, feedback
Data isolation
Database row-level security; vendors see only their own
Passive candidates
Last contacted, consent, reminders, reactivation
Version 3: Bench
What it gives you
Bench records
Release date, availability, visa, account manager
Bench statuses
10 statuses, auto "Releasing Soon" at 30 days
Bench Link
Requirement → ranked bench candidates with match %
Gap view
Missing skills, experience, location, availability fit
Bench analytics
Strength, ageing, release in 15/30 days, utilisation
Vendor duplicates: if a vendor submits someone already in the bank, the vendor is told it exists (without details) and ownership rules decide credit.
8
Version 2: Vendor Network | What it gives you
Vendor management | Profiles, contacts, agreements, payment terms, rating
Vendor dashboard | Submitted, shortlisted, selected, conversion, ranking
Vendor portal | Own login; upload, submit, track, feedback
Data isolation | Database row-level security; vendors see only their own
Passive candidates | Last contacted, consent, reminders, reactivation
Version 3: Bench | What it gives you
Bench records | Release date, availability, visa, account manager
Bench statuses | 10 statuses, auto "Releasing Soon" at 30 days
Bench Link | Requirement → ranked bench candidates with match %
Gap view | Missing skills, experience, location, availability fit
Bench analytics | Strength, ageing, release in 15/30 days, utilisation

## Slide 9 

Match score: mandatory skills and experience carry 55%
The same weighted model powers Bench Link (V3) and AI sourcing (V4); weights are editable in Settings
Worked example
Candidate: 5 yrs Java, Spring Boot, Microservices, AWS, available now
 
Requirement: Java Developer, 4–6 yrs, same skills, Hyderabad
 
Score: at least 75% from skills, experience, role and availability; 75–100% depending on preferred skills, education and location
Recruiters make every final decision
9
Weight of each factor (%)




Weight / Mandatory skills / Relevant experience / Additional skills / Role compatibility / Availability / Location / Education / 35 / 20 / 15 / 10 / 10 / 5 / 5

## Slide 10 

Version 4: AI sourcing compared to plain search
AI adds recall and explanations; the score stays rule-based so rankings are reproducible
Capability
Plain search (V1)
AI sourcing (V4)
Input
Boolean query + filters
JD upload/paste, or a plain-English request
Finds candidates by
Exact keywords and skill aliases
Keywords + semantic meaning (embeddings) merged
Pools searched
Resume Bank
Bank, historical, vendor, passive and bench
Ranking
Text relevance, recency
Weighted match score (35/20/15/10/10/5/5)
Output
Results table
Match %, matched/missing skills, gaps, strengths, concerns
Compare
Side-by-side fields
Side-by-side + objective AI summary
Assistant
—
Summaries, screening questions, submission notes, duplicate hints
Decision
Recruiter
Recruiter (AI never submits or emails on its own)
10
Capability | Plain search (V1) | AI sourcing (V4)
Input | Boolean query + filters | JD upload/paste, or a plain-English request
Finds candidates by | Exact keywords and skill aliases | Keywords + semantic meaning (embeddings) merged
Pools searched | Resume Bank | Bank, historical, vendor, passive and bench
Ranking | Text relevance, recency | Weighted match score (35/20/15/10/10/5/5)
Output | Results table | Match %, matched/missing skills, gaps, strengths, concerns
Compare | Side-by-side fields | Side-by-side + objective AI summary
Assistant | — | Summaries, screening questions, submission notes, duplicate hints
Decision | Recruiter | Recruiter (AI never submits or emails on its own)

## Slide 11 

Seven layers and the key choice in each
Python + React end to end; AI is reached only through one gateway
Layer
Technology
Responsibility
Key decision
Frontend
React 18, TypeScript, Tailwind, shadcn/ui, TanStack
Internal app + separate vendor portal
Types generated from the API spec
Backend
Python 3.12, FastAPI, Celery, Redis Streams
REST APIs, workers, events
Outbox pattern so no event is lost
Database
PostgreSQL 16 + pgvector, Redis, S3
One schema per service, files in S3
DB is the source of truth, not Excel
AI layer
AI Gateway: Claude / OpenAI / local, embeddings
Parsing, matching, NL search, summaries
No source span, no value: nothing invented
Multi-agent
11 single-purpose agents, Python orchestration
Parse, verify, dedupe, source, rank
Agents read-only; humans approve writes
Authentication
Sign-in gate, OTP for all, JWT + refresh, SSO
Internal users, vendor users, services
Short tokens verified locally by each service
Security + SMTP
WAF, KMS encryption, Vault, SES/SendGrid over TLS
Data protection, email delivery
SPF, DKIM, DMARC; separate email streams
11
Layer | Technology | Responsibility | Key decision
Frontend | React 18, TypeScript, Tailwind, shadcn/ui, TanStack | Internal app + separate vendor portal | Types generated from the API spec
Backend | Python 3.12, FastAPI, Celery, Redis Streams | REST APIs, workers, events | Outbox pattern so no event is lost
Database | PostgreSQL 16 + pgvector, Redis, S3 | One schema per service, files in S3 | DB is the source of truth, not Excel
AI layer | AI Gateway: Claude / OpenAI / local, embeddings | Parsing, matching, NL search, summaries | No source span, no value: nothing invented
Multi-agent | 11 single-purpose agents, Python orchestration | Parse, verify, dedupe, source, rank | Agents read-only; humans approve writes
Authentication | Sign-in gate, OTP for all, JWT + refresh, SSO | Internal users, vendor users, services | Short tokens verified locally by each service
Security + SMTP | WAF, KMS encryption, Vault, SES/SendGrid over TLS | Data protection, email delivery | SPF, DKIM, DMARC; separate email streams

## Slide 12 

Sign-in gate: nothing opens before authentication
Every page, file and API call needs a verified sign-in; only Sign in, Forgot password, Accept invite and Verify code are public
1
Open any page
No valid session: redirect to Sign in, then return to the page
2
Email + password
Or company SSO (Microsoft / Google)
3
Verification code
Authenticator app, email or SMS OTP; 6 digits, 5 minutes, single use
4
Session starts
Only now the app, menus and data load; 15-min token + secure cookie
5
Idle lock
After 30 minutes idle, back to Sign in
Enforced in three places, so a frontend bug cannot bypass it
Browser
Route guard redirects every protected page to Sign in
API gateway
Rejects any request without a valid token (401)
Each service
Re-checks the token and the user's permissions
12

## Slide 13 

Multi-agent design: one job per agent
A fixed workflow decides the order; merges and emails always need a person
Agent
Job
Output
Version
Intake
Classify each file and route it
File class
V1
Resume parser
Extract every field with source spans
Candidate JSON
V1
Skill normaliser
Map raw skills to the taxonomy
Canonical skills
V1
Verification
Cross-check dates, experience, contacts
Confidence flags
V1
Duplicate detective
Find and explain likely duplicates
Duplicate pairs
V1
Excel mapper
Propose column-to-field mapping
Mapping proposal
V1
Engagement
Pick passive candidates, draft follow-ups
Draft emails
V2
Ranking + explainer
Score and explain fit
Ranked shortlist
V3/V4
JD analyst
Turn a JD into structured requirements
Job JSON
V4
Sourcing
Search all pools, merge results
Long list
V4
Recruiter assistant
Summaries, comparisons, questions
Text + links
V4
Resume flow (V1)
Intake
Resume parser
Skill normaliser + Verification
Duplicate detective
Save candidate
Excel sync
13
Agent | Job | Output | Version
Intake | Classify each file and route it | File class | V1
Resume parser | Extract every field with source spans | Candidate JSON | V1
Skill normaliser | Map raw skills to the taxonomy | Canonical skills | V1
Verification | Cross-check dates, experience, contacts | Confidence flags | V1
Duplicate detective | Find and explain likely duplicates | Duplicate pairs | V1
Excel mapper | Propose column-to-field mapping | Mapping proposal | V1
Engagement | Pick passive candidates, draft follow-ups | Draft emails | V2
Ranking + explainer | Score and explain fit | Ranked shortlist | V3/V4
JD analyst | Turn a JD into structured requirements | Job JSON | V4
Sourcing | Search all pools, merge results | Long list | V4
Recruiter assistant | Summaries, comparisons, questions | Text + links | V4

## Slide 14 

Microservices: why each one is separate (1 of 2)
A service is split out only for scaling, security, untrusted input, external dependency or failure isolation
Service
Specific reason it is separate
Version
API Gateway
One public entry; separate rate limits for internal and vendor traffic
V1
Identity and Access
Holds passwords and tokens: smallest code, own DB, own audit
V1
Candidate
System of record; stays fast while heavy jobs run elsewhere
V1
Document
Handles untrusted files; a bad file can only crash this service
V1
Parsing
Heaviest CPU + LLM cost; scales up during bulk uploads
V1
Search
Latency-critical reads; can move to replicas or OpenSearch
V1
Excel Sync
Long file writes that could corrupt a workbook; single-writer lock
V1
14
Service | Specific reason it is separate | Version
API Gateway | One public entry; separate rate limits for internal and vendor traffic | V1
Identity and Access | Holds passwords and tokens: smallest code, own DB, own audit | V1
Candidate | System of record; stays fast while heavy jobs run elsewhere | V1
Document | Handles untrusted files; a bad file can only crash this service | V1
Parsing | Heaviest CPU + LLM cost; scales up during bulk uploads | V1
Search | Latency-critical reads; can move to replicas or OpenSearch | V1
Excel Sync | Long file writes that could corrupt a workbook; single-writer lock | V1

## Slide 15 

Microservices: why each one is separate (2 of 2)
Target design: for the 24-day build these run as modules in one app, split into services after launch
Service
Specific reason it is separate
Version
AI Gateway
All API keys in one place; cost limits; swap providers freely
V1
Notification
Mail server outages never fail uploads or status changes
V1
Audit
Tamper-evident, write-only for others; history cannot be edited
V1
Analytics
Heavy reports on a replica, never slowing recruiter search
V1 basic
Vendor
External users get their own security boundary and API
V2
Jobs and Pipeline
Shared by recruiters, vendors, bench; own lifecycle
V2
Matching and Sourcing
Compute-heavy scoring; models ship without touching others
V3/V4
15
Service | Specific reason it is separate | Version
AI Gateway | All API keys in one place; cost limits; swap providers freely | V1
Notification | Mail server outages never fail uploads or status changes | V1
Audit | Tamper-evident, write-only for others; history cannot be edited | V1
Analytics | Heavy reports on a replica, never slowing recruiter search | V1 basic
Vendor | External users get their own security boundary and API | V2
Jobs and Pipeline | Shared by recruiters, vendors, bench; own lifecycle | V2
Matching and Sourcing | Compute-heavy scoring; models ship without touching others | V3/V4

## Slide 16 

System quality attributes (1 of 3)
How well TechVault works: each attribute has a measurable go-live target and a test that proves it
Attribute
Target at go-live
How the design meets it
Measured by
Performance
Search < 1 s (p95) at 50k candidates; pages < 2.5 s; resume parsed < 30 s; 100-resume ZIP < 10 min
Indexes, Redis facet cache, keyset paging, parsing in background workers
Day 23 load test
Scalability
100k candidates, 50 recruiters at once, 1,000 resumes/day (later 1M, 500 users)
Stateless API, workers scale out, read replicas, split into services by load
Load test at 2x volume
Availability
99.5% monthly uptime in business hours (later 99.9%)
Managed PostgreSQL, health checks, auto-restart, off-hours maintenance
Uptime monitor
Reliability
Zero lost resumes; 3 retries per failed job; data loss ≤ 15 min; restore ≤ 4 h
Versioned S3, idempotent jobs, point-in-time recovery, Excel backup before writes
Restore drill day 23
Security
100% of pages behind sign-in + one-time code; 0 critical OWASP findings
Sign-in gate in 3 places, RBAC, row-level security, encryption, secrets manager
Scans + isolation tests
16
Attribute | Target at go-live | How the design meets it | Measured by
Performance | Search < 1 s (p95) at 50k candidates; pages < 2.5 s; resume parsed < 30 s; 100-resume ZIP < 10 min | Indexes, Redis facet cache, keyset paging, parsing in background workers | Day 23 load test
Scalability | 100k candidates, 50 recruiters at once, 1,000 resumes/day (later 1M, 500 users) | Stateless API, workers scale out, read replicas, split into services by load | Load test at 2x volume
Availability | 99.5% monthly uptime in business hours (later 99.9%) | Managed PostgreSQL, health checks, auto-restart, off-hours maintenance | Uptime monitor
Reliability | Zero lost resumes; 3 retries per failed job; data loss ≤ 15 min; restore ≤ 4 h | Versioned S3, idempotent jobs, point-in-time recovery, Excel backup before writes | Restore drill day 23
Security | 100% of pages behind sign-in + one-time code; 0 critical OWASP findings | Sign-in gate in 3 places, RBAC, row-level security, encryption, secrets manager | Scans + isolation tests

## Slide 17 

System quality attributes (2 of 3)
Later targets apply once the platform is split into services after launch
Attribute
Target at go-live
How the design meets it
Measured by
Maintainability
70% test coverage on core modules; every change through CI; deploy < 15 min
Clear module boundaries, typed APIs, generated docs, migrations per module
CI reports
Usability
Productive after 1 hour of training; any candidate in ≤ 3 clicks; WCAG 2.1 AA
Search-first layout, saved searches, bulk actions, clear errors
Recruiter testing day 13
Interoperability
Excel import + write-back with formatting kept; REST API; SMTP; CSV/Excel export
OpenAPI spec, column-mapping engine, standard email protocols
Sync report, API tests
Observability
Every request traceable; alerts within 5 min for errors, parse failures, full queues
Structured logs, metrics dashboards, error tracking
Alert tests
Compliance
Consent + source for every candidate; DPDP access/deletion requests on time; audit log 1 year
Consent fields, retention rules, deletion workflow, PII masking
Quarterly review
17
Attribute | Target at go-live | How the design meets it | Measured by
Maintainability | 70% test coverage on core modules; every change through CI; deploy < 15 min | Clear module boundaries, typed APIs, generated docs, migrations per module | CI reports
Usability | Productive after 1 hour of training; any candidate in ≤ 3 clicks; WCAG 2.1 AA | Search-first layout, saved searches, bulk actions, clear errors | Recruiter testing day 13
Interoperability | Excel import + write-back with formatting kept; REST API; SMTP; CSV/Excel export | OpenAPI spec, column-mapping engine, standard email protocols | Sync report, API tests
Observability | Every request traceable; alerts within 5 min for errors, parse failures, full queues | Structured logs, metrics dashboards, error tracking | Alert tests
Compliance | Consent + source for every candidate; DPDP access/deletion requests on time; audit log 1 year | Consent fields, retention rules, deletion workflow, PII masking | Quarterly review

## Slide 18 

System quality attributes (3 of 3)
How TechVault is configured, coded and hosted
Attribute
Target at go-live
How the design meets it
Measured by
Configurability
Admin changes roles, statuses, pipeline stages, match + ATS weights, Excel mappings, skills, templates, AI model, OTP + session timeouts without code; no redeploy
Settings stored in the database, feature flags per version, every change audited
Settings test suite
Enterprise coding standards
Python typed (mypy strict), TypeScript strict; ESLint, Prettier, Ruff; 100% of changes reviewed; quality gate grade A, 0 critical issues
Layered code (router, service, repository), OpenAPI contracts, 12-factor config, secrets never in code
CI quality gate (SonarQube)
Infrastructure
Docker containers, staging + production, managed PostgreSQL, Redis, S3, TLS, firewall, nightly backups; set up as code (Terraform), CI/CD pipeline
Same images in every environment; later Kubernetes, autoscaling, multiple zones
Infra checklist, deploy logs
18
Attribute | Target at go-live | How the design meets it | Measured by
Configurability | Admin changes roles, statuses, pipeline stages, match + ATS weights, Excel mappings, skills, templates, AI model, OTP + session timeouts without code; no redeploy | Settings stored in the database, feature flags per version, every change audited | Settings test suite
Enterprise coding standards | Python typed (mypy strict), TypeScript strict; ESLint, Prettier, Ruff; 100% of changes reviewed; quality gate grade A, 0 critical issues | Layered code (router, service, repository), OpenAPI contracts, 12-factor config, secrets never in code | CI quality gate (SonarQube)
Infrastructure | Docker containers, staging + production, managed PostgreSQL, Redis, S3, TLS, firewall, nightly backups; set up as code (Terraform), CI/CD pipeline | Same images in every environment; later Kubernetes, autoscaling, multiple zones | Infra checklist, deploy logs

## Slide 19 

Who can do what
Permissions are fine-grained, so a custom role needs no code change
Capability
Admin
Recruiter
Bench Manager
Management
Vendor
Users, roles, settings
Full
—
—
—
—
Upload and edit candidates
Full
Full
Bench only
View
Own only
Search whole Resume Bank
Full
Full
Full
Full
—
Merge, delete, blacklist
Full
Merge, soft delete
—
—
—
Export to Excel
Full
Logged, limited
Bench only
Reports
Own data
Vendors and agreements
Full
View, assign
View
View
Own profile
Bench and Bench Link
Full
View, submit
Full
View
—
Dashboards
All
Own + team
Bench
All
Own
Audit logs
Full
—
—
—
—
19
Capability | Admin | Recruiter | Bench Manager | Management | Vendor
Users, roles, settings | Full | — | — | — | —
Upload and edit candidates | Full | Full | Bench only | View | Own only
Search whole Resume Bank | Full | Full | Full | Full | —
Merge, delete, blacklist | Full | Merge, soft delete | — | — | —
Export to Excel | Full | Logged, limited | Bench only | Reports | Own data
Vendors and agreements | Full | View, assign | View | View | Own profile
Bench and Bench Link | Full | View, submit | Full | View | —
Dashboards | All | Own + team | Bench | All | Own
Audit logs | Full | — | — | — | —

## Slide 20 

All four versions in 24 working days
A working MVP of every version, with a team of about 7 working in parallel; days 23–24 are hardening and go-live
Day 1
Day 6
Day 12
Day 18
Day 24
V1 Resume Bank
Days 1–13
Sign-in, upload, parsing
Profiles, tech stack, ATS
Search, Excel sync
V2 Vendors
Days 14–17
Vendor portal
Passive pool, email
V3 Bench
Days 18–20
Bench Link
Analytics
V4 AI Sourcing
Days 21–24
JD matching, NL search
Hardening, go-live
V1 demo: ZIP to Excel
V2 demo
V3 demo
V4 freeze
Go-live
Version 1 inside its 13 days
Day 1–2
Setup, sign-in gate, roles
Day 3–4
Upload, ZIP, text, previews
Day 5–6
AI parsing, accuracy check
Day 7–9
Profiles, tech stack, ATS, duplicates
Day 10–11
Search, Excel import
Day 12–13
Excel write-back, demo, fixes
20

## Slide 21 

Day by day, days 1–12
Building Version 1; each day ends with a working, demoable result
Day
Focus
Done when
1
Kick-off, repo, CI, Docker, schema, design system; receive Excel + 100 resumes
App runs for every developer
2
Sign-in gate (email OTP + authenticator), 5 roles, app shell, S3 storage
Nothing opens without sign-in
3
Upload API + screen: multi-file, ZIP, validation, virus scan, progress
100-file ZIP uploads
4
Text extraction (PDF, DOCX, DOC, TXT), previews, history; Excel inspection
Every sample shows text + preview
5
AI parsing: regex + LLM schema, skills dictionary, candidates created
ZIP becomes candidate records
6
Experience calc, confidence, review screen; accuracy on test set
Accuracy report on 100 resumes
7
Profiles: tabs, 13 statuses, notes, activity, versions, download
Full profile per candidate
8
Tech stack card and ATS score with fix list
Visible on profile + search
9
Duplicate detection, review queue, merge screen
Sample duplicates caught
10
Search: Boolean parser, filters, facets, results, sorting, paging
Boolean search across all records
11
Saved searches, shortlist, compare, export; Excel import + mapping + dry run
Your workbook maps cleanly
12
Excel write-back: extract → check → update or add; backups; dashboard
V1 demo: ZIP to updated Excel
21
Day | Focus | Done when
1 | Kick-off, repo, CI, Docker, schema, design system; receive Excel + 100 resumes | App runs for every developer
2 | Sign-in gate (email OTP + authenticator), 5 roles, app shell, S3 storage | Nothing opens without sign-in
3 | Upload API + screen: multi-file, ZIP, validation, virus scan, progress | 100-file ZIP uploads
4 | Text extraction (PDF, DOCX, DOC, TXT), previews, history; Excel inspection | Every sample shows text + preview
5 | AI parsing: regex + LLM schema, skills dictionary, candidates created | ZIP becomes candidate records
6 | Experience calc, confidence, review screen; accuracy on test set | Accuracy report on 100 resumes
7 | Profiles: tabs, 13 statuses, notes, activity, versions, download | Full profile per candidate
8 | Tech stack card and ATS score with fix list | Visible on profile + search
9 | Duplicate detection, review queue, merge screen | Sample duplicates caught
10 | Search: Boolean parser, filters, facets, results, sorting, paging | Boolean search across all records
11 | Saved searches, shortlist, compare, export; Excel import + mapping + dry run | Your workbook maps cleanly
12 | Excel write-back: extract → check → update or add; backups; dashboard | V1 demo: ZIP to updated Excel

## Slide 22 

Day by day, days 13–24
Versions 2 to 4 and go-live; each day ends with a working, demoable result
Day
Focus
Done when
13
V1 fixes from recruiter testing; deploy to staging
V1 signed off
14
Vendors, agreements, job requirements, assign vendors
Admin manages vendors + jobs
15
Vendor portal: sign-in gate, upload, submit, isolation tests
Vendors see only their own data
16
Submissions tracking, feedback, pipeline board, vendor dashboard
Submission moves through stages
17
Passive candidates: last contact, consent, reminders; SMTP email templates
V2 demo
18
Bench records, 10 statuses, release alerts, bench import from Excel
Bench list loaded
19
Bench Link: weighted match, missing skills, submit to job
Brief's Java example ranks right
20
Bench analytics and notifications
V3 demo
21
JD upload + parsing; AI matching (keyword + semantic + weights) with reasons
JD gives ranked shortlist
22
Natural-language search, comparison, AI summaries, screening questions
V4 demo, feature freeze
23
Security pass, load test at 50k, backup restore test, bug fixing
No open critical bugs
24
Final acceptance, production deploy, recruiter training, handover
Go-live
22
Day | Focus | Done when
13 | V1 fixes from recruiter testing; deploy to staging | V1 signed off
14 | Vendors, agreements, job requirements, assign vendors | Admin manages vendors + jobs
15 | Vendor portal: sign-in gate, upload, submit, isolation tests | Vendors see only their own data
16 | Submissions tracking, feedback, pipeline board, vendor dashboard | Submission moves through stages
17 | Passive candidates: last contact, consent, reminders; SMTP email templates | V2 demo
18 | Bench records, 10 statuses, release alerts, bench import from Excel | Bench list loaded
19 | Bench Link: weighted match, missing skills, submit to job | Brief's Java example ranks right
20 | Bench analytics and notifications | V3 demo
21 | JD upload + parsing; AI matching (keyword + semantic + weights) with reasons | JD gives ranked shortlist
22 | Natural-language search, comparison, AI summaries, screening questions | V4 demo, feature freeze
23 | Security pass, load test at 50k, backup restore test, bug fixing | No open critical bugs
24 | Final acceptance, production deploy, recruiter training, handover | Go-live

## Slide 23 

What fits in 24 days, and what waits until after launch
Every feature works at go-live; depth and scale come in the weeks after
Area
Built in 24 days
After launch
Architecture
One modular app, same module boundaries
Split into microservices
Hosting
Docker on one cloud VM, managed DB, backups
Kubernetes, autoscaling
Sign-in
Sign-in gate, email OTP + authenticator, 5 roles
SSO, SMS OTP, passkeys
Parsing
Bulk + ZIP, AI parsing, tech stack, ATS score
Scanned-resume OCR quality, tuning
Excel
Map, extract → check → update/add, backups
OneDrive / Google Sheets live sync
Search
Boolean, filters, facets, saved, export
OpenSearch beyond ~100k
Vendors + bench
Portal, isolation, Bench Link, alerts
Rating automation, trend reports
AI sourcing
JD matching, NL search, compare, summaries
Agent framework, cost dashboard
Security
OWASP checks, scanning, audit, encryption
External penetration test
This needs
Team of about 7 from day 1
Lead, 2 backend, 2 frontend, 1 AI/Excel, 1 QA/DevOps, with AI coding tools
 
Inputs on day 1
Excel file, 100 resumes, AI key, cloud + SMTP accounts
 
Same-day decisions
A product owner accepts each demo
 
With 2–3 developers
V1 + basic vendors in 24 days; rest in 4–6 more weeks
23
Area | Built in 24 days | After launch
Architecture | One modular app, same module boundaries | Split into microservices
Hosting | Docker on one cloud VM, managed DB, backups | Kubernetes, autoscaling
Sign-in | Sign-in gate, email OTP + authenticator, 5 roles | SSO, SMS OTP, passkeys
Parsing | Bulk + ZIP, AI parsing, tech stack, ATS score | Scanned-resume OCR quality, tuning
Excel | Map, extract → check → update/add, backups | OneDrive / Google Sheets live sync
Search | Boolean, filters, facets, saved, export | OpenSearch beyond ~100k
Vendors + bench | Portal, isolation, Bench Link, alerts | Rating automation, trend reports
AI sourcing | JD matching, NL search, compare, summaries | Agent framework, cost dashboard
Security | OWASP checks, scanning, audit, encryption | External penetration test

## Slide 24 

What we need from you to start
Day 1 starts as soon as these four are in hand
1
Your existing Excel file
or a copy with dummy values, same structure
2
50–200 sample resumes
to measure parsing accuracy
3
AI provider + hosting
which provider, cloud or on-premise
4
Volumes
resumes per month, recruiter and vendor users
