"""Evidence-based extraction for sectioned resumes and dated job histories."""

import calendar
import re
from datetime import date

MONTHS = {
    label.casefold(): i
    for names in (calendar.month_name, calendar.month_abbr)
    for i, label in enumerate(names)
    if label
}
MONTHS["sept"] = 9
DATE = r"(?:[A-Za-z]{3,9}\.?\s+(?:19|20)\d\d|(?:19|20)\d\d[-/](?:0[1-9]|1[012]))"
RANGE = re.compile(
    rf"(?P<start>{DATE})\s*(?:-|–|—|to)\s*(?P<end>{DATE}|present|current|now)\b", re.I
)


def month(s):
    if s.lower() in ("present", "current", "now"):
        today = date.today()
        return today.year * 12 + today.month
    if s[0].isdigit():
        y, n = map(int, re.split("[-/]", s))
        return y * 12 + n
    word, year = s.split()
    return int(year) * 12 + MONTHS[word.lower().strip(".")]


def parse_sections(text, record, classify):
    lines = [
        (x.group().strip(), x.start() + len(x.group()) - len(x.group().lstrip()))
        for x in re.finditer(r"[^\r\n]+", text)
        if x.group().strip()
    ]
    section = None
    periods = {}
    evidence = []
    jobs = []
    for i, (line, pos) in enumerate(lines):
        heading = line.casefold().strip(" :")
        if heading in (
            "summary",
            "professional summary",
            "career objective",
            "profile",
            "career summary",
        ):
            section = "summary"
            if (
                i == 1
                and re.fullmatch(r"[A-Z][a-zA-Z]{1,30}", lines[0][0])
                and lines[0][0].lower()
                not in {"resume", "profile", "summary", "candidate", "confidential"}
            ):
                record("name", lines[0][0], "header-v1", lines[0][1])
            continue
        if heading in (
            "work experience",
            "professional experience",
            "employment history",
            "work history",
            "experience",
            "employment",
            "career history",
        ):
            section = "employment"
            continue
        if heading in (
            "education",
            "academic qualifications",
            "academics",
            "educational qualifications",
        ):
            section = "education"
            continue
        if heading in ("certifications", "professional certifications", "certificates"):
            section = "certifications"
            continue
        if heading in (
            "skills",
            "technical skills",
            "technical skills & tools",
            "tools",
            "technical expertise",
            "tools and technologies",
        ):
            section = "tools"
            continue
        if heading in (
            "projects",
            "personal projects",
            "interests",
            "awards",
            "languages",
            "personal details",
            "soft skills",
        ):
            section = None
            continue
        if section == "summary":
            record("summary", line, "section-v1", pos)
            years = re.search(r"\b\d{1,2}(?:\.\d+)?\+?\s+(?:years?|yrs?)\b", line, re.I)
            if years:
                record("total_experience", years[0], "stated-v1", pos + years.start())
            section = None
        elif section == "certifications" and len(line) < 180:
            record("certifications", line, "section-v1", pos)
        elif section == "education":
            record("degree", line.split("|")[0].strip(), "education-line-v1", pos)
            year = re.search(r"\b(?:19|20)\d\d\b", line)
            if year:
                record(
                    "graduation_year", year[0], "education-line-v1", pos + year.start()
                )
        elif section == "tools" and ":" in line:
            raw = line.split(":", 1)[1].strip()
            record("tools", raw, "section-v1", pos + line.index(raw))
        span = RANGE.search(line)
        if not span:
            continue
        try:
            a, b = month(span["start"]), month(span["end"])
        except (KeyError, ValueError):
            continue
        if a > b or b - a > 720:
            continue
        company = line[: span.start()].strip(" |,-–—")
        pair = (
            section == "employment"
            and "|" in line[: span.start()]
            and 1 < len(company) <= 100
        )
        if not pair and not re.search(
            r"\b(job|employment|employer|developer|engineer|consultant|analyst|experience|manager|architect)\b",
            line,
            re.I,
        ):
            continue
        skills = classify(line)["evidence"] if not pair else {}
        for key in ["total", *skills]:
            periods.setdefault(key, set()).update(range(a, b + 1))
        evidence.append(dict(line=text.count("\n", 0, pos) + 1, range=span[0]))
        if pair:
            title, at = lines[i - 1] if i else ("", 0)
            if (
                len(title) > 100
                or title.lower().endswith("experience")
                or title.endswith(".")
            ):
                title = ""
            jobs.append((company, pos, title, at, span, line))
    for company, pos, title, at, span, line in jobs:
        current = span["end"].lower() in ("current", "present", "now")
        record(
            "company" if current else "previous_companies",
            company,
            "employment-v1",
            pos + line.index(company),
        )
        if title:
            record(
                "title" if current else "previous_titles", title, "employment-v1", at
            )
        record("employment_history", line, "employment-v1", pos)
        for key in ("start", "end"):
            record(
                "employment_" + key, span[key], "employment-v1", pos + span.start(key)
            )
    return dict(
        estimated_months={k: len(v) for k, v in periods.items()},
        evidence=evidence,
        as_of=date.today().isoformat(),
    )
