# TechVault Phase 1 verification

## Try the local workspace

Run Start-Review.cmd and keep the terminal open. Use its temporary address and credentials in a private Edge window. Upload the generated review.zip to populate the empty queue. Approve the sample, then use Overview to open a stage, Discovery to compare candidates and Operations to review Excel changes. Help center has searchable instructions. Press Ctrl+C in the terminal to end the session.

Start-TechVault.cmd opens the persistent local pilot. The previews in docs/techvault-overview.png, docs/techvault-mobile.png and docs/techvault-signin.png use synthetic data.

See the [release checklist](RELEASE-CHECKLIST.md) for the three open criteria. Use Start-Review.cmd for a disposable recruiter session. Keep the [blank label template](resume-labels.csv) empty in the source tree and fill a private copy elsewhere.

Phase 1 remains open. The [acceptance review](phase1-acceptance.csv) covers 59 criteria across A, B and C. There are 56 local passes, two partial results and one unverified sign-off. The [development tracker](backlog.csv) lists 54 ready for review and five in testing. Workflow status and acceptance evidence measure different things.

Local passes apply under the recorded conditions and can include synthetic fixtures. Synthetic-only results identify criteria where a real workbook or independent data is essential. Run python check_acceptance.py to reconcile both files and verify test references. This does not rerun tests or confer acceptance.

## Latest laptop checks

The three open criteria have new local evidence. The existing four resumes matched four tracker rows by unique email. Three normalized phone values agreed and the fourth had a possible extra dialing prefix. Two names differed even after checking punctuation and word order. These are cross-checks against a working tracker, not independently labeled accuracy measurements. No identities were merged or changed.

