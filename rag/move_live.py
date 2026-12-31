import os, sqlite3, shutil, hashlib, json, collections, time
from pathlib import Path
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
import storage, main, laptop_audit, audit_retention
from rag.ingest import ingest

root = Path("D:/TechVault-Data")
base = root / "PG16"


def owner(database="techvault"):
    return psycopg.connect(
        host="127.0.0.1",
        port=55462,
        user="tv_owner",
        password=os.environ["TV_OWNER"],
        dbname=database,
        autocommit=True,
    )


def migrate():
    backup = base / "Original"
    if not backup.exists():
        backup.mkdir()
        for name in ("laptop.db", "audit-backup.db"):
            with (
                sqlite3.connect((root / name).as_uri() + "?mode=ro", uri=True) as src,
                sqlite3.connect(backup / name) as dst,
            ):
                src.backup(dst)
                assert dst.execute("pragma integrity_check").fetchone() == ("ok",)
        shutil.copy2(root / "keys.dpapi", backup / "keys.dpapi")
        shutil.copy2(backup / "audit-backup.db", base / "audit-backup.db")
    laptop_audit.verify_archive(backup / "audit-backup.db")
    src = sqlite3.connect((backup / "laptop.db").as_uri() + "?mode=ro", uri=True)
    assert not src.execute("pragma foreign_key_check").fetchall()
    with owner("postgres") as db:
        if not db.execute(
            "SELECT 1 FROM pg_database WHERE datname='techvault'"
        ).fetchone():
            db.execute("CREATE DATABASE techvault")
    with owner() as db, db.transaction():
        if db.execute("select to_regclass('public.users')").fetchone()[0]:
            raise RuntimeError("Target already initialized")
        storage.migrate(storage.Pg(db))
        db.execute(Path("api_role.sql").read_text())
        db.execute(Path("rag/schema.sql").read_text())
        db.execute(
            "CREATE TABLE laptop_audit_marker(id INTEGER PRIMARY KEY CHECK(id=1),token BYTEA NOT NULL)"
        )
        db.execute("CREATE TABLE search_extra(candidate text primary key,org text)")
        for role, key in [("tv_live", "TV_APP"), ("tv_jobs", "TV_JOBS")]:
            db.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(os.environ[key])
                )
            )
        db.execute("GRANT techvault_api TO tv_live,tv_jobs")
        db.execute(
            "GRANT techvault_rag_api,techvault_rag_worker TO tv_live WITH INHERIT FALSE"
        )
        db.execute("GRANT techvault_rag_worker TO tv_jobs WITH INHERIT FALSE")
        db.execute("GRANT SELECT ON audit,audit_signatures TO tv_jobs")
        db.execute("GRANT SELECT,INSERT,UPDATE ON laptop_audit_marker TO tv_jobs")
        db.execute("SELECT set_config('techvault.org',(SELECT NULL::text),true)")
        tables = [
            r[0]
            for r in src.execute("select name from sqlite_master where type='table'")
            if not r[0].startswith("search_terms") and r[0] != "search_docs"
        ]
        assert not src.execute("select count(*) from search_docs").fetchone()[0]
        tables.remove("candidates")
        tables.insert(tables.index("users") + 1, "candidates")
        n = 0
        for table in tables:
            rows = src.execute('select * from "' + table + '"')
            cols = sql.SQL(",").join(sql.Identifier(k[0]) for k in rows.description)
            values = rows.fetchall()
            if values and table != "schema_history":
                with db.cursor() as cur:
                    cur.executemany(
                        sql.SQL("insert into {} ({}) values ({})").format(
                            sql.Identifier(table),
                            cols,
                            sql.SQL(",").join(
                                sql.Placeholder() for _ in rows.description
                            ),
                        ),
                        values,
                    )
            check = db.execute(
                sql.SQL("select {} from {}").format(cols, sql.Identifier(table))
            ).fetchall()
            if collections.Counter(values) != collections.Counter(check):
                raise RuntimeError("Mismatch " + table)
            n += len(values)
        print(
            "Verified",
            len(tables),
            "tables",
            n,
            "rows including password hashes and original IDs",
        )
        for raw, fp, result in db.execute(
            "select payload,fingerprint,result from uploads"
        ):
            assert hashlib.sha256(main.vault().decrypt(raw)).hexdigest() == fp
            if result:
                main.vault().decrypt(result)
        db.execute(
            "INSERT INTO rag.candidate_access SELECT u.org,u.id,c.id FROM users u JOIN candidates c ON c.org=u.org WHERE u.role='Admin'"
        )
        db.row_factory = dict_row
        print("Verified signatures", len(audit_retention.signed(db)))
        print("All upload hashes verified")


def index():
    with owner() as db:
        for org, cid, name, payload in db.execute(
            """SELECT DISTINCT ON (l.candidate) l.org,l.candidate,u.filename,u.payload FROM resume_links l JOIN uploads u ON u.id=l.upload AND u.org=l.org WHERE u.status='linked' ORDER BY l.candidate,l.version DESC"""
        ):
            ingest(
                main.db,
                org=org,
                candidate_id=cid,
                filename=name,
                raw=main.vault().decrypt(payload),
            )
            print("Indexed linked document")
        print(
            "Active documents and chunks",
            db.execute(
                "select count(distinct document_id),count(*) from rag.chunks"
            ).fetchone(),
        )


if __name__ == "__main__":
    import sys

    if "copy" in sys.argv:
        migrate()
    index()
