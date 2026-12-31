"""Read-only acceptance checks for an approved local test set. Print aggregates only."""

import argparse
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import intake
import tracker
import worker
from benchmark import norm

TARGETS = {"name": 0.90, "company": 0.90, "email": 0.98, "phone": 0.98}


def read_sample(root, name, extensions, limit):
    path = (root / name).resolve(strict=True)
    if (
        not path.is_relative_to(root)
        or not path.is_file()
        or path.suffix.lower() not in extensions
    ):
        raise ValueError("Invalid fixture")
    with path.open("rb") as source:
        raw = source.read(limit + 1)
    if not 0 < len(raw) <= limit:
        raise ValueError("Invalid file size")
    intake.scan(raw)
    return raw


def workbook(raw, index):
    sheets = tracker.inspect(raw)["sheets"]
    if not isinstance(index, int) or not 0 <= index < len(sheets):
        raise ValueError("Unknown sheet")
    sheet = sheets[index]
    config = {k: sheet[k] for k in ("mapping", "sheet", "header")}
    fields = sorted(k for k in sheet["mapping"].values() if k)
    incoming, _ = tracker.plan(raw, [], direction="import", **config)
    records = [
        dict(a["values"], id=str(a["row"])) for a in incoming if a["status"] == "create"
    ]
    marker = dict(
        id="test", name="Synthetic Verification", email="qa-check@example.invalid"
    )
    actions, copy = tracker.plan(raw, [*records, marker], direction="sync", **config)
    again, _ = tracker.plan(copy, [*records, marker], direction="sync", **config)
    imported = Counter(a["status"] for a in incoming)
    counts = Counter(a["status"] for a in actions)
    repeat = Counter(a["status"] for a in again)
    return dict(
        mapped_fields=fields,
        import_counts=imported,
        sync_counts=counts,
        repeat_counts=repeat,
        roundtrip=bool(records)
        and imported["conflict"] == 0
        and counts["append"] == 1
        and counts["unchanged"] == len(records)
        and repeat["unchanged"] == len(records) + 1
        and len(again) == len(records) + 1,
    )


def corpus(root, examples, *, archive_entries=None):
    seen = set()
    metrics = {k: Counter() for k in TARGETS}
    skills = Counter()
    for entry in examples:
        if entry.get("consented") is not True:
            raise ValueError("Consent required")
        labels = entry["expected"]
        if set(labels) != set(TARGETS) | {"skills"} or not isinstance(
            labels["skills"], list
        ):
            raise ValueError("Incomplete labels")
        if archive_entries is None:
            raw = read_sample(
                root,
                entry["file"],
                {".doc", ".docx", ".txt", ".pdf", ".xls", ".xlsx"},
                intake.FILE,
            )
        else:
            raw = archive_entries[entry["file"]]
            intake.scan(raw)
        digest = hashlib.sha256(raw).digest()
        if digest in seen:
            raise ValueError("Duplicate sample")
        seen.add(digest)
        result = worker.isolated("sample" + Path(entry["file"]).suffix.lower(), raw)
        values = {}
        for f in result["fields"]:
            values.setdefault(f["field"], f["value"])
        for k, c in metrics.items():
            if labels[k] is None:
                c["absent"] += 1
                c["false_fill"] += int(k in values)
            else:
                if not isinstance(labels[k], str) or not labels[k].strip():
                    raise ValueError("Invalid label")
                c["present"] += 1
                c["correct"] += int(norm(k, values.get(k, "")) == norm(k, labels[k]))
        actual = {v.casefold() for v in result["stack"]["evidence"]}
        expected = {v.strip().casefold() for v in labels["skills"]}
        skills.update(
            tp=len(expected & actual),
            fp=len(actual - expected),
            fn=len(expected - actual),
        )
    for c in metrics.values():
        c["accuracy"] = c["correct"] / c["present"] if c["present"] else None
    denom = 2 * skills["tp"] + skills["fp"] + skills["fn"]
    skills["micro_f1"] = 2 * skills["tp"] / denom if denom else None
    meets = (
        all((metrics[k]["accuracy"] or 0) >= target for k, target in TARGETS.items())
        and (skills["micro_f1"] or 0) >= 0.85
    )
    return dict(
        samples=len(seen),
        fields=metrics,
        skills=skills,
        thresholds_met=meets,
        at_least_100=len(seen) >= 100,
    )


def inspect_manifest(path):
    root = path.resolve(strict=True).parent
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("approved") is not True:
        raise ValueError("Approval required")
    report = {"release_signoff": False}
    with patch.dict(os.environ, TV_LOCAL_MODEL="", TV_S3_BUCKET=""):
        if data.get("tracker"):
            raw = read_sample(root, data["tracker"], {".xlsx"}, 5000000)
            report["tracker"] = workbook(raw, data.get("sheet_index", 0))
        if data.get("resumes"):
            report["resumes"] = corpus(root, data["resumes"])
    if len(report) == 1:
        raise ValueError("No evidence supplied")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    try:
        report = inspect_manifest(parser.parse_args().manifest)
    except Exception as exc:
        raise SystemExit(
            "Verification stopped. Check sample permissions, labels, file format and scanner. "
            + type(exc).__name__
        ) from None
    print(json.dumps(report, indent=2))
    if ("tracker" in report and not report["tracker"]["roundtrip"]) or (
        "resumes" in report
        and not (
            report["resumes"]["thresholds_met"] and report["resumes"]["at_least_100"]
        )
    ):
        raise SystemExit(1)
