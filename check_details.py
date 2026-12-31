"""Local, aggregate-only verification of the selected-candidate workbook."""

import os
import sys
from collections import Counter
from pathlib import Path

import intake
import tracker
import worker


def exercise(archive):
    with archive.open("rb") as src:
        data = src.read(intake.LIMIT + 1)
    if len(data) > intake.LIMIT:
        raise ValueError("Archive size")
    intake.scan(data)
    rows = []
    for name, raw in intake.unpack(data):
        if not raw:
            raise ValueError("Rejected archive entry")
        intake.scan(raw)
        result = worker.isolated("sample" + Path(name).suffix.lower(), raw)
        row = dict(
            id=str(len(rows)),
            score=result["quality"]["total"],
            resume_file="sample" + Path(name).suffix.lower(),
        )
        for entry in result["fields"]:
            if entry["field"] in tracker.COLUMNS:
                row.setdefault(entry["field"], entry["value"])
        if not row.get("email") or not row.get("name"):
            raise ValueError("Review identity")
        rows.append(row)
    if not rows or len({r["email"].casefold() for r in rows}) != len(rows):
        raise ValueError("Unique identities required")
    blob = tracker.companion(rows)
    cfg = tracker.inspect(blob)["sheets"][0]
    assert len(cfg["mapping"]) == 26 and set(cfg["mapping"].values()) == set(
        tracker.MAPPED
    ) - {"name"}

    def sync(source, records, choices=None):
        return tracker.plan(
            source, records, cfg["sheet"], 1, cfg["mapping"], "sync", choices
        )

    acts, _ = sync(blob, rows)
    print("Repeat statuses", dict(Counter(a["status"] for a in acts)), flush=True)
    assert len(acts) == len(rows) and all(a["status"] == "unchanged" for a in acts)
    print(
        "Populated",
        dict(
            Counter(
                k
                for r in rows
                for k, v in tracker.split_name(r).items()
                if k in tracker.MAPPED and v
            )
        ),
        flush=True,
    )
    edited = [
        dict(
            r,
            score=88 if r["score"] != 88 else 89,
            upload_date="2026-12-01",
            resume_file="revision.pdf",
        )
        for r in rows
    ]
    actions, updated = sync(blob, edited)
    assert all(set(a["values"]) == tracker.REFRESH for a in actions)
    assert all(a["status"] == "unchanged" for a in sync(updated, edited)[0])
    # Exercise all policies on an isolated version of a matched record.
    base = next(
        r for r in rows if r.get("phone") and tracker.split_name(r)["last_name"]
    )
    contact = tracker.companion([base])
    person = tracker.split_name(base)
    for field in (
        "first_name",
        "last_name",
        "degree",
        "institution",
        "graduation_year",
        "linkedin",
        "github",
    ):
        value = {
            "first_name": "Test",
            "last_name": "Example",
            "degree": "Demo",
            "institution": "School",
            "graduation_year": "2019",
            "linkedin": "linkedin.com/in/demo",
            "github": "github.com/demo",
        }[field]
        new = dict(person, **{field: value})
        missing = tracker.companion([dict(person, **{field: ""})])
        act, changed = sync(missing, [new])
        assert act[0]["values"][field] == value
        old = dict(
            person,
            **{
                field: {
                    "graduation_year": "2001",
                    "linkedin": "linkedin.com/in/old",
                    "github": "github.com/old",
                }.get(field, "Manual")
            },
        )
        act, _ = sync(tracker.companion([old]), [new], {"2:" + field: "replace"})
        assert act[0]["status"] == "conflict" and field in act[0]["differences"]
    for blank in (True, False):
        alternate = dict(base, email="second@example.org")
        source = tracker.companion([dict(base, email="")]) if blank else contact
        assert sync(source, [alternate])[0][0]["status"] == "conflict"
        act, changed = sync(source, [alternate], {"2:match_email": "replace"})
        assert (
            act[0]["values"]["email" if blank else "alternate_email"]
            == alternate["email"]
        )
        assert sync(changed, [alternate])[0][0]["status"] == "unchanged"
    new = dict(base, phone="+12025550122")
    act, changed = sync(contact, [new])
    assert act[0]["values"]["alternate_phone"] == new["phone"]
    assert sync(changed, [new])[0][0]["status"] == "unchanged"
    fields = "location preferred_location total_experience relevant_experience company title current_ctc expected_ctc notice_period".split()
    old = dict(base, skills="SQL", stack="Data", **dict.fromkeys(fields, "Existing"))
    new = dict(
        base,
        skills="sql, Python",
        stack="data, Cloud",
        **dict.fromkeys(fields, "Reviewed"),
    )
    original = tracker.companion([old])
    assert set(sync(original, [new])[0][0]["differences"]) == set(fields)
    choices = {"2:" + k: "replace" for k in fields}
    act, changed = sync(original, [new], choices)
    assert act[0]["values"] == dict(
        skills="SQL, Python", stack="Data, Cloud", **dict.fromkeys(fields, "Reviewed")
    )
    assert sync(changed, [new])[0][0]["status"] == "unchanged"
    print(
        "Controlled contact, education, link, merge and reviewed update checks passed"
    )
    print("Supplied ZIP to companion, metadata refresh and repeat passed")


if __name__ == "__main__":
    os.environ["TV_LOCAL_MODEL"] = ""
    exercise(Path(sys.argv[1]))
