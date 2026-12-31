import argparse
import json
import os
import re
from collections import Counter
from pathlib import Path

import intake
import leads_copy as lc
import worker


def agreement(rows, profiles):
    """Cross-check identity by the other contact field, without inferring accuracy."""

    def digits(v):
        return re.sub(r"[^0-9]", "", str(v or ""))

    summary = {}
    for label, index, normal, other, other_index, compare in (
        ("email", 3, lc.norm, "phone", 4, digits),
        ("phone", 4, digits, "email", 3, lc.norm),
    ):
        lookup = {}
        for row in rows:
            value = normal(row[index])
            if value and (index != 4 or 7 <= len(value) <= 15):
                lookup.setdefault(value, []).append(row)
        counts = Counter()
        for f in profiles:
            key = normal(f.get(label, ""))
            matches = lookup.get(key, [])
            if len(matches) != 1:
                counts["ambiguous" if matches else "unmatched"] += 1
                continue
            counts["unique"] += 1
            row = matches[0]
            for field, i, canon in (
                ("name", 2, lc.norm),
                (other, other_index, compare),
            ):
                a, b = canon(f.get(field, "")), canon(row[i])
                state = (
                    "missing" if not a or not b else "same" if a == b else "different"
                )
                counts[field + "_" + state] += 1
                if state == "different" and field == "phone":
                    short, long = sorted((a, b), key=len)
                    if (
                        len(short) >= 10
                        and 1 <= len(long) - len(short) <= 3
                        and long.endswith(short)
                    ):
                        counts["possible_phone_prefix"] += 1
                if state == "different" and field == "name":
                    words = [re.findall(r"[^\W_]+", v) for v in (a, b)]
                    if words[0] and "".join(words[0]) == "".join(words[1]):
                        counts["name_spacing_or_punctuation"] += 1
                    elif words[0] and sorted(words[0]) == sorted(words[1]):
                        counts["name_word_order"] += 1
        summary[label] = dict(counts)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Local aggregate ZIP match preview. Writes no records."
    )
    parser.add_argument("workbook", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--agreement", action="store_true")
    args = parser.parse_args()
    profiles = []
    os.environ["TV_LOCAL_MODEL"] = ""
    with args.workbook.open("rb") as f:
        rows = lc.inspect_leads(f.read(5000001))
    with args.archive.open("rb") as f:
        z = f.read(intake.LIMIT + 1)
    if len(z) > intake.LIMIT:
        raise ValueError("ZIP too large")
    intake.scan(z)
    counts = Counter()
    for filename, b in intake.unpack(z):
        if not b:
            counts["rejected"] += 1
            continue
        intake.scan(b)
        result = worker.isolated("sample" + Path(filename).suffix.lower(), b)
        fields = {}
        for f in result["fields"]:
            fields.setdefault(f["field"], f["value"])
        profiles.append(fields)
        counts["parsed"] += 1
        mail = lc.norm(fields.get("email", ""))
        matched = [r for r in rows if mail and mail == r[3]]
        if len(matched) != 1:
            counts["duplicate" if matched else "unmatched"] += 1
        elif not fields.get("name") or lc.norm(fields.get("name", "")) != matched[0][2]:
            counts["name_conflict"] += 1
        elif matched[0][-1]:
            counts["review"] += 1
        else:
            counts["occupied_or_protected"] += 1
    if args.agreement:
        print(
            json.dumps(
                dict(
                    parsed=len(profiles),
                    matches=agreement(rows, profiles),
                    independent_labels=False,
                )
            )
        )
    else:
        print(dict(counts))
