# RAG development tracker
Step 7 passed locally with synthetic data. Run .\rag\check.ps1 from PowerShell on this laptop as the Windows user who created the cluster. Tests add isolated fixtures to rag_test and start temporary FastAPI and Ollama processes. PostgreSQL stays on loopback port 55461. Windows-protected connection secrets are under .local\pg16. Do not publish that directory.

- PostgreSQL 16.16 and pgvector 1.0.0 installed. Added rag/schema.sql after public schema migrations and api_role.sql.
- Fixed the ingestion cursor registration order for NumPy embeddings. Corrected the test fixture revision.
- Passed password and TOTP, cookie sessions, anonymous, expired and Vendor denial, candidate allowlist, cross-organization and blocked candidate checks.
- Passed Windows Defender clean scans, PDF and DOCX extraction, hash reuse, changed version and reactivation, hybrid search, query vector caching and metadata filters.
- Verified 20 distinct chunks across nine candidates and five local Qwen answers. Verified 66.67 and 33.33 percent coverage, missing evidence and exact quote offsets in the two-candidate run.
- Passed live Edge upload, question, JD, filters, citations and 375px layout.
- Scope excludes existing SQLite data, migration of personal accounts, real resume accuracy benchmarks and production load testing. Scores measure term coverage.
## Live laptop migration
- The new PostgreSQL 16 cluster listens on loopback port 55462. The synthetic cluster uses 55461.
- Verified 351 rows across 32 tables, including the original account credentials, 149 signed audit events and all 15 upload hashes. The original SQLite bank, sealed keys and archive were retained separately under PG16\Original in the protected data folder. The SQLite-only full-text index was empty and was not imported.
- Three linked PDFs indexed into 35 chunks. Ten pending uploads remain in review. Two ZIP sources retained. External download archives were not imported.
- Real-bank check with 14 technology queries found 16 true positives, zero false positives and zero false negatives against literal full-text terms. First result correct for 11 of 11 positive queries. All 16 Qwen citations were exact substrings of their respective PDFs. This is a small term benchmark, not human-labeled job fit.
- Standard launcher uses PostgreSQL. The login page responded successfully. Personal sign-in requires the existing password and a fresh code. Keep the sign-in console open. Do not resume writes to the legacy SQLite snapshot.
## Resumes.zip migration in progress
Pre-import PostgreSQL backup checked. Source contains 229 inner ZIPs, 114 exact duplicates, 13 outside the size limit and 2,844 distinct in-limit documents. All 15 Defender batches passed. Only verified clean bytes are eligible for import. Existing records will be preserved.
## Resumes.zip extraction checks
- 2,801 readable files out of 2,844 in-limit, distinct files. 43 unreadable, 13 with possible embedded instructions among readable files. Defender confirmed clean for all batches.
- 88,983 extracted values matched their original text offsets. This verifies provenance only.
- First extracted value agreed with a separate, normalized explicit-label check for 507/509 emails, 522/524 phones, 90/96 names, 81/92 designations and 7/8 current companies. These subsets overlap the extractor's input and are not independent human annotations. The company subset is especially small.
- Field coverage before deduplication was 2,569 emails, 2,593 phones, 2,254 names, 1,665 companies and 1,081 designations. 1,075 of 1,690 comparable names appeared in normalized filenames. A missing filename match does not establish an error.
- Matched names and email evidence permit a new profile. Uncertain identities are marked Pending Review or retained in the review queue. No existing candidate is overwritten.
- The source inventory reconciled to 2,844 unique in-limit hashes in PostgreSQL. 12 were already present. The import created 2,513 profiles, including 1,185 pending identity review. Existing candidates were preserved.
- 253 provisional names were recovered only when header text, email and filename agreed. Those profiles still require review. No address, filename or private résumé text is recorded in this report.
- Live development progress is recorded in BANK_PROGRESS.md. Interim RAG checks passed for Python, Java, Azure, PostgreSQL and Docker.
# Resumes.zip live import completed

- 229 nested archives, 114 repeated files skipped and 13 files outside the 4 MiB intake limit left in the source. No original files or existing candidate accounts were removed.
- 2,844 unique in-limit uploads accounted for by SHA-256. 2,832 new encrypted uploads and 12 existing. 43 unreadable files retained as failed uploads. All 2,801 readable records have stored extraction results.
- 2,515 linked source documents including two already linked. 2,513 new profiles, of which 1,185 are pending review. 253 names recovered with corroboration, 622 remain placeholders.
- 286 readable uploads retained for review. These comprise 10 previous reviews, 34 duplicate texts, 28 shared emails, 3 shared phones, 49 multiple email cases, 149 with insufficient evidence and 13 instruction warnings. No distinct original was discarded.
- Whole live bank verified with 2,516 active profiles accessible through admin row security and 29,203 valid 384-dimensional chunks. No missing linked document. No repeated non-null email after normalization. Five live technology searches returned verified Qwen citations.
- All 89,001 final field positions matched the source. Two pre-existing DOCX files required their original whitespace convention. Source position is not semantic accuracy. See TESTING.md for label checks and sample sizes.
- 8,268 audit events verified. Pre-import and post-import dumps saved in the protected PG16 folder on D. Temporary document copies and vector cache removed after verification. The bank scripts are one-time migration tools, not scheduled jobs.
## Admin name review
Candidate search now includes Review candidate names. The queue prioritizes missing names, supports skipping and shows the first indexed excerpt. Saving checks the profile revision and document ID, audits the prior name in encrypted history and preserves the profile state. Synthetic PostgreSQL tests covered admin authorization, blocked and inaccessible candidates, skip, stale submissions and duplicate confirmation. Edge passed the mobile confirmation flow with simulated data. No live names were changed in this release.

