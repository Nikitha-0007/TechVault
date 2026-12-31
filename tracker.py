"""Conservative import and copy-only export of simple trackers."""

import io
import re
import zipfile
from collections import Counter
from copy import copy

from defusedxml.ElementTree import fromstring
from openpyxl import Workbook, load_workbook
from openpyxl.formula.translate import Translator
from openpyxl.utils import get_column_letter, range_boundaries

from attributes import valid

COLUMNS = "name email phone linkedin company title location skills total_experience notice_period degree score stack source alternate_email alternate_phone preferred_location relevant_experience current_ctc expected_ctc institution graduation_year github resume_file upload_date".split()
ALIASES = {k.replace("_", " "): k for k in COLUMNS} | {
    "rname": "name",
    "contact": "phone",
    "candidate name": "name",
    "full name": "name",
    "email id": "email",
    "e mail": "email",
    "mobile": "phone",
    "contact no": "phone",
    "current company": "company",
    "designation": "title",
    "current city": "location",
    "key skills": "skills",
    "experience": "total_experience",
    "total exp": "total_experience",
    "qualification": "degree",
    "ats score": "score",
    "tech stack": "stack",
    "ctc": "current_ctc",
    "ectc": "expected_ctc",
    "university": "institution",
    "year": "graduation_year",
    "current designation": "title",
    "preferred city": "preferred_location",
    "mobile 2": "alternate_phone",
    "relevant exp": "relevant_experience",
}


MAPPED = COLUMNS + ["first_name", "last_name"]
ALIASES.update(
    {
        "first name": "first_name",
        "last name": "last_name",
        "education": "degree",
        "alternate mobile": "alternate_phone",
        "alternate email id": "alternate_email",
        "preferred location": "preferred_location",
        "notice period": "notice_period",
    }
)
FILL_ONLY = {
    "name",
    "first_name",
    "last_name",
    "phone",
    "alternate_phone",
    "alternate_email",
    "linkedin",
    "github",
    "degree",
    "institution",
    "graduation_year",
}
REFRESH = {"score", "resume_file", "upload_date"}


def split_name(row):
    parts = str(row.get("name") or "").split(maxsplit=1)
    return {
        "first_name": parts[0] if parts else "",
        "last_name": parts[1] if len(parts) > 1 else "",
    } | row


def safe(v):
    text = str(v if v is not None else "")
    return (
        "'" + text
        if text.lstrip().startswith(("=", "+", "-", "@"))
        or text.startswith(("\t", "\r", "\n"))
        else text
    )


def dump(wb):
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


DETAIL_SHEET = "TechVault Details"


DETAIL_FIELDS = ["first_name", "last_name"] + [k for k in COLUMNS if k != "name"]


def is_details(sheet):
    return sheet.title == DETAIL_SHEET or set(DETAIL_FIELDS).issubset(
        str(c.value or "").strip().lower() for c in sheet[1]
    )


def companion(rows):
    return export([split_name(r) for r in rows], DETAIL_FIELDS, title=DETAIL_SHEET)


def export(rows, columns, title=None):
    wb = Workbook()
    sheet = wb.active
    if title:
        sheet.title = title
        sheet.freeze_panes = "C2"
    sheet.append(columns)
    for r in rows:
        sheet.append(
            [r[k] if type(r.get(k)) is int else safe(r.get(k)) for k in columns]
        )
    return dump(wb)