The disposable review workflow passed again, including rejected login codes, anonymous requests, invalid and repeated approval attempts and a denied download after logout. The pilot now checks encrypted audit history against a last-batch reference and runs periodic backups. See [local audit verification](RELEASE-CHECKLIST.md#local-audit-backup) for the standalone check and limits.

## Excel update policies

Use **Preserve Leads format** for the original tracker. Keep mobile and source fill-only. To change occupied fields, select the applicable columns and **Review existing skills, CTC, notice period and experience**. The preview starts with **Keep existing** for each difference. Merge skills or confirm newer values only after checking the source. Run the preview again and approve the copy. The application cannot infer the date of a manual Excel edit. Numeric cells accept compatible numeric replacements. Unsupported cells are skipped. No original file is overwritten.

For additional fields, select candidates in search and choose **Export candidate details** as an Admin or Recruiter. This separate 26-column workbook keeps the Leads layout intact. Keep the **TechVault Details** sheet name, headers and identity fields. Upload it under **Excel tracker** with Leads mode unchecked. The browser selects **Sync selected rows only**. Review conflicts, repeat the dry run after decisions and approve a new copy. Keep the two workbooks together in approved storage. The app recognizes a renamed sheet by the full original header set. Do not change both the sheet name and the headers.

| Field group | Details workbook behavior |
| --- | --- |
| First and last names, education, profile links | Fill blanks and retain manual entries. Name splitting uses the first token and remainder. |
| Email and phone | Retain primary values and use free alternate slots. A changed email requires a unique secondary match, matching name and confirmation. |
| Location, experience, employer, title, CTC and notice | Review each difference before accepting a newer value. |
| Skills and stack | Add missing terms once, ignoring case. |
| Score, resume file and upload date | Refresh from available bank values. |

All four supplied resumes passed an unchanged details round trip. Controlled edits on temporary copies tested all eleven rule groups. The results cover the original supported columns and the separate details workbook. They do not establish real-world parser accuracy or recruiter acceptance. Edge verified export, score refresh, selected-row isolation and a reviewed skill merge. The original tracker has no separate fields for several of these values.

## Confirmed tracker layout

RName means candidate name and Contact means mobile. The offline tools require these headers in C and D and Email in E. They never follow workbook links. In the browser select **Excel tracker**, choose the workbook, check **Preserve Leads format** and click **Scan and inspect**. Mobile is selected initially. Optional fields include source, current and expected CTC, skills, notice period and experience. Choose only fields you want to fill. Click **Preview Leads copy**, review the row references and proposed values, then **Approve Leads copy** and download. Workbook history retains an encrypted original and output. Use the updated copy as the source next time.

This is a one-way update from approved bank records to existing table rows. It requires a matching name and unique email. The row label uses the worksheet XML part number. It skips merged, linked and formula cells. Table boundaries stay fixed. Existing values are retained by default. Conflicts need human review. Keep external content disabled. Existing hyperlinks are preserved. Repacking may change ZIP compression. The browser test verified every decompressed part against the expected single-cell change.

The isolated Edge test used a generated ZIP, the live local queue and a simulated approval with one matching identity from the tracker. Temporary database and download files were discarded. No candidate data was included in release artifacts. The supplied ZIP separately yielded two conflicts and two unchanged matches. An in-memory trial used fictional values on 2340 eligible identities and filled seven blank cells across five non-mobile fields. No source blank qualified. All seven fields passed the synthetic test.

The audit operator can check a trusted saved receipt with `python audit_retention.py --verify-receipt receipt.json`. This reads the specified version and compares it to the live audit ledger. Save receipts separately from the data and keys. Only simulated object storage has been verified.

From the project root in PowerShell run the following with approved local paths.

```powershell
$env:TV_SCAN_ENGINE = 'defender'
.\.local\release-env\Scripts\python.exe leads_match.py "tracker.xlsx" "profiles.zip"
.\.local\release-env\Scripts\python.exe leads_copy.py "tracker.xlsx"
```

The first command prints aggregate matches only. The second prompts privately for reviewed name, email and mobile. It writes a new .review.xlsx beside the original only for an eligible blank. It refuses an existing destination. Keep copies in approved storage. Existing external links remain in the file. Leave external content disabled. No candidate rows are added and no formulas are recalculated. The real test used one fictional phone in memory and discarded the result.

## Laptop pilot

Run Start-TechVault.cmd on Windows. The separate local pilot uses Windows user-protected keys under %LOCALAPPDATA%\TechVault-Laptop. Keep the keys and database together on this profile. The first run prompts for organization, email, password and role. Use Recruiter for candidate workflows. Visit http://127.0.0.1:8000/ when the server starts. Login codes appear in the terminal. Stop with Ctrl+C. Terminal codes do not provide independent MFA. No personal data was loaded into the pilot.

Windows PowerShell passed the temporary account and homepage smoke test. Defender scanned the tracker, ZIP and four members. Three PDFs and one DOCX parsed. Four contained extracted name, email and phone values and three had employer values. Independent accuracy labels are missing. Run table_preview.py with the workbook path and TV_SCAN_ENGINE set to defender for metadata only.

## Earlier local verification

A fresh Windows Python 3.11 environment passed pip check. Of 52 automated tests, 50 passed locally with SQLite and the two PostgreSQL-only tests passed separately on temporary PostgreSQL. Three targeted PostgreSQL tests also passed for tracker sync, runtime permissions and workbench behavior. See [test results](verification.json).

Desktop Excel opened the synthetic table, confirmed its expanded range and filter, calculated the new formula as 51 and preserved the manual entry. Complex tables with totals or calculated columns require separate review. The [Defender-scanned example](evidence-demo.json) exercised a synthetic tracker and one generated resume. Repeating sync produced two unchanged records. The example fails the minimum sample count. See [sample verification instructions](../README.md#checking-authorized-release-samples).

## Release evidence still required

- TV-002 needs an independently labeled, consented representative resume corpus. The supplied DOCX is excluded from this archive. The [additional benchmark](fresh.json) used 100 generated examples. The hybrid parser matched all four fields and 300 expected skill mentions. Rules alone matched 60 names and 80 employers. Earlier mixed-format tuning data achieved 90.22 percent employer accuracy and 92.86 percent skill F1. Neither establishes real-world accuracy.
- TV-044 passed for the confirmed single Windows laptop. TV-056 passed automated staging on this laptop and awaits the owner’s personal acceptance. TV-077 has a local encrypted audit backup. External retention is deferred. No external deployment or live cloud write was performed.

## New operating controls

- The [six-format test](document-roundtrip.json) used live Defender, linked six versions, compared every original byte and checked extracted PDF text. Preview uses up to 12,000 extracted characters. It does not preserve source layout or all scripts. The legacy DOC check needs a synthetic Word 97 document in .local/synthetic-legacy.doc containing fixture@example.org.
- check_scanner.py runs a disposable clamd bound to loopback. Live ClamAV 1.5.5 accepted the clean file, rejected a harmless custom QA signature before parsing and failed closed on outage. This establishes worker behavior with a real scanner. Production malware signature coverage and flagged Defender responses remain unverified. The [official archive](https://www.clamav.net/downloads) had SHA-256 90169f5e551010bfbd0208b50d9b2fa8988ef396cccbd46b0cc8cae03e22a4a4. GnuPG reported a good signature against the [published Talos key](https://docs.clamav.net/manual/Installing.html) in an isolated keyring without independent trust certification.
- Bench and active vendor uploads now traverse the parser worker. Inactive vendor uploads are rejected on processing. Duplicate review uses normalized skills and taxonomy group vectors with surname and initial matching. Suggestions require human review.
- POST /v1/transfers issues a five-minute upload ticket bound to the organization, user, file size and SHA-256. A client sends the complete body to the signed PUT URL with the returned headers and exact content length, then posts the ticket to /v1/transfers/complete. A separate private TV_S3_QUARANTINE bucket must enforce short lifecycle cleanup. Keep quarantine objects inaccessible to readers. Normal scanning follows completion. The browser uses the local API upload path. Signing, checksum enforcement and encrypted version retrieval were tested with simulated S3. Live S3 transfer remains unverified.
- audit_retention.py is an operator-only export for a dedicated database. It needs a stable TV_AUDIT_KEY and TECHVAULT_KEY, audit read access and a separate TV_AUDIT_BUCKET with default Object Lock retention. Review scope and retention policy before authorizing a write. It exports all organizations and rejects unsigned or modified history. The explicit --retain operation verifies the retained object version and returns a receipt. A simulation verified retention metadata and missing-event detection. Retained snapshots and key material need separate access controls.

## Search measurements

| Synthetic SQLite workload | Earlier result | Latest result |
| --- | ---: | ---: |
| 500,000 candidates, first Boolean query | 21,588 ms | 178 ms |
| Same query, repeated p95 | 42 ms | 35 ms |
| 50 sessions, first wave p95 | 2,773 ms | 420 ms |
| 50 sessions, repeated wave p95 | 1,523 ms | 404 ms |

See [single-session timings](search-500000.json) and [concurrent timings](concurrent.json). The large test uses check_load.py with TV_TEST_SIZE=500000 and optimizes the FTS index after seeding. Initial setup and index build time are excluded. The first query uses a fresh application cache, with no attempt to flush OS caches. Repeated p95 uses 20 identical requests. The concurrent test runs 50 synthetic authenticated sessions across two organizations sharing 50,000 records. It checks every returned page for organization isolation. Both tests run in-process and exclude network and login time.

SQLite FTS5 indexes only already-readable candidate fields. Enriched records still use decrypted in-process evaluation. The indexed path handles single-word Boolean terms with creation-time sorting. Phrase, punctuation, field filters, deep offsets and other sort orders can use the original full evaluation. PostgreSQL uses the original search path. The performance target remains unverified for large enriched datasets, varied uncached queries and production infrastructure.

The parity check compared indexed results with full evaluation for Unicode case folding, NOT and OR expressions, pages, profile edits, blocked records and merged records. A 30-day-old merge could be reversed. Shared SQLite connections are released after overlapping transactions finish.

## Security and functional evidence

- PostgreSQL passed all 46 tests in its run, including supplemental local checks. Two subsequent tests cover profile audit attribution and proposal scope. See the latest run counts in [verification results](verification.json). The Starlette adapter emitted a deprecation warning for httpx.
- test_permissions.py checks the entry gates for 48 protected operations against anonymous sessions and each built-in role. Allowed requests can reach business validation on missing fixtures. These 288 checks do not exhaust every resource or payload. Functional tests separately cover selected successful operations and denials.
- Admins can maintain agreements, recruiter teams and Bench assignments. Recruiter dashboard totals use explicit nonempty team membership and own records. Staff bank search remains organization-wide. Vendor access uses a separate workspace. Active agreements permit intake and owner name edits. New vendor profiles require staff review. Expiry hides assigned jobs and blocks submissions and edits. Prior owned approved records remain viewable and exportable.
- Admin deletion requires an archived profile, current revision and typed name confirmation. It rejects linked duplicates and external archive references. It removes the live candidate, local linked uploads, profile history and shortlist references. Independent audit records, original ZIP files, workbook copies, backups and other retained artifacts can remain. This is not a complete privacy erasure workflow. Deletion tests ran only on synthetic databases.
- Edge passed internal intake, profile edits, workbook conflicts, taxonomy, audit, assignment panels, vendor login and hidden inactive uploads. HTTPS, secure cookies, STARTTLS OTP, recovery, revocation and encrypted SQLite restore passed. check_pipeline.py passed live clean Defender ZIP intake to reviewed profile, archive and restore search invalidation, and synchronized workbook copy with original bytes retained.
- The parser withholds detected instruction-like text from the models and retains the original preview and source offsets. This is a heuristic. The local generator contract uses simulated replies. Prior [experience results](experience.json) cover 100 synthetic profiles including 44 overlapping histories. The [mixed benchmark](mixed.json) is tuning evidence only.

## Upgrade and outstanding work

Back up the database and key before migration. Run python main.py migrate as the schema owner before starting the API or worker. SQLite requires FTS5 and generated columns. WAL files must be included in a consistent backup or use the SQLite backup API. Use application connections for candidate writes because triggers use the registered tv_tokens function. Existing PostgreSQL installations need migration 011 and the new grants for tables introduced in 011 plus the deletion grants at the end of api_role.sql. Review those privileges with the database owner. The complete role creation script is for new installations. No existing user database was migrated.


For a dedicated Compose deployment set independent random hex credentials PG_PASSWORD, TV_API_PASSWORD and TV_WORKER_PASSWORD and supply TECHVAULT_KEY securely. Use 48 hex characters per database password. The owner runs deploy_roles.py and provisions tv_service and tv_processor. It updates those role credentials on subsequent runs. The API and queue worker use separate non-owner logins. The temporary PostgreSQL test checked actual queue processing and denied worker reads of account secrets and candidate rows. The local Compose template is a development configuration. Review HTTPS, mail, signing, private object storage, access controls, accessibility and representative production loads before release.
