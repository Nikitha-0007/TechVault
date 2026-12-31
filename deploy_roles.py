"""Provision runtime roles for a dedicated TechVault PostgreSQL database."""

import os
import re
from pathlib import Path

from psycopg import sql

import main as m


def setup(conn, api, worker):
    if api == worker or not all(
        re.fullmatch("[0-9a-f]{40,128}", v) for v in [api, worker]
    ):
        raise ValueError("Provide distinct random hex runtime credentials")
    conn.execute("SELECT pg_advisory_xact_lock(362791)")
    for role, secret in [
        ("techvault_api", None),
        ("tv_service", api),
        ("tv_processor", worker),
    ]:
        row = conn.execute(
            "SELECT rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication AS privileged,rolcanlogin FROM pg_roles WHERE rolname=%s",
            (role,),
        ).fetchone()
        if row and (row["privileged"] or row["rolcanlogin"] != bool(secret)):
            raise ValueError("Unexpected existing runtime role")
        if not row:
            conn.execute(
                sql.SQL("CREATE ROLE {} {} NOSUPERUSER NOBYPASSRLS").format(
                    sql.Identifier(role), sql.SQL("LOGIN" if secret else "NOLOGIN")
                )
            )
        if secret:
            conn.execute(
                sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(secret)
                )
            )
    grants = (
        Path(__file__)
        .with_name("api_role.sql")
        .read_text()
        .split("CREATE ROLE techvault_api NOLOGIN NOSUPERUSER NOBYPASSRLS;", 1)[1]
    )
    conn.execute(
        grants.replace(
            "CREATE VIEW org_activity", "CREATE OR REPLACE VIEW org_activity"
        )
    )
    conn.execute("""GRANT techvault_api TO tv_service;
        GRANT USAGE ON SCHEMA public TO tv_processor;
        GRANT SELECT(id,role,org) ON users TO tv_processor;
        GRANT SELECT ON grants_local,scoring,taxonomy,vendor_profiles TO tv_processor;
        GRANT SELECT,INSERT,UPDATE ON uploads TO tv_processor;
        GRANT INSERT ON archives,audit,audit_signatures TO tv_processor""")
    for table, ops in {
        "uploads": ["SELECT", "INSERT", "UPDATE"],
        "archives": ["INSERT"],
        "scoring": ["SELECT"],
        "taxonomy": ["SELECT"],
        "vendor_profiles": ["SELECT"],
    }.items():
        for action in ops:
            policy = "worker_" + action.lower()
            conn.execute(f"DROP POLICY IF EXISTS {policy} ON {table}")
            clause = "WITH CHECK(true)" if action == "INSERT" else "USING(true)"
            conn.execute(
                f"CREATE POLICY {policy} ON {table} FOR {action} TO tv_processor {clause}"
            )


if __name__ == "__main__":
    m.initialize()
    with m.transaction() as db:
        setup(db.conn, os.environ["TV_API_PASSWORD"], os.environ["TV_WORKER_PASSWORD"])
