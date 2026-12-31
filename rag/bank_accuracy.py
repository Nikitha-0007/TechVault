"""Aggregate evidence checks without emitting resume text or contact details."""

import json
import re
from collections import Counter
from pathlib import Path

from rag.bank_load import base, field, inventory, key, name, read

tests = {
    "name": r"(?:candidate(?:'s)?\s+|full\s+)?name",
    "company": r"current(?:ly working (?:at|with)|\s+(?:company|employer|organization|organisation))(?:\s+name)?",
    "title": r"(?:current\s+)?(?:designation|job title)",
    "email": r"(?:e[- ]?mail)(?:\s*(?:id|address))?",
    "phone": r"(?:mobile|contact|phone|cell)(?:\s*(?:number|no\.?))?",
}


def normalize(k, s):
    if k == "phone":
        return re.sub(r"\D", "", s)[-10:]
    if k == "email":
        return s.lower().strip(" .")
    return re.sub(r"[\W_]", "", s.lower())


def run():
    stats = Counter()
    for h, v in inventory.items():
        if not v:
            continue
        data = read(h)
        if "result" not in data:
            stats["unreadable"] += 1
            continue
        stats["readable"] += 1
        r = data["result"]
        text = "\n".join(data["pages"])
        for f in r["fields"]:
            stats["field_count"] += 1
            stats["exact_offsets"] += int(text[f["start"] : f["end"]] == f["value"])
        for k, pattern in tests.items():
            actual = field(r, k)
            if actual:
                stats[k + "_present"] += 1
            found = re.search(
                r"(?im)^[ \t]*"
                + pattern
                + r"[ \t]*[:\-–][ \t]*([^\n|;\t]{3,95})[ \t]*(?=[\n|;\t]|$)",
                text[:6000],
            )
            if not found:
                continue
            ref = found[1].strip()
            if k == "phone" and not re.fullmatch(r"[\d ().+-]+", ref):
                continue
            if k == "phone" and len(normalize(k, ref)) != 10:
                continue
            if k == "email" and not re.fullmatch(
                r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", ref
            ):
                continue
            if k in ("name", "company", "title") and (
                re.search(r"[@:;]|\d{4}", ref)
                or len(ref.split()) > 8
                or len(normalize(k, ref)) < 4
            ):
                continue
            stats[k + "_references"] += 1
            stats[k + "_first_match"] += int(normalize(k, ref) == normalize(k, actual))
            stats[k + "_any_match"] += int(
                any(
                    f["field"] == k and normalize(k, ref) == normalize(k, f["value"])
                    for f in r["fields"]
                )
            )
        n = name(r)
        if n and len(key(n)) >= 6:
            stats["names_compared"] += 1
            stats["filename_agrees"] += int(key(n) in key(Path(v[1]).stem))
        if r["instruction_warning"]:
            stats["warning"] += 1
    print(dict(stats))
    (base / "accuracy.json").write_text(json.dumps(stats))


if __name__ == "__main__":
    run()
