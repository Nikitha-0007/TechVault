# Deployment guide

## A. Windows pilot (SQLite) — unchanged
`Start-TechVault.cmd` as before. New optional settings go in the environment (see `.env.example`). Migrations 013/014 apply automatically on start
(`storage.migrate`) and are additive; a pre-014 database opens without data loss. **Back up the database file before upgrading** (the app does not touch
`D:\TechVault-Data` unless you point it there).

## B. Docker Compose (PostgreSQL + pgvector image, ClamAV, optional Ollama)
```
cp .env.example .env      # fill TECHVAULT_KEY, PG_PASSWORD, TV_API_PASSWORD, TV_WORKER_PASSWORD
docker compose up -d --build
docker compose --profile ai up -d ollama && docker compose exec ollama ollama pull qwen2.5:1.5b   # optional
```
`migrate` creates least-privilege roles (`tv_service`, `tv_processor`) and applies `api_role.sql` grants for the new tables. The API listens on
`127.0.0.1:8000`; put TLS termination (reverse proxy) in front and set `TV_TRUSTED_HOSTS` to your host name(s).
The master workbook and its backups persist in the `appdata` volume (`/app/var`).

**Status of this file:** the Compose changes (pgvector image, `ollama` profile, volumes, env) were written but **could not be run here — Docker is not installed on the development machine.**
Run `docker compose config` and a smoke test (`/ready`) before relying on it.

## C. Operations
* Health: `/health`, `/ready`; admin status page *System*; JSON logs (no request bodies, queries or résumé text).
* Retention: unsaved external results are purged after 7 days; audit ledger and candidate retention follow the existing `audit_retention.py` / consent states.
* DPDP notes: personal data minimised in the search projection (no email in `cand_index`, phone stored as keyed hash, free text encrypted); candidate erasure
  removes the projection rows with the candidate (ON DELETE CASCADE in the index tables) and the next Excel sync will not re-add them. **Rows already written to the
  master workbook are not removed automatically** (append-only by design) — erasure requires an admin to delete them in the workbook and take a new version.
* Excel: upload your real master workbook in *Excel workbook*, confirm the column mapping, then run a first sync on a **copy**. Until then the integration is
  labelled synthetic in the UI.
