# Testing guide

Use the release environment (Python 3.11): `.local\release-env\Scripts\python.exe`.

```
python -m unittest discover -s . -p "test_*.py"      # whole suite
python -m unittest test_ats_acceptance               # end-to-end recruiter journey (10 synthetic résumés)
python -m unittest test_ats_match test_ats_excel test_ats_sourcing test_ats_ai test_ats_intake test_ats_ui
python eval_matching.py 300      # Precision@K / NDCG@K  → docs/evaluation-matching.json
python eval_extraction.py 60     # field accuracy        → docs/evaluation-extraction.json
python bench_matching.py         # 10 000-profile ranking time → docs/benchmark-matching-<embedder>.json
node --check app.js ats.js ; python -m ruff check --isolated --select F,I *.py
```

Tests build a throw-away SQLite database in a temp folder, use only synthetic people (`@example.org`), stub the antivirus scan, set `TV_LLM_PROVIDER=none`
(or a mock Ollama on an ephemeral port) and the hash embedder. They never read `D:\TechVault-Data`.

| File | Covers |
|---|---|
| `test_ats_acceptance.py` | Upload ×10 (txt/docx/rtf) → worker → approve → Excel sync → search → job → match → compare → shortlist → sourcing → activity → admin status |
| `test_ats_match.py` | JD parse/versioning/409, ranking + explanations, unknown ≠ mismatch, reproducibility, weights, compare/export, RBAC and org isolation, pipeline, notes, filters, dashboard |
| `test_ats_excel.py` | Append/dedupe/preserve, formula text, custom layouts, .xls, mapping, external edits, restore, failure+retry, concurrent syncs, 3-process lock, 100 rows |
| `test_ats_sourcing.py` | Honest statuses, no fabricated results, SSRF rules, scoring/staging, 429 retry, 500, rate limit, save, manual import validation |
| `test_ats_ai.py` | Mock Ollama: JSON validity, schema rejection, fallback model, circuit breaker, health, remote refusal, grounding, injection framing, rules fallback |
| `test_ats_intake.py` | RTF, scanned image with/without OCR engine (stub), duplicate files, reprocess, unsupported types, 100-résumé bulk |
| `test_ats_ui.py` | `/ats.js` served, no unsafe DOM sinks, every nav link has a view, session endpoint |

PostgreSQL: start a throw-away cluster in a temp folder (see `check_pg.py`), export `TV_TEST_PG=postgresql://…`, then run the same `test_ats_*` modules; the test kit truncates tables per class when `TV_TEST_PG` is set, so **never point it at a real database**.
Browser: `pip install playwright==1.66.1`, then `python check_ats_browser.py` (headless Edge, throw-away DB).

**Not covered by automated tests:** real Ollama/Tesseract, Docker, a real master workbook, load testing under concurrent users, mobile layout.
