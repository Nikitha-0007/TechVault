# Phase 1 release checklist

## Recruiter review on this laptop

1. Close any running pilot and open Start-Review.cmd. Use a private Edge window. The terminal displays a temporary local address, test account and password. Enter the verification code shown after sign-in. Keep the terminal open.
2. Open the intake queue. Upload only the generated review.zip shown in that terminal. Use the full path in the file chooser. Refresh the queue, review Morgan Example and approve the profile.
3. Check the stage counts on Overview. In Discovery, find Morgan by name, inspect the profile and its Notes shortcut and check the skills and score. Select the candidate and choose Export candidate details.
4. Under Operations, in Excel tracker, leave Leads mode unchecked. Upload the downloaded details file. Run the dry run and verify that the unchanged record stays unchanged. Review the original backup and output. Never use the real confidential tracker during this demo.
5. Check Settings and search for export in Help center. Sign out and confirm that candidate data is unavailable. Close the private window. Press Ctrl+C in the terminal to stop the disposable session. Browser downloads remain on the laptop.

The local review uses a separate temporary database and a test login. The owner has selected this laptop as the staging environment and will perform the review personally. For acceptance, the authorized recruiter should record the checkpoint filename, reviewer role, review date, environment, outcomes of steps 1 through 5, defects and an explicit approve or reject decision. Report issues without sharing passwords, verification codes or personal data.

## Developer coverage

The offline verification kit targets 64-bit Windows and Python 3.11 available as python. Extract the entire kit into a new folder. Run Verify-Setup.cmd. This checks an isolated installation using the bundled runtime wheels and removes the temporary test environment on completion. The sole developer environment has passed. Repeat only when validating a new installation.

## Independent extraction benchmark

Use a private copy of resume-labels.csv outside the project folder. Keep the original headers. Use one row per authorized document, numbered uniquely. The four existing files can count if independently labeled and permitted. Supply 100 unique representative resumes in total. Split ZIPs into batches below 20 MB with files below 4 MB each. Use distinct filenames across batches.

- file must match the ZIP member path exactly, including subfolders and extension.
- consented must be yes only when authorized for this evaluation.
- Enter the independently verified name, email, phone and current employer in company. Keep phone numbers as text. Use a text editor or import the columns as text so Excel preserves leading zeros and plus signs.
- Separate skills with a vertical bar, for example Python|SQL|Azure. Write [absent] where a field genuinely does not appear. Leave unused rows empty apart from the sample number. Do not copy parser predictions into the answer key.

For local processing, run the following from the existing laptop workspace with approved paths.

~~~powershell
$env:TV_SCAN_ENGINE='defender'
.\.local\release-env\Scripts\python.exe check_labels.py "D:\Private\labels.csv" "D:\Private\batch1.zip" "D:\Private\batch2.zip"
~~~

The checker scans the ZIPs and documents and reports aggregate results only. Thresholds are 98% for email and phone, 90% for name and company, and 85% skill micro-F1. Missing scalar labels are reported separately. Review sample coverage before acceptance.

## Local audit backup

Cloud storage is deferred. The persistent laptop pilot saves encrypted batches under %LOCALAPPDATA%\TechVault-Laptop\audit-backup.db on startup, on normal shutdown and roughly every five minutes between worker jobs. It checks the prior batches against the signed ledger, adds new events and verifies the result. The temporary review account uses a separate disposable database. No audit information is sent to a cloud service.

Keep laptop.db, audit-backup.db and keys.dpapi together under the same Windows profile. If verification fails, preserve all three for diagnosis. An interrupted session may leave the latest changes unarchived until the next launch. These local files share the laptop's failure risks. The pilot stores a protected reference to the last archived batch in the source database. With this reference intact, a missing archive or lost tail is detected. Simultaneous rollback or loss of both copies can go undetected. This does not provide independent immutable retention.

Run Verify-Audit.cmd to read and validate the encrypted archive under the original Windows profile without opening the live database. This checks the surviving chain and signatures only. The pilot backup process also checks completeness against the database. An unused pilot with no saved events has no archive to verify.

## Optional future external retention

Use a dedicated approved versioned S3 or compatible bucket with Object Lock, default retention of at least 365 days, and a separate audit test database. Configure TV_AUDIT_BUCKET, region and credentials locally with an authorized operator. Use TV_S3_ENDPOINT for an approved compatible HTTPS service. Keep database and signing keys local. Never paste credentials into chat.

The operator can run python audit_retention.py --preflight to read policy settings. An actual retention test needs explicit authorization for an encrypted write that may be undeletable for a year. The --retain command encrypts the entire configured ledger, including all organizations. Use a synthetic-only ledger for the test. Retain the JSON receipt privately, then run python audit_retention.py --verify-receipt receipt.json with the matching keys and database. Record the verified count, expiry and test result. A successful policy check alone does not prove a write or recovery.


## Recruiter workflow checks

- Use two synthetic profiles in Discovery. Choose a stage, select both profiles and compare their skills, location and ATS résumé quality. Remove the stage filter and confirm the selection stays intact.
- Save a shortlist and reopen it from Overview. Open a name in the comparison and review Candidate 360. Check the job reference suggestions against open jobs in Operations.
- Drop an empty file into the intake area. Confirm the warning and clear the file. Select a valid sample and confirm processing in the queue after transfer.
- Load recent audit activity in Settings and filter by action. Clear the filter to restore the loaded events.


## Button feedback

- In Discovery, choose Compare selected with no selection. Follow the message to a profile checkbox or the search box.
- Cancel Save search with Escape and confirm the saved list is unchanged. Save a named shortlist and confirm that the success message appears.
- Review the candidate name before linking a résumé. Check the change counts before applying an Excel preview. Cancel to keep reviewing or confirm to proceed.

## Search other websites

Enter sample keywords in the top search, Candidate bank or Discovery. Choose Search sites, review the keywords and optional location, then choose a destination. LinkedIn People and Google receive the terms in the URL when opened. The public web search covers indexed LinkedIn and Wellfound profiles. For Naukri, use Copy keywords, open the recruiter site and paste into Resdex. Use your own recruiter account directly on the site. Avoid private contact details and confidential searches. External profiles are not imported. The regular search button still runs locally.
