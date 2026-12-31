# Local resume model, layout-v2

The Windows pilot now runs three logistic regression rankers over source spans. The models use numeric layout, formatting, contact corroboration and work-history indicators. No raw training names or addresses are exported to profile_weights.py. The original extractor and source labels take precedence, except for a date range alone guessed as an employer. A guarded short job-heading rule supplements designation predictions. Predictions include the original text offset and source line and remain reviewable.

## Data and evaluation

The local analysis covered 2,801 readable documents from Resumes.zip. Contacts and normalized text hashes grouped related files into 2,733 groups. This heuristic can miss versions with changed details. The fitting pool contained 1,935 documents, calibration used 296 and 557 were reserved for evaluation. Thirteen documents with instruction-like text were excluded. Automatically derived labels used explicit fields, name and email agreement, employer suffixes, headings and employment context. Only examples with a supported target span entered each fit. The three overlapping fitting sets contained 592 profiles for names, 733 for employers and 1,523 for titles.

## Held-out comparison

| Field | Before coverage of 557 | After coverage of 557 | Automatically inferred references | Before matches | After matches |
|---|---:|---:|---:|---:|---:|
| Name | 424 | 447 | 174 | 129 | 138 |
| Company | 268 | 311 | 221 | 27 | 59 |
| Designation | 37 | 183 | 430 | 13 | 120 |

These figures replay the additional extraction logic against cached prior values, using the first 18,000 characters per document and normalizing punctuation and case. The reference rules overlap with the model features. Some headings describe previous roles, and inferred references can be incomplete or wrong. The comparison is developmental evidence, not a human-verified accuracy benchmark. It cannot certify the Phase 1 accuracy target. The independent label template is docs/resume-labels.csv.

Across the full corpus, including the fitting and calibration files, normalized nonempty name values rose from 2,122 to 2,229, company values from 1,463 to 1,653 and designations from 259 to 1,069. The earlier raw inspection counted one additional punctuation-only name and company. These figures describe coverage, not correct answers.

## Functional checks

On 32 synthetic cases made from four identities across eight layouts, exact matches changed from 26 to 30 names, 22 to 30 companies and 4 to 23 designations. Some of these layouts informed refinements. A live Defender test with synthetic data confirmed that all three inferred fields appear in Candidate 360 and are searchable. Tests covered automatic creation, ZIPs, opt-out, ambiguous contact details, retry safety and preserving the review path. The 23 targeted tests and the manual Edge workflow passed.

## Using the laptop pilot

Sign in as the local administrator, open Resume intake, leave Create new profiles automatically checked, choose files and click Upload for scanning. The worker scans, extracts fields, calculates ATS quality, classifies skills, checks for duplicates and creates eligible new profiles. Check Linked and Needs review. Incomplete identities, possible matches and flagged text require review. Scanner failures stay out of the candidate bank. No automatic merges, submissions, messages or workbook edits.

Uploads are still limited to 20 MiB per batch, 4 MiB per resume and 150 archive entries. Nested ZIPs are unsupported in the web uploader. Existing records were not reprocessed. This fitting run did not import the training corpus into the pilot. Training is offline, with no ongoing retraining on unreviewed uploads.

