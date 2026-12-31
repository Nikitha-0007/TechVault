"""Deterministic, synthetic duration benchmark with known overlapping jobs."""

import calendar
import json
import random
from pathlib import Path

from intelligence import classify
from sections import parse_sections


def stamp(index, style):
    year, month = divmod(index, 12)
    year += 1990
    month += 1
    return [
        f"{year}-{month:02d}",
        f"{calendar.month_abbr[month]} {year}",
        f"{calendar.month_name[month]} {year}",
        f"{year}/{month:02d}",
    ][style]


def run():
    rng = random.Random(376)
    failures = []
    overlaps = 0
    for n in range(100):
        start = rng.randrange(0, 200)
        length = rng.randrange(8, 60)
        delay = rng.randrange(0, 80)
        second = rng.randrange(3, 65)
        overlap = max(0, min(length - delay, second))
        overlaps += int(overlap > 0)
        expected = length + second - overlap
        lines = ["Example Person", "Work experience"]
        for i, (at, duration) in enumerate([(start, length), (start + delay, second)]):
            span = (
                stamp(at, n % 4)
                + [" - ", " to "][i]
                + stamp(at + duration - 1, (n + 1) % 4)
            )
            lines.extend(["Developer", f"Sample {i} | {span}"])
        result = parse_sections("\n".join(lines), lambda *args: None, classify)
        actual = result["estimated_months"].get("total")
        if actual != expected:
            failures.append(dict(case=n, expected=expected, actual=actual))
    report = dict(
        synthetic=True,
        profiles=100,
        overlapping=overlaps,
        exact_months=100 - len(failures),
        failures=failures,
    )
    Path("docs/experience.json").write_text(json.dumps(report, indent=2))
    print(report["exact_months"], "of 100 exact", overlaps, "with overlaps")
    assert not failures


if __name__ == "__main__":
    run()