## Local identity extraction v3
- The live pass recovered 214 of 622 missing names. 92 recovered profiles moved to New and 122 remained Pending Review. Another 331 profiles already had corroborated names and moved to New. The 423 status changes overlap the 214 name recoveries.
- Final counts verified in PostgreSQL were 762 pending profiles including 408 missing names. All 2,516 candidate records and 2,516 active RAG documents remained available.
- Checked all 214 inserted name spans against the saved résumé and all 331 unchanged names against encrypted prior values. These checks establish source support, not human verification. No profile was marked Verified.
- Among existing non-pending names, header and contact matches agreed on 941 of 943 comparisons supported by filename and email, 101 of 101 full email matches, and 245 of 245 model-supported matches. These records are previously extracted names, not independent ground truth. Filename-only placeholder recoveries stayed pending. Weak and split-line suggestions were excluded.
- A protected pre-change dump is stored in the PG16 folder. All changes have encrypted prior-value events. Audit backup checked. Review remaining names through Candidate search > Review candidate names.
- The batch resolver in rag/resolve_names.py defaults to preview. It skips manual changes, newer versions, blocks, merged records and changed revisions. Repeated imports do not automatically run this batch.

## Local identity extraction v4
- Added rag/identity4.py for batch review of active résumé headers, explicit name labels and signature lines. Uses the existing local layout model, contact evidence and normalized filename matching. Single-token and ambiguous proposals were excluded.
- Recovered 72 of 408 placeholders. Of these, 39 moved to New and 33 stayed pending. Another 74 previously named profiles moved to New, giving 113 total transitions out of Pending Review. No profile was marked Verified.
- Final PostgreSQL counts were 336 missing names within 649 pending profiles and 2,516 active searchable documents. All 72 name spans matched the corresponding résumé chunks. All 74 previously named candidates retained their names.
- The comparison group had 1,331 previously extracted profiles. 1,088 produced suggestions, with 1,072 normalized agreements and 16 differences. This measures agreement with prior extractions, not independently verified identity accuracy. Conflicting existing names were not replaced.
- The protected pre-change backup is in PG16 under before-identity4. The encrypted audit archive verified 8,977 events. This pass is a batch operation. Run without --apply to preview.
## Website database view
- Added /database for the signed-in administrator with a workspace link and navigation from candidate search. The PostgreSQL read-only count returned 2,516 unique available candidates and 37 public/RAG tables. Table definitions are read-only.
- Added paging, sorting, text and skill search, status, location, years and missing-name filters. Profile edits update the candidate, encrypted corrections, status, tags and applicable RAG filter metadata in a transaction. Original files and quoted chunks are preserved.
- Synthetic PostgreSQL and Edge checks passed for restricted access, pagination, filters, saving, reload persistence, stale edits, table search and a narrow viewport. The live database was checked without editing any candidate. Anonymous schema access returned 401 after the restart.

## Candidate database and search enhancements
- Added quick filters, tag search, direct pagination, profile links, version downloads, recent activity and closing evidence for name review.
- Ranked candidates now include profile details and side-by-side comparison with links to source quotes. Search uploads archive encrypted originals together with indexing, reuse identical versions and reject cross-candidate duplicates. Previously missing originals cannot be restored from extracted text.
- Isolated tests passed for database editing and filters, name review, authentication and permissions, scanned uploads, original downloads, duplicates, version reactivation, hybrid ranking and citations. Edge verified comparison links, upload, question and JD search, and mobile layout.
- Live read-only check found 2,516 profiles, 649 pending review and 336 with unverified names. Counts can overlap. Both pages returned HTTP 200 and unauthenticated database access returned 401. No live profile edits during testing.

## 2026-12-30 | Local identity extraction v5
- The offline batch now handles wrapped names, PDF letter spacing, reverse order and initials. It cross-checks local model output, header spans, export filename and contact evidence. Run python -m rag.identity5 under the laptop worker configuration for preview. Writes require --apply. This pass does not change the interactive upload parser.
- Of 2,516 profiles, placeholders fell from 336 to 294 and Pending Review from 649 to 559. Recovered 42 names. Twelve moved to New and 30 remain pending, including 20 single names. Another 78 moved to New without changing their names. None marked Verified. Conflicts and incomplete evidence remain for review.
- Five synthetic test groups passed. Comparison with existing extracted names gave 1,238 normalized matches and 3 differences. This is agreement with previous extraction, not independently measured accuracy. All 42 new names matched indexed source spans ignoring whitespace. Confirmed all 78 retained names, 120 encrypted history events, and an empty repeat preview.
- Checked pre-change archive before-identity5-20261230133246.dump in the protected PG16 folder. Laptop audit backup verified 9,139 events. Verification command under application permissions is python -m rag.verify_identity5.

## Phase 1 profile extraction v6 paused by request
- Source saved on D drive. Latest untested phone, header and section handling draft is .local/resume6-unverified-draft.py. Compare against resume6.py before resuming. Previous code backup under .local/before-profile6-*.
- PostgreSQL backup before-profile6-20261230140636.dump. Pilot outputs staged separately in PG16/profile6-pilot, no candidate changes applied. Resume only the same five. Review trial and checked encrypted files, validate field assignments, show results and wait for approval before any further candidates.
- Original suite 72 passed and 4 skipped. New eight test groups passed, including 20 controlled fixtures with stubbed model. Edge verified personal and project changes after reload. Final suite rerun interrupted or unconfirmed. Live accuracy targets unproven. Qwen slow and misclassified institutions as degrees. Corrected checks need final validation. No production restart. Review before activation.
