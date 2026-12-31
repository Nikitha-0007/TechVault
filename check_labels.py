"""Check private ZIPs against a reviewer-supplied label sheet without extracting files."""

import argparse
import csv
import json
import os
from pathlib import Path
from unittest.mock import patch

import check_evidence
import intake

COLUMNS = ["sample", "file", "consented", "name", "email", "phone", "company", "skills"]
ABSENT = "[absent]"


def labels(stream):
    reader = csv.DictReader(stream)
    if reader.fieldnames != COLUMNS:
        raise ValueError("Incorrect headers")
    entries = {}
    for n, row in enumerate(reader, 2):
        if not any(row.get(k) for k in COLUMNS[1:]):
            continue
        if (
            None in row
            or any(not (row.get(k) or "").strip() for k in COLUMNS)
            or row["consented"].strip().casefold() != "yes"
        ):
            raise ValueError(f"Missing review or consent in line {n}")
        name = row["file"].strip()
        if name in entries:
            raise ValueError("Repeated filename")
        expected = {
            k: None if row[k].strip() == ABSENT else row[k].strip()
            for k in check_evidence.TARGETS
        }
        skills = row["skills"].strip()
        expected["skills"] = (
            [] if skills == ABSENT else [v.strip() for v in skills.split("|")]
        )
        if any(not v or v == ABSENT for v in expected["skills"]):
            raise ValueError("Invalid skills")
        entries[name] = dict(file=name, consented=True, expected=expected)
    if not entries:
        raise ValueError("Missing labels")
    return entries


def run(sheet, archives):
    with sheet.open(encoding="utf-8-sig", newline="") as stream:
        answers = labels(stream)
    files = {}
    size = 0
    for path in archives:
        raw = check_evidence.read_sample(
            path.parent.resolve(), path.name, {".zip"}, intake.LIMIT
        )
        for name, blob in intake.unpack(raw):
            if (
                not blob
                or name in files
                or name not in answers
                or len(blob) > intake.FILE
            ):
                raise ValueError("Unexpected, duplicate or rejected entry")
            size += len(blob)
            if size > 256 * intake.MB:
                raise ValueError("Batch too large")
            files[name] = blob
    if set(files) != set(answers):
        raise ValueError("File list mismatch")
    with patch.dict(os.environ, TV_LOCAL_MODEL="", TV_S3_BUCKET=""):
        return check_evidence.corpus(None, answers.values(), archive_entries=files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sheet", type=Path)
    parser.add_argument("archives", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        report = run(args.sheet, args.archives)
    except Exception as exc:
        raise SystemExit(
            "Check failed. Verify consent, exact ZIP filenames, labels and scanner. "
            + type(exc).__name__
        ) from None
    print(json.dumps(dict(resumes=report, release_signoff=False), indent=2))
    if not report["at_least_100"] or not report["thresholds_met"]:
        raise SystemExit(1)
