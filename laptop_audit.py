"""Laptop-only encrypted audit history. Requires the original laptop keys."""

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import audit_retention
import main as m


def read_batches(store):
    previous = ""
    seen = {}
    for index, (seq, sealed) in enumerate(
        store.execute("SELECT seq,sealed FROM batches ORDER BY seq"), 1
    ):
        batch = json.loads(m.vault().decrypt(sealed))
        if (
            seq != index
            or batch.get("seq") != index
            or batch.get("previous") != previous
            or not batch.get("rows")
        ):
            raise ValueError("Incomplete audit backup")
        for row in batch["rows"]:
            if len(row) != 7 or row[0] in seen or row[-1] != m.sign_event(row[:-1]):
                raise ValueError("Invalid audit event in backup")
            seen[row[0]] = row
        previous = hashlib.sha256(sealed).hexdigest()
    return seen, previous


def backup():
    import os
    pg = str(m.db).startswith("postgresql://")
    source = Path("unused") if pg else Path(m.db)
    if not pg and not source.is_file():
        raise ValueError("Missing laptop database")
    target = Path(os.environ["TV_PG_ARCHIVE"]) if pg else source.with_name("audit-backup.db")
    if target.is_symlink() or source.resolve() == target.resolve():
        raise ValueError("Unexpected archive location")
    # Commit the encrypted archive before advancing its independent database marker.
    with m.transaction() as c:
        if not pg:
            c.execute(
                "CREATE TABLE IF NOT EXISTS laptop_audit_marker(id INTEGER PRIMARY KEY CHECK(id=1), token BLOB NOT NULL)"
            )
        row = c.execute("SELECT token FROM laptop_audit_marker WHERE id=1").fetchone()
        marker = json.loads(m.vault().decrypt(row["token"])) if row else None
        if marker and not target.is_file():
            raise ValueError("Audit backup missing")
        current = {row[0]: row for row in audit_retention.signed(c)}
        with closing(sqlite3.connect(target, timeout=15)) as store, store:
            store.execute("BEGIN IMMEDIATE")
            store.execute(
                "CREATE TABLE IF NOT EXISTS batches(seq INTEGER PRIMARY KEY,sealed BLOB NOT NULL)"
            )
            history, previous = read_batches(store)
            if marker:
                head = store.execute(
                    "SELECT sealed FROM batches WHERE seq=?", (marker["seq"],)
                ).fetchone()
                if not head or hashlib.sha256(head[0]).hexdigest() != marker["digest"]:
                    raise ValueError("Audit backup truncated or replaced")
            if any(current.get(key) != value for key, value in history.items()):
                raise ValueError("Previously archived event missing or changed")
            added = [row for key, row in current.items() if key not in history]
            if added:
                seq = store.execute("SELECT COUNT(*) FROM batches").fetchone()[0] + 1
                payload = json.dumps(
                    dict(seq=seq, previous=previous, rows=added)
                ).encode()
                store.execute(
                    "INSERT INTO batches VALUES(?,?)", (seq, m.vault().encrypt(payload))
                )
                if read_batches(store)[0] != current:
                    raise ValueError("Backup readback mismatch")
            latest = store.execute(
                "SELECT seq,sealed FROM batches ORDER BY seq DESC LIMIT 1"
            ).fetchone()
        if latest:
            anchor = dict(seq=latest[0], digest=hashlib.sha256(latest[1]).hexdigest())
            if anchor != marker:
                c.execute(
                    "INSERT INTO laptop_audit_marker VALUES(1,?) ON CONFLICT(id) DO UPDATE SET token=excluded.token",
                    (m.vault().encrypt(json.dumps(anchor).encode()),),
                )
        return dict(events=len(current), added=len(added))


def verify_archive(target):
    """Validate the backup without opening or changing the pilot database."""
    if target.is_symlink() or not target.is_file():
        raise ValueError("Missing audit backup")
    with closing(
        sqlite3.connect(target.resolve().as_uri() + "?mode=ro", uri=True)
    ) as store:
        rows, head = read_batches(store)
        if not rows:
            raise ValueError("No archived events")
        return dict(events=len(rows), head=head)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-archive", action="store_true")
    args = parser.parse_args()
    if args.verify_archive:
        print(
            "Standalone archive integrity verified",
            json.dumps(verify_archive(Path(m.db).with_name("audit-backup.db"))),
        )
    else:
        print("Local audit backup verified", json.dumps(backup()))
