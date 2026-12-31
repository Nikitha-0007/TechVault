import sqlite3
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

import psycopg
from psycopg.rows import dict_row


class Pg:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, args=()):
        if "SELECT * FROM users WHERE email=" in sql:
            sql += " FOR UPDATE"
        return self.conn.execute(sql.replace("?", "%s"), args)


# SQLite writers already serialize. Reuse one connection only while requests
# overlap, avoiding lock retries and repeated WAL setup on a burst of reads.

_guard = Lock()
_active = {}


@contextmanager
def local_connection(db):
    import search_index

    key = str(Path(db).resolve())
    with _guard:
        if key not in _active:
            conn = sqlite3.connect(db, timeout=15, check_same_thread=False)
            conn.create_function(
                "tv_tokens", -1, search_index.tokens, deterministic=True
            )
            conn.row_factory = sqlite3.Row
            _active[key] = [conn, Lock(), 0]
        entry = _active[key]
        entry[2] += 1
    try:
        with entry[1]:
            yield entry[0]
    finally:
        with _guard:
            entry[2] -= 1
            if not entry[2]:
                del _active[key]
                entry[0].close()


@contextmanager
def connect(db, *, schema=False):
    if str(db).startswith("postgresql://"):
        with psycopg.connect(db, row_factory=dict_row, connect_timeout=5) as conn:
            yield Pg(conn)
    else:
        with local_connection(db) as con:
            if schema:
                con.execute("PRAGMA journal_mode=WAL")
            con.execute(
                "PRAGMA foreign_keys=OFF" if schema else "PRAGMA foreign_keys=ON"
            )
            with con:
                con.execute("BEGIN IMMEDIATE")
                yield con
                if schema and con.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("Foreign key validation failed")


LATEST = 14
ATS_TABLES = {
    13: ("index_state", "cand_index", "cand_skill", "cand_edu", "cand_job", "cand_project", "cand_cert"),
    14: (
        "job_specs", "job_versions", "match_weights", "match_runs", "match_results",
        "pipeline_config", "job_pipeline", "pipeline_events", "cand_notes", "xl_master",
        "xl_versions", "xl_sync", "ext_sources", "ext_candidates", "integration_events",
    ),
}


def migrate(c):
    c.execute("CREATE TABLE IF NOT EXISTS schema_history(version INTEGER PRIMARY KEY)")
    for version in range(1, LATEST + 1):
        if c.execute(
            "SELECT version FROM schema_history WHERE version=?", (version,)
        ).fetchone():
            continue
        sql = Path(__file__).with_name(f"{version:03}.sql").read_text()
        if version == 9:
            if isinstance(c, Pg):
                c.execute("ALTER TABLE candidates ALTER COLUMN email DROP NOT NULL")
            elif c.execute(
                "SELECT [notnull] FROM pragma_table_info('candidates') WHERE name='email'"
            ).fetchone()[0]:
                if c.execute("PRAGMA foreign_keys").fetchone()[0]:
                    raise RuntimeError("Use the schema migration connection")
                old = c.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='candidates'"
                ).fetchone()[0]
                if "email TEXT NOT NULL" not in old:
                    raise ValueError("Unknown schema")
                indexes = c.execute(
                    "SELECT sql FROM sqlite_master WHERE tbl_name='candidates' AND type IN ('index','trigger') AND sql IS NOT NULL"
                ).fetchall()
                c.execute(
                    old.replace("candidates", "candidates_new", 1).replace(
                        "email TEXT NOT NULL", "email TEXT"
                    )
                )
                c.execute("INSERT INTO candidates_new SELECT * FROM candidates")
                c.execute("DROP TABLE candidates")
                c.execute("ALTER TABLE candidates_new RENAME TO candidates")
                for idx in indexes:
                    c.execute(idx[0])
        if version == 4 and isinstance(c, Pg):
            sql += Path(__file__).with_name("scope.sql").read_text()
        for statement in sql.split(";"):
            if statement.strip() and "PRAGMA" not in statement:
                c.execute(
                    statement.replace(" BLOB", " BYTEA")
                    if isinstance(c, Pg)
                    else statement
                )
        if version in (9, 10, 11) and isinstance(c, Pg):
            for table in (
                ("taxonomy", "archives", "preferences")
                if version == 9
                else ("candidate_controls", "application_stages")
                if version == 10
                else (
                    "staff_teams",
                    "vendor_profiles",
                    "vendor_assignments",
                    "bench_links",
                )
            ):
                c.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
                c.execute(
                    f"CREATE POLICY org_scope ON {table} USING (org=current_setting('techvault.org',true)) WITH CHECK (org=current_setting('techvault.org',true))"
                )
        if version in ATS_TABLES and isinstance(c, Pg):
            for table in ATS_TABLES[version]:
                c.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
                c.execute(
                    f"CREATE POLICY org_scope ON {table} USING (org=current_setting('techvault.org',true)) WITH CHECK (org=current_setting('techvault.org',true))"
                )
        if version in (5, 7) and isinstance(c, Pg):
            for table in (
                ("profiles", "resume_links", "profile_events", "scoring")
                if version == 5
                else ("personal", "merges", "books", "jobs")
            ):
                c.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
                c.execute(
                    f"CREATE POLICY org_scope ON {table} USING (org=current_setting('techvault.org',true)) WITH CHECK (org=current_setting('techvault.org',true))"
                )
        c.execute("INSERT INTO schema_history VALUES(?)", (version,))
    if not isinstance(c, Pg):
        if not c.execute(
            "SELECT 1 FROM sqlite_master WHERE name='search_terms'"
        ).fetchone():
            import search_index

            search_index.install(c)
        c.execute(f"PRAGMA user_version={LATEST}")

