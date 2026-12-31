"""Operator-only encrypted audit snapshots. No network activity on import."""

import hashlib
import io
import json
import os
import secrets
from datetime import datetime, timedelta, timezone

import archive_store
import main as m


def signed(c):
    rows = []
    for event in c.execute(
        "SELECT a.id,a.actor,a.role,a.action,a.resource,a.at,s.signature FROM audit a LEFT JOIN audit_signatures s ON a.id=s.event_id ORDER BY a.id"
    ):
        fields = [event[k] for k in ("id", "actor", "role", "action", "resource", "at")]
        if not event["signature"] or not secrets.compare_digest(
            m.sign_event(fields), event["signature"]
        ):
            raise ValueError("Audit contains unsigned or invalid events")
        rows.append(fields + [event["signature"]])
    return rows


def snapshot():
    with m.transaction() as c:
        rows = signed(c)
    if not rows:
        raise ValueError("No events to retain")
    return m.vault().encrypt(
        json.dumps(dict(schema=1, at=m.now(), events=rows)).encode()
    )


def verify(payload):
    doc = json.loads(m.vault().decrypt(payload))
    if doc["schema"] != 1 or not doc["events"]:
        raise ValueError("Invalid snapshot")
    with m.transaction() as c:
        current = {r[0]: r for r in signed(c)}
    for row in doc["events"]:
        if current.get(row[0]) != row:
            raise ValueError("Event missing or changed since snapshot")
    return len(doc["events"])


def audit_bucket():
    bucket = os.environ["TV_AUDIT_BUCKET"]
    if not bucket or bucket in (
        os.getenv("TV_S3_BUCKET"),
        os.getenv("TV_S3_QUARANTINE"),
    ):
        raise ValueError("Separate audit bucket required")
    return bucket


def verify_receipt(receipt):
    """Read the exact retained version and compare against the live ledger."""
    bucket = audit_bucket()
    key = receipt["key"]
    version = receipt["version"]
    if not key.startswith("audit/") or not version or version == "null":
        raise ValueError("Invalid version receipt")
    client = archive_store.client()
    ref = dict(Bucket=bucket, Key=key, VersionId=version)
    head = client.head_object(**ref)
    expires = head.get("ObjectLockRetainUntilDate")
    if (
        head.get("VersionId") != version
        or not expires
        or not full_term(head)
        or head.get("ObjectLockMode") not in ("GOVERNANCE", "COMPLIANCE")
        or head["ObjectLockMode"] != receipt["mode"]
        or head.get("ServerSideEncryption") != "AES256"
    ):
        raise ValueError("Archive retention not confirmed")
    obj = client.get_object(**ref)
    body = obj["Body"]
    try:
        payload = body.read()
    finally:
        body.close()
    if obj.get("VersionId") != version or not secrets.compare_digest(
        hashlib.sha256(payload).hexdigest(), receipt["sha256"]
    ):
        raise ValueError("Receipt mismatch")
    count = verify(payload)
    if count != receipt["events"]:
        raise ValueError("Event count mismatch")
    return dict(verified=True, events=count, retained_until=expires.isoformat())


def preflight():
    """Read remote settings without uploading an audit snapshot."""
    bucket = audit_bucket()
    client = archive_store.client()
    if client.get_bucket_versioning(Bucket=bucket).get("Status") != "Enabled":
        raise ValueError("Versioning required")
    config = client.get_object_lock_configuration(Bucket=bucket)[
        "ObjectLockConfiguration"
    ]
    policy = config.get("Rule", {}).get("DefaultRetention", {})
    if (
        config.get("ObjectLockEnabled") != "Enabled"
        or policy.get("Mode") not in {"GOVERNANCE", "COMPLIANCE"}
        or not (policy.get("Years", 0) >= 1 or policy.get("Days", 0) >= 365)
    ):
        raise ValueError("At least one year of retention required")
    return dict(versioning=True, policy=policy, write_verified=False)


def full_term(head):
    start = head.get("LastModified")
    end = head.get("ObjectLockRetainUntilDate")
    return bool(
        start
        and end
        and end >= start + timedelta(days=365)
        and end > datetime.now(timezone.utc)
    )


def retain():
    bucket = audit_bucket()
    client = archive_store.client()
    policy = preflight()["policy"]
    payload = snapshot()
    key = "audit/" + m.uid()
    result = client.put_object(
        Bucket=bucket,
        Key=key,
        Body=io.BytesIO(payload),
        ServerSideEncryption="AES256",
        IfNoneMatch="*",
    )
    version = result["VersionId"]
    retained = client.head_object(Bucket=bucket, Key=key, VersionId=version)
    if (
        retained.get("ObjectLockMode") != policy["Mode"]
        or retained.get("VersionId") != version
        or not version
        or version == "null"
        or retained.get("ServerSideEncryption") != "AES256"
        or not retained.get("ObjectLockRetainUntilDate")
        or not full_term(retained)
    ):
        raise ValueError("Retention not confirmed")
    digest = hashlib.sha256(payload).hexdigest()
    copy = client.get_object(Bucket=bucket, Key=key, VersionId=version)["Body"]
    try:
        raw = copy.read(len(payload) + 1)
    finally:
        copy.close()
    if raw != payload:
        raise ValueError("Archive mismatch")
    return dict(
        key=key,
        version=version,
        sha256=digest,
        events=verify(raw),
        mode=retained["ObjectLockMode"],
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--retain", action="store_true")
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument(
        "--verify-receipt", type=argparse.FileType("r", encoding="utf-8-sig")
    )
    args = parser.parse_args()
    if args.preflight:
        print(json.dumps(preflight()))
    elif args.retain:
        print(json.dumps(retain()))
    else:
        print(json.dumps(verify_receipt(json.load(args.verify_receipt))))
