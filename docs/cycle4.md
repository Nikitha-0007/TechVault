# Candidate intelligence | Cycle 4

**Release gate remains open.** Synthetic evaluation exposed missed employers, names and skills. Recruiters must check extracted values before using them. Do not use ATS quality to rank people.

## Local verification

Follow cycle3.md for secrets and scanning. Back up the database, run python main.py migrate as owner, and apply the added profile grants in api_role.sql to the existing restricted role. Migration 005 adds profiles, version links, encrypted notes, application events, organization scoring settings and PostgreSQL row policies. Migration 006 adds score, stack and canonical search terms to version links. These derived fields are plaintext. Older results are not backfilled. Restart API and worker with the same key.

1. Upload a synthetic resume and refresh after scanning. Inspect the text spans, inferred values, skill groups and ATS fixes. Review and link requires a confirmed name and email. Existing email matches require explicit confirmation. No inferred identity can trigger an automatic merge.
2. Open View profile in Candidate bank. The 13 sections cover evidence, contacts, skills, work, education, documents, recruitment and history. A saved correction overlays extracted data. Original versions retain the parsed values. New documents do not overwrite the candidate's identity.
3. Add tags, consent state, notes or overrides. Use Archived to hide a candidate from default results. Search Archived only to restore a lifecycle state. Stale saves return 409. Job reference events are independent of candidate status and record internal changes only. No submission or message is sent.
4. View past versions, compare extracted fields with the preceding version, preview up to 12,000 text characters and download originals as a writer. Preview text is encrypted with the result. A read-only viewer cannot fetch the original or preview.
5. Search latest linked names, email, canonical skills or technology groups. The minimum score filter uses the latest linked quality snapshot. Admins set six nonnegative integer weights summing to 100. Changes affect future parsing only.

## Model and measurement

The live worker uses the shipped extractor.json, a multinomial logistic regression trained by train_model.py with scikit-learn 1.7.1 on 500 synthetic sequences, seed 18. Only retraining needs scikit-learn. local_model.py performs inference using standard Python. Features include line position, casing, surrounding headings and token cues. It considers at most 60 nonempty lines, requires probability at least 0.84 and applies structural checks. This threshold is uncalibrated. The classifier proposes only names and employers. Explicit labels, contact patterns, aliases and optional model proposals supply the wider 66-field schema. The optional Ollama service was unavailable. No external AI request was made.

Run python check_live.py on Windows for the Defender ZIP test. A real worker subprocess recovered both unlabeled fields as logistic-v1 and reported Python development and quality 66. The Edge test in check_browser.py exercised upload, live scanning, linking an existing candidate, viewing a stack and saving a note. These are synthetic workflow checks.

Run python benchmark.py for the development suite. benchmark-initial.json records early errors, including selecting a project sentence as a name. After inspection, header restrictions and employer patterns were added. benchmark.json is a regression result on those same 100 examples. Exclude it from accuracy claims.

Run python holdout.py for the separate 100-document evaluation. Ten new synthetic text layouts have known gold values and intentional omissions. Both modes use identical rules. The hybrid adds the trained classifier. Scalar accuracy takes the first value, case-folds strings and compares phones by digits. A missing prediction on a present field is a miss. Absent fields are counted separately. Skill micro F1 uses canonical sets and pools counts across documents.

|Field|Rules|Hybrid|Target|Evidence|
|---|---:|---:|---:|---|
|Email|100%|100%|98%|90/90, zero false fills in 10 absent|
|Phone|100%|100%|98%|87/87, zero false fills in 13 absent|
|Name|9.8%|80.4%|90%|74/92, one false fill in 8 absent|
|Employer|20.5%|50%|90%|44/88, zero false fills in 12 absent|
|Skills|84.6%|84.6%|85%|220 true positives, 80 misses, zero extras|

The challenge corpus is template-based and lacks representative PDFs, DOCX files, OCR errors and independently adjudicated real records. Use a fresh evaluation set after future tuning. Keep a reviewer involved, especially for ambiguous employer boundaries and missing names.

## Scoring and stack rules

quality-1 assigns the slide 5 weights of 25, 20, 15, 15, 15 and 10 to format, skills, contact, structure, experience and readability. Each category earns the rounded fraction of its weight for checks passed. See intelligence.py for every check and fix. Thresholds are 80 Excellent, 60 Good, 40 Needs Work and otherwise Poor. Text quality is a heuristic. Visual layout and job suitability are not measured.

taxonomy-1 groups literal skill mentions across 12 categories. Alias matching is case insensitive and respects token boundaries. Primary and secondary reflect distinct skill counts, with taxonomy order breaking ties. Mention frequency cannot establish duration, proficiency or recent use. The taxonomy editor and evidence-based experience timeline remain outstanding.

## Limitations

Job references are manually recorded until job requirements are integrated. Consent is an internal status, not a legal record. The preview is extracted text, not a rendered document. Identity changes, automated duplicate review, advanced search, and richer pipeline integration remain open. No production deployment or paid inference was performed.

## Regression record

PostgreSQL 19 passed all 24 tests. SQLite passed 23 with the PostgreSQL-only policy test skipped. Edge and Windows Defender workflow checks passed. Node syntax and Ruff F/I checks passed. No production infrastructure was used.
