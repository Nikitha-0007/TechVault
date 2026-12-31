# TechVault | Local development

## Try the local workspace

Run Start-Review.cmd and keep the terminal open. Use its temporary address and credentials in a private Edge window. Upload the generated review.zip to populate the empty queue. Approve the sample, then use Overview to open a stage, Discovery to compare candidates and Operations to review Excel changes. Help center has searchable instructions. Press Ctrl+C in the terminal to end the session.

Start-TechVault.cmd opens the persistent local pilot. The previews in docs/techvault-overview.png, docs/techvault-mobile.png and docs/techvault-signin.png use synthetic data.

See the [release checklist](docs/RELEASE-CHECKLIST.md) for the three open criteria. Use Start-Review.cmd for a disposable recruiter session. Keep the [blank label template](docs/resume-labels.csv) empty in the source tree and fill a private copy elsewhere.

[Candidate 360, local model and benchmarks](docs/cycle4.md) · [Security setup, evidence and limitations](docs/cycle3.md) · [Previous intake setup](docs/cycle2.md)

[Version 1 verification and remaining work](docs/RESUME-HERE.md). Phases A through C are under review and development. Use synthetic records only. No production deployment or external messaging. Local inference is enabled.

- [Design, decisions, data model, risks and gates](docs/design.md)
- [59 Phase 1 criteria and supporting checks](docs/phase1-acceptance.csv)
- [86-row backlog and traceability matrix](docs/backlog.csv)
- [Slide text, table rows and chart values](docs/reference.md)
- [Generated local API contract](docs/openapi.json)

## Excel on this laptop

See [Excel field and update policies](docs/RESUME-HERE.md#excel-update-policies). Use the [Leads copy workflow](docs/RESUME-HERE.md#confirmed-tracker-layout) for the confirmed recruitment tracker. Review changes before downloading. Keep external content disabled in Excel.

## Run in PowerShell

From this directory using Python 3.11, provision one account on the first run. Choose Recruiter to test candidate entry. Use a unique test password and a fictional email. Provision again only for a different email. Users sharing an organization ID share records.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# First use only. Preserve this key securely for subsequent runs.
if (-not $env:TECHVAULT_KEY) {
    $env:TECHVAULT_KEY = .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
}
.\.venv\Scripts\python.exe main.py
$worker = Start-Process -FilePath .\.venv\Scripts\python.exe -ArgumentList 'worker.py' -WindowStyle Hidden -PassThru
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --no-access-log
~~~

Open http://127.0.0.1:8000/ and enter the code printed in that terminal within five minutes. Use Add a candidate, search by name or email and sign out everywhere. Stop with Ctrl+C. Use the numeric host. Keep access logs disabled because searches may contain contact details. The terminal simulates delivery and provides no independent second factor.

Stop the worker with `Stop-Process -Id $worker.Id` after the server exits. The key must be identical for API and worker and retained across restarts. A newly generated key cannot decrypt an existing database. Back up before running migrations. See [security setup](docs/cycle3.md) for scanner and mail configuration.

Install requirements-test.txt for verification. Run `python -m unittest -v` and `node --check app.js`. The optional archive uses TV_S3_BUCKET and TV_S3_ENDPOINT, requires versioning, and should remain disabled for local development.

## Existing installations

Back up first and run `python main.py migrate` with the schema owner before starting the application. Review [migration 011 and search limitations](docs/RESUME-HERE.md). SQLite needs FTS5. For local benchmarks use `python check_concurrent.py` and set TV_TEST_SIZE to 500000 before running `python check_load.py`. The latter builds and optimizes a temporary index before timing requests.

## Checking authorized release samples

Use a dedicated private folder outside the repository. Store a UTF-8 manifest alongside the approved files. This example shows the required structure with synthetic values.

```json
{
  "approved": true,
  "tracker": "tracker.xlsx",
  "sheet_index": 0,
  "resumes": [{
    "file": "sample.docx",
    "consented": true,
    "expected": {
      "name": "Anonymous Person",
      "company": "Example Labs",
      "email": "person@example.org",
      "phone": "+1 415 555 0139",
      "skills": ["Python"]
    }
  }]
}
```

Only declare approvals and consent actually obtained. Supply independently reviewed labels. Use null for an absent scalar and an empty list for no skills. Configure local clamd or set TV_SCAN_ENGINE to defender on Windows. Run `python check_evidence.py path/to/manifest.json`. Either input group can be omitted for an individual check. Files must stay inside the manifest directory. The checker scans inputs, works on workbook copies in memory and reports aggregate counts. Sheet numbering begins at zero. Run once per applicable sheet.

A corpus needs at least 100 distinct files. The checker measures accuracy on populated labels and reports false fills separately. Thresholds are 90% for name and employer, 98% for email and phone, and 85% for skill micro-F1. A successful run covers only supplied inputs. Recruiter review of workbook semantics, representativeness and staging remains necessary.

On Windows with desktop Excel and the test environment activated, run `.\check_excel_native.ps1` from the project root for an isolated synthetic table and formula check.

## ATS, resume bank and sourcing extension

TechVault now includes an AI-assisted recruitment layer on top of the existing résumé bank (nothing was replaced). In the sidebar, **Recruitment** adds:
Dashboard, Candidate database, Job requirements, Matching, Pipeline, Shortlist, External sourcing, Excel workbook and (admins) System status.

* Upload PDF/DOC/DOCX/TXT/RTF/ZIP and (with Tesseract installed) scanned PDFs and images; duplicates are detected by content fingerprint; failed files can be retried and files awaiting review reprocessed.
* Paste a job description → rules (and an optional local Qwen model) extract requirements → recruiter reviews and saves (versioned) → ranked, explainable matches
  (default weights Skills 35 / Experience 25 / Role 15 / Education 10 / Projects 10 / Certifications 5, admin-configurable). Missing data is never scored as a mismatch.
* Master Excel workbook sync is append-only, versioned and recoverable. **No real workbook has been supplied; a synthetic one is available and clearly labelled.**
* External sourcing never scrapes: LinkedIn/Naukri show "Partner Access Required" plus official search links, Internshala/Wellfound "Not Supported"; a generic licensed-provider API connector and manual import exist.

Read next: `ARCHITECTURE.md`, `API_DOCUMENTATION.md`, `DEPLOYMENT_GUIDE.md`, `TESTING_GUIDE.md`, `MODEL_CONFIGURATION.md`, `docs/EXTERNAL_SOURCING.md`, and
`TECHVAULT_FINAL_IMPLEMENTATION_REPORT.md` (what is verified and what is not). Configuration: `.env.example`.