def read(raw):
    if raw.startswith(b"\xd0\xcf"):
        import xlrd

        x = xlrd.open_workbook(file_contents=raw, on_demand=True)
        w = Workbook()
        w.remove(w.active)
        for sheet in x.sheets():
            if sheet.nrows * sheet.ncols > 100000:
                raise ValueError("Too large")
            tab = w.create_sheet(sheet.name)
            for n in range(sheet.nrows):
                tab.append(sheet.row_values(n))
        return w
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members = z.infolist()
        if (
            len(set(z.namelist())) != len(members)
            or len(members) > 200
            or sum(m.file_size for m in members) > 16000000
        ):
            raise ValueError("Expansion limit")
        for m in members:
            if not re.fullmatch(
                r"(?:\[Content_Types\].xml|_rels/.rels|docProps/(?:core|app).xml|xl/(?:workbook.xml|styles.xml|sharedStrings.xml|theme/theme1.xml|_rels/workbook.xml.rels|worksheets/sheet\d+\.xml|worksheets/_rels/sheet\d+\.xml\.rels|tables/table\d+\.xml))",
                m.filename,
            ):
                raise ValueError("Unsupported workbook component")
            if m.filename.endswith(".rels"):
                for rel in fromstring(z.read(m)):
                    if rel.get("TargetMode", "Internal") != "Internal":
                        raise ValueError("External links")
                    if m.filename.startswith("xl/worksheets/") and (
                        not rel.get("Type", "").endswith("/table")
                        or not re.fullmatch(
                            r"(?:/xl/|\.\./)tables/table\d+\.xml", rel.get("Target", "")
                        )
                    ):
                        raise ValueError("Unsupported worksheet relationship")
            if m.filename.startswith("xl/tables/") and b"extLst" in z.read(m):
                raise ValueError("Unsupported table extension")
            if "worksheets/" in m.filename:
                data = z.read(m)
                if b"extLst" in data or data.count(b"<c ") > 100000:
                    raise ValueError("Unsupported sheet")
    w = load_workbook(io.BytesIO(raw))
    if any(s.max_row * s.max_column > 100000 or s.protection.sheet for s in w):
        raise ValueError("Protected or oversized sheet")
    return w


def inspect(raw):
    wb = read(raw)
    reports = []
    for s in wb:

        def check(n):
            cells = [str(c.value or "") for c in s[n]]
            mapping = {
                str(i): ALIASES.get(re.sub(r"[_-]", " ", v.strip().lower()), "")
                for i, v in enumerate(cells, 1)
            }
            return sum(bool(k) for k in mapping.values()), n, cells, mapping

        _, n, headers, mapping = max(
            (check(i) for i in range(1, min(s.max_row, 30) + 1)), key=lambda x: x[0]
        )
        reports.append(
            dict(
                sheet=s.title,
                details=is_details(s),
                header=n,
                headers=headers,
                mapping=mapping,
                rows=s.max_row,
                formulas=sum(c.data_type == "f" for row in s for c in row),
                types=[
                    sorted({c.data_type for c in col if c.value is not None})
                    for col in s.columns
                ],
            )
        )
    return dict(sheets=reports, fields=MAPPED, legacy=raw.startswith(b"\xd0\xcf"))


def sync_table(sheet, header, cols):
    if not sheet.tables:
        return None
    if len(sheet.tables) != 1:
        raise ValueError("Select a worksheet with one candidate table")
    table = next(iter(sheet.tables.values()))
    start, top, end, bottom = range_boundaries(table.ref)
    if (
        top != header
        or bottom != sheet.max_row
        or table.totalsRowCount
        or table.totalsRowShown
        or table.headerRowCount != 1
        or not all(start <= col <= end for col in cols.values())
        or any(c.calculatedColumnFormula is not None for c in table.tableColumns)
    ):
        raise ValueError("Unsupported totals, calculated columns or table range")
    return table


def grow(ref, prior, last, header):
    if not ref or prior == last:
        return ref
    start, top, end, bottom = range_boundaries(ref)
    if top != header or bottom != prior:
        raise ValueError("Filter does not cover candidate rows")
    return f"{get_column_letter(start)}{top}:{get_column_letter(end)}{last}"


