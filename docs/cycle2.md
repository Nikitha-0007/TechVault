# Cycle 2 | Authentication, persistence and intake

**Release decision** — Phase A remains open. Phase B work is isolated development with synthetic fixtures. No production rollout or acceptance.

## Local setup

Install requirements.txt in the virtual environment. Set TECHVAULT_DATABASE to a dedicated postgresql:// connection or omit for SQLite. Run python main.py migrate before updating an existing installation. Back up first. Migration 002 adds factors, uploads and indexes. Both databases track schema_history. Keep candidate data and filenames synthetic.

Generate a Fernet key once per disposable environment and keep the same key for API and worker. For example in PowerShell with the virtual environment activated

~~~powershell
$env:TECHVAULT_KEY = python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
python main.py migrate
python main.py
python main.py enroll
python -m uvicorn main:app --host 127.0.0.1 --no-access-log
~~~

Provision once. The optional enroll command replaces the named account's factor and revokes sessions. Enter the printed secret into an authenticator using 6 digits, SHA1 and 30 seconds. Treat the seed as a password. Losing the environment key makes seeds, documents and results unreadable. Use a secret manager for persistence. Unenrolled accounts still use the development terminal. Browser challenges last five minutes, TOTP accepts only the current step and cannot be reused. Sessions expire after 15 minutes.

Run python worker.py in a second activated shell with identical database and key settings. ClamAV must listen on loopback port 3310 or a trusted private TV_SCANNER host. Do not expose the scanner publicly. For Compose set PG_PASSWORD to a unique hex secret and TECHVAULT_KEY as above. Run docker compose up --build then docker compose exec api python main.py to provision. Compose has PostgreSQL 16, migration, API, ClamAV and a constrained worker. Its YAML was parsed locally. Container startup remains unverified.

## Intake

Recruiters and administrators choose multiple files and refresh the review queue. POST /v1/uploads?name=... accepts one raw body per request. GET /v1/uploads returns the newest 150 organization records. Retry failed scans or processing with POST /v1/uploads/{id}/retry. No scan verdict means no extraction. File contents and results are encrypted. Filenames, hashes and candidate rows are plaintext. Exact duplicate bytes within an organization share one entry.

ZIP files allow 150 entries, 20 MiB aggregate expansion, 4 MiB per document and a 100x expansion ratio. Unsafe names, symlinks, encrypted members and nested archives are rejected. A corrupt member can be reported without losing siblings. Whole archive rejection can still occur at scanner or aggregate limits. Text, PDF and DOCX readers run in a timed child process. A subprocess alone does not isolate hostile documents.

Rules propose email, phone and selected skill mentions. Optional TV_LOCAL_MODEL names an already installed local Ollama model on loopback port 11434 for the native worker. Only enable an approved local model. It receives up to 16,000 characters. Only five whitelisted literal fields with character offsets survive. Matching a span does not prove semantic correctness. All results require review. No automatic candidate writes, hiring decisions or email. Model errors fall back to rules with an explicit status.

## Verification record

|Check|Observed|
|---|---|
|SQLite and PostgreSQL|13 tests passed on each. Temporary PostgreSQL reported 19.0 from the Windows embedded package. No system service installed|
|Identity|Password lockout, browser challenge binding, expiry, TOTP replay, all-device logout, five roles|
|Database|Migration reruns, forced rollback, tenant isolation, normalized duplicate email, audit entry|
|Headless Edge|Sign in with intercepted development code, create candidate, queue TXT, logout passed|
|Intake|Simulated scanner outage, retry, mixed ZIP, traversal and nested ZIP rejection, duplicate and vendor denial, encrypted storage, evidence filtering|
|Limits|100 synthetic entries unpacked and one excessive-ratio member rejected. No end-to-end throughput claim|
|Scanner protocol|Separate mocked test passed for fragmented clean reply, blocked and disconnected responses|
|Static|Node syntax, Ruff F and I checks, YAML parse passed. Broader style checks are still open|

Run python -m unittest -v for SQLite. check_pg.py uses temporary Windows PostgreSQL binaries under the home npm directory. The package was installed there by npm. Use only an empty disposable database for TV_TEST_PG. check_browser.py requires Playwright 1.66.1 and Edge. CI adds a PostgreSQL 16 check. Remote CI has not run.

## Remaining release blockers

1. Phase A needs email delivery, recovery and invitations, token rotation and idle handling, configurable permission administration, stronger throttling, tenant row policies, tamper-evident audit, production TLS and key management, design system and verified deployment pipeline. Current HTML and database sessions are interim choices.
2. Verify live scanning and restrict worker filesystem, network and memory. Add crash recovery for stuck processing rows, bounded automatic retries, quotas, object versioning, MIME validation and authorized retrieval. A failed worker can leave processing rows stuck. ZIP children currently share organization history without parent links.
3. Validate PDF and DOCX fixtures, legacy formats, model integration, 60+ attributes, confidence calibration, reviewer approval and representative accuracy. No real tracker or labelled resume corpus was used. No live model or scanner was tested.
