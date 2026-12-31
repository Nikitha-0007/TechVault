import json
import os
import subprocess
import sys
import time
from pathlib import Path

import archive_store
import auto_profile
import intake
import main as m


def isolated(name, data, weights=None, taxonomy=None):
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in (
            "SYSTEMROOT",
            "WINDIR",
            "PATH",
            "TEMP",
            "TMP",
            "PYTHONPATH",
            "TV_LOCAL_MODEL", "TV_PROFILE6", "TV_OCR", "TV_TESSERACT_PATH", "TV_OCR_LANG",
        )
    }
    if taxonomy:
        env["TV_TAXONOMY"] = taxonomy
    env["TV_WEIGHTS"] = json.dumps(weights)
    proc = subprocess.run(
        [sys.executable, str(m.root / "intake.py"), Path(name).suffix[1:].lower()],
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=1500 if env.get('TV_PROFILE6')=='1' else 50,
        check=True,
        env=env,
    )
    result=json.loads(proc.stdout)
    if "profile6" in result:
        from resume6 import header_match
        header_match(result,name)
    return result


def process():
    with m.transaction() as c:
        c.execute(
            "UPDATE uploads SET status=CASE WHEN attempts>=4 THEN 'failed' ELSE 'queued' END WHERE status='processing' AND lease<?",
            (m.now(),),
        )
        c.execute(
            "UPDATE uploads SET status='queued' WHERE status IN ('failed','scanner unavailable') AND attempts BETWEEN 1 AND 3 AND lease<=?",
            (m.now(),),
        )
        row = c.execute(
            "SELECT * FROM uploads WHERE status='queued' ORDER BY created,id LIMIT 1"
        ).fetchone()
        if not row:
            return False
        if not c.execute(
            "UPDATE uploads SET status='processing',attempts=attempts+1,lease=? WHERE id=? AND status='queued'",
            (m.now() + (1600 if os.getenv('TV_PROFILE6')=='1' else 300), row["id"]),
        ).rowcount:
            return True
        u = c.execute(
            "SELECT id,org,role FROM users WHERE id=?", (row["actor"],)
        ).fetchone()
        config = c.execute(
            "SELECT weights FROM scoring WHERE org=?", (row["org"],)
        ).fetchone()
        taxonomy = c.execute(
            "SELECT settings FROM taxonomy WHERE org=?", (row["org"],)
        ).fetchone()
        allowed = u and u["org"] == row["org"] and m.may_upload(c, u)
    result = None
    try:
        if not allowed:
            raise ValueError()
        raw = m.vault().decrypt(row["payload"])
        try:
            intake.scan(raw)
        except OSError:
            status = "scanner unavailable"
        else:
            if os.getenv("TV_S3_BUCKET"):
                ref = archive_store.store(row)
                with m.transaction() as c:
                    c.execute(
                        "INSERT INTO archives VALUES(?,?,?,?,?) ON CONFLICT(upload) DO NOTHING",
                        (row["org"], row["id"], *ref),
                    )
            if row["filename"].lower().endswith(".zip"):
                result = dict(queued=0, duplicate=0, rejected=0)
                with m.transaction() as c:
                    for name, data in intake.unpack(raw):
                        outcome = (
                            m.queue(
                                c, u, name, data, auto_profile=bool(row["auto_profile"])
                            )
                            if data
                            else "rejected"
                        )
                        result[outcome] += 1
                status = "expanded"
            else:
                result = isolated(
                    row["filename"],
                    raw,
                    json.loads(config["weights"]) if config else None,
                    taxonomy["settings"] if taxonomy else None,
                )
                status = result.get("failure", "review")
    except subprocess.TimeoutExpired:
        status = "Parsing failed"
        result = {"reason":"Local parser timed out"}
    except ValueError:
        status = "rejected"
    except Exception:
        status = "failed"
    with m.transaction() as c:
        updated = c.execute(
            "UPDATE uploads SET status=?, result=?,lease=? WHERE id=? AND attempts=? AND status='processing'",
            (
                status,
                m.vault().encrypt(json.dumps(result).encode()) if result else None,
                m.now() + 60 * 2 ** min(row["attempts"], 3),
                row["id"],
                row["attempts"] + 1,
            ),
        )
        if updated.rowcount != 1:
            return True
        if status == "review" and row["auto_profile"]:
            c.execute("SAVEPOINT create_profile")
            try:
                uncertain = "profile6" in result and (not result["profile6"]["full_name"] or any(
                    f["field"]=="full_name" and f["confidence"]<.9 for f in result["evidence6"]))
                explanation = "Needs review" if uncertain else auto_profile.assess(c, row, result)
                c.execute("RELEASE SAVEPOINT create_profile")
            except Exception:
                c.execute("ROLLBACK TO SAVEPOINT create_profile")
                c.execute("RELEASE SAVEPOINT create_profile")
                explanation = (
                    "Automatic creation did not finish. Verify the profile manually."
                )
            if not explanation:
                status = "linked"
                m.audit(c, u, "upload.auto_created", row["id"])
            result["automation"] = explanation or "New profile created automatically."
            c.execute(
                "UPDATE uploads SET result=? WHERE id=? AND org=?",
                (m.vault().encrypt(json.dumps(result).encode()), row["id"], row["org"]),
            )
        m.audit(c, u, "upload." + status, row["id"])
    return True


_last_sync = 0.0


def idle_sync():
    """While idle, push committed candidates (including automatic profiles) to the master workbook."""
    global _last_sync
    sync = getattr(m, "excel_autosync", None)
    if not sync or time.monotonic() - _last_sync < 30:
        return
    _last_sync = time.monotonic()
    try:
        with m.transaction() as c:
            orgs = [r["org"] for r in c.execute("SELECT org FROM xl_master").fetchall()]
        for org in orgs:
            sync(org)
    except Exception:
        print("Excel sync check failed; it will retry.", file=sys.stderr, flush=True)


def run_worker():
    m.vault()
    next_backup = time.monotonic() + 300
    while True:
        if os.getenv("TV_LAPTOP_BACKUP") == "1" and time.monotonic() >= next_backup:
            import laptop_audit

            try:
                laptop_audit.backup()
            except Exception:
                print(
                    "Audit backup failed. Check the pilot database and backup.",
                    file=sys.stderr,
                    flush=True,
                )
            next_backup = time.monotonic() + 300
        if not process():
            idle_sync()
            time.sleep(2)


if __name__ == "__main__":
    run_worker()