def plan(raw, rows, sheet, header, mapping, direction, resolutions=None):
    resolutions = resolutions or {}
    if direction == "sync" and raw.startswith(b"\xd0\xcf"):
        raise ValueError("Legacy import only")
    wb = read(raw)
    s = wb[sheet]
    selected_only = is_details(s)
    if selected_only and (direction != "sync" or header != 1):
        raise ValueError(
            "Candidate details require selected-row sync with headers in row one"
        )
    cols = {k: int(i) for i, k in mapping.items() if k}
    if (
        "email" not in cols
        or ("name" not in cols and not {"first_name", "last_name"} <= cols.keys())
        or len(set(cols.values())) != len(cols)
        or set(cols) - set(MAPPED)
        or len(cols) != sum(bool(k) for k in mapping.values())
        or not 1 <= header <= s.max_row
        or not all(1 <= i <= s.max_column for i in cols.values())
    ):
        raise ValueError("Map name and email once and check header")
    table = sync_table(s, header, cols) if direction == "sync" else None
    before = {
        t.title: {
            c.coordinate: (c.value, c.number_format)
            for row in t
            for c in row
            if c.value is not None
        }
        for t in wb
    }
    data = {}
    for i in range(header + 1, s.max_row + 1):
        values = {
            k: str(s.cell(i, j).value if s.cell(i, j).value is not None else "").strip()
            for k, j in cols.items()
        }
        if any(values.values()):
            if "name" not in cols:
                values["name"] = " ".join(
                    (values["first_name"], values["last_name"])
                ).strip()
            data[i] = values
    rows = [split_name(r) for r in rows]
    counts = Counter(x["email"].lower() for x in data.values())
    bymail = {r["email"].lower(): r for r in rows if r.get("email")}

    def ident(x):
        return {
            ("phone", re.sub(r"\D", "", str(x.get("phone", "")))),
            ("linkedin", str(x.get("linkedin", "")).lower().rstrip("/")),
            ("name", str(x.get("name", "")).strip().casefold()),
        }

    identities = {k for r in rows for k in ident(r) if k[1]}
    # A secondary match requires both a unique contact and a matching name.
    secondary = {}
    for mail, row in bymail.items():
        for field, value in ident(row):
            if value and field in ("phone", "linkedin"):
                secondary.setdefault((field, value), set()).add(mail)
    actions = []
    seen = set()

    def note(i, status, **kwargs):
        actions.append(dict(row=i, status=status, **kwargs))

    def put(i, k, v):
        cell = s.cell(i, cols[k])
        if cell.data_type == "f":
            raise ValueError("Formula protected")
        cell.value = safe(v)
        before[s.title][cell.coordinate] = (cell.value, cell.number_format)

    for i, x in data.items():
        email = x["email"].lower()
        seen.add(email)
        if (
            (not email and direction != "sync")
            or (email and (not valid("email", email) or counts[email] != 1))
            or any(s.cell(i, j).data_type == "f" for j in cols.values())
        ):
            note(i, "conflict")
            continue
        if any(
            v
            and (
                len(v) > 1000
                or (
                    k
                    in (
                        "phone",
                        "alternate_phone",
                        "alternate_email",
                        "linkedin",
                        "github",
                        "graduation_year",
                    )
                    and not valid(k, v.lstrip("'"))
                )
            )
            for k, v in x.items()
        ):
            note(i, "conflict")
            continue
        r = bymail.get(email)
        changes = {}
        if not r and direction == "sync":
            candidates = set().union(*(secondary.get(k, set()) for k in ident(x)))
            if len(candidates) == 1:
                mail = next(iter(candidates))
                other = bymail[mail]
                if (
                    x["name"].casefold() == other["name"].strip().casefold()
                    and mail not in seen
                    and not counts[mail]
                ):
                    seen.add(mail)
                    decision = resolutions.get(f"{i}:match_email")
                    if (
                        not decision
                        and email
                        and x.get("alternate_email", "").casefold() == mail
                    ):
                        note(
                            i,
                            "unchanged",
                            reason="Alternate already recorded. Verify primary identity before other changes.",
                        )
                        continue
                    if decision == "keep":
                        note(i, "skip")
                        continue
                    if decision != "replace":
                        note(
                            i,
                            "conflict",
                            differences={
                                "match_email": {
                                    "existing": email or "No email",
                                    "incoming": mail,
                                }
                            },
                        )
                        continue
                    if not email:
                        changes["email"] = other["email"]
                    elif (
                        "alternate_email" in cols
                        and not x["alternate_email"]
                        and not other.get("alternate_email")
                    ):
                        changes["alternate_email"] = other["email"]
                    elif x.get("alternate_email", "").casefold() != mail:
                        note(i, "conflict", reason="No free alternate email")
                        continue
                    r = other
            if not email and not r:
                note(i, "conflict", reason="No unique verified contact")
                continue
        if not r:
            if direction == "sync":
                note(i, "skip")
                continue
            if (
                not x["name"]
                or len(x["name"]) > 120
                or len(email) > 254
                or ident(x) & identities
            ):
                note(i, "conflict")
                continue
            note(i, "create", values=x)
            identities.update(k for k in ident(x) if k[1])
            continue
        conflict = {}
        for k, v in x.items():
            if k not in cols or k == "email":
                continue
            db = str(r.get(k) if r.get(k) is not None else "").strip()
            incoming, existing = (v, db) if direction == "import" else (db, v)
            if not incoming or incoming == existing or safe(incoming) == existing:
                continue
            if direction == "import" and k in (
                "score",
                "stack",
                "source",
                "resume_file",
                "upload_date",
            ):
                continue
            if existing and not (direction == "sync" and k in REFRESH):
                if k == "phone" and re.sub(r"\D", "", incoming) == re.sub(
                    r"\D", "", existing
                ):
                    continue
                if k == "phone" and "alternate_phone" in cols:
                    target = x if direction == "sync" else r
                    other = r if direction == "sync" else x
                    alt = str(target.get("alternate_phone") or "")
                    if re.sub(r"\D", "", alt) == re.sub(r"\D", "", incoming):
                        continue
                    if not alt and not other.get("alternate_phone"):
                        changes["alternate_phone"] = incoming
                        continue
                if k in ("skills", "stack"):
                    parts = [v.strip() for v in re.split("[,;]", existing) if v.strip()]
                    keys = {v.casefold() for v in parts}
                    additions = []
                    for term in re.split("[,;]", incoming):
                        term = term.strip()
                        if term and term.casefold() not in keys:
                            additions.append(term)
                            keys.add(term.casefold())
                    if not additions:
                        continue
                    incoming = existing + ", " + ", ".join(additions)
                    if incoming == existing:
                        continue
                else:
                    choice = resolutions.get(f"{i}:{k}")
                    if choice == "keep":
                        continue
                    if choice != "replace" or k in FILL_ONLY:
                        conflict[k] = {"existing": existing, "incoming": incoming}
                        continue
            changes[k] = incoming
        if conflict:
            note(i, "conflict", differences=conflict)
            continue
        note(i, "update" if changes else "unchanged", id=r["id"], values=changes)
        if direction == "sync":
            for k, v in changes.items():
                put(i, k, v)
    if direction == "sync":
        known = {k for x in data.values() for k in ident(x) if k[1]}
        template = s.max_row
        for row in rows:
            if not row.get("email"):
                note(None, "conflict", id=row["id"], reason="Missing verified email")
        for mail, r in bymail.items():
            if selected_only or mail in seen:
                continue
            if ident(r) & known:
                note(None, "conflict")
                continue
            i = s.max_row + 1
            if template > header:
                for j in range(1, s.max_column + 1):
                    old = s.cell(template, j)
                    new = s.cell(i, j)
                    new._style = copy(old._style)
                    if old.data_type == "f":
                        if j in cols.values():
                            raise ValueError("Formula column mapped")
                        new.value = Translator(
                            old.value, origin=old.coordinate
                        ).translate_formula(new.coordinate)
            for k in cols:
                if r.get(k) is not None:
                    put(i, k, r[k])
            note(i, "append", id=r["id"])
        if table:
            table.ref = grow(table.ref, template, s.max_row, header)
            if table.autoFilter:
                table.autoFilter.ref = table.ref
        if s.auto_filter.ref:
            s.auto_filter.ref = grow(s.auto_filter.ref, template, s.max_row, header)
        output = dump(wb)
        check = read(output)
        if check.sheetnames != wb.sheetnames:
            raise ValueError("Sheets changed")
        for source in wb:
            restored = check[source.title]
            if (
                source.freeze_panes != restored.freeze_panes
                or source.auto_filter.ref != restored.auto_filter.ref
                or dict(source.tables.items()) != dict(restored.tables.items())
            ):
                raise ValueError("Table or filter changed")
            for row in source:
                for cell in row:
                    if (
                        cell.has_style
                        and cell._style != restored[cell.coordinate]._style
                    ):
                        raise ValueError("Cell formatting changed")
        for title, cells in before.items():
            for addr, (v, fmt) in cells.items():
                cell = check[title][addr]
                if cell.value != (None if v == "" else v) or cell.number_format != fmt:
                    raise ValueError("Workbook validation failed")
    else:
        output = None
    return actions, output
