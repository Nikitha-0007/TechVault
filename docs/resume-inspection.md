# Resumes.zip | Local inspection

This is an aggregate extraction check. The investigation did not add candidates to the pilot or fit a model. Counts refer to files unless stated otherwise.

## Archive inventory

The original ZIP contains 493 top-level files, including 229 nested archives. It exceeds the web upload limit of 20 MiB and cannot be uploaded as one batch. Windows Defender reported no threats during the archive scan. Separate Defender scans ran before parsing each analysis batch.

| Measure | Count |
|---|---:|
| PDF, Word and text files | 2,971 |
| Exact duplicate copies excluded | 114 |
| Unique documents | 2,857 |
| Size exclusions | 13 |
| Other files excluded from resume parsing | 282 |
| Eligible unique documents | 2,844 |
| Successful parses | 2,801 |
| Could not parse | 43 |

## Format breakdown

| Format | Found | Unique | Attempted | Text extraction failures |
|---|---:|---:|---:|---:|
| .pdf | 1,848 | 1,767 | 1,767 | 22 |
| .docx | 990 | 957 | 944 | 15 |
| .doc | 100 | 100 | 100 | 6 |
| .txt | 33 | 33 | 33 | 0 |

Parser errors after text extraction amounted to 0. Isolated process failures amounted to 0. The parser requires readable text. Scanned, encrypted, malformed and unsupported documents may need separate review.

## Extraction coverage

Each row measures presence among documents that parsed. A detected value can be wrong. Only independent reviewer labels can establish accuracy. The ATS score measures document quality and does not establish candidate suitability.

| Detected | Files | Share of parsed files |
|---|---:|---:|
| Name | 2,123 | 75.8% |
| Email | 2,568 | 91.7% |
| Phone | 2,593 | 92.6% |
| Skills | 2,418 | 86.3% |
| Company | 1,464 | 52.3% |
| Title | 259 | 9.2% |
| Name and email | 2,032 | 72.5% |
| Email or phone | 2,629 | 93.9% |
| One name, one email, skills and no instruction warning | 1,792 | 64.0% |
| Multiple email addresses | 58 | 2.1% |
| Instruction-like text flagged | 13 | 0.5% |
| ATS quality score | 2,801 | 100.0% |
| Classified stack | 2,418 | 86.3% |
| Name proposed by the bundled model | 1,962 | 70.0% |

Among files with exactly one extracted email, 2,450 distinct addresses appeared. Another 60 files repeated those addresses. A shared email does not prove a duplicate candidate.

## Training readiness

Checked headers in 36 spreadsheets or CSVs. 0 could not be checked. 0 had possible candidate-tracker headers and 0 had all seven tested training headers. Header inspection covered up to six sheets, ten rows and eighty columns per workbook. It does not establish consent or label correctness.

Review candidate documents separately from other files. Confirm permitted use, correct names and companies, and group versions of the same candidate together before splitting training and holdout data. Use docs/resume-labels.csv for independently reviewed answers.

## Automatic intake on the laptop

After restarting the updated pilot, use the Create new profiles automatically checkbox in Resume intake. The local administrator can opt out for a batch. Ambiguous identity, existing matches, scanner failures and flagged text do not cause automatic merges. Test results for this option used synthetic profiles only. The inspection did not test automatic creation on the real candidate bank.
