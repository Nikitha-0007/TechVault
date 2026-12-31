"""Copy-only browser sync. Parse scanned OOXML as data, never dereference links."""

import hashlib
import io
import re
import zipfile
from collections import Counter
from xml.sax.saxutils import escape

from defusedxml.ElementTree import fromstring
from openpyxl.utils import range_boundaries

from leads_copy import norm, read_rows, require
from table_preview import metadata

PARTS = re.compile(
    r"(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core)\.xml|docMetadata/LabelInfo\.xml|xl/(?:workbook\.xml|_rels/workbook\.xml\.rels|worksheets/(?:sheet\d+\.xml|_rels/sheet\d+\.xml\.rels)|theme/theme1\.xml|styles\.xml|sharedStrings\.xml|drawings/vmlDrawing\d+\.vml|printerSettings/printerSettings\d+\.bin|tables/table\d+\.xml|comments\d+\.xml|namedSheetViews/namedSheetView\d+\.xml|calcChain\.xml))"
)
FIELDS = {
    "D": "phone",
    "H": "source",
    "K": "current_ctc",
    "L": "expected_ctc",
    "M": "skills",
    "N": "notice_period",
    "P": "total_experience",
}
HEADERS = {
    "H": "source",
    "K": "current ctc",
    "L": "expecteted ctc",
    "M": "skill set",
    "N": "notice period",
    "P": "experience",
}


def inspect(raw):
    metadata(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for n in z.namelist():
            require(PARTS.fullmatch(n))
            if n.endswith(".rels"):
                for r in fromstring(z.read(n)):
                    if r.get("TargetMode", "Internal") != "Internal":
                        require(
                            r.get("Type", "").endswith("/hyperlink")
                            and n.startswith("xl/worksheets/_rels/")
                        )
            if n == "[Content_Types].xml":
                require(b"macroenabled" not in z.read(n).lower())
            if n.startswith("xl/tables/"):
                table = fromstring(z.read(n))
                left, _, right, _ = range_boundaries(table.get("ref"))
                if left <= 3 and right >= 5:
                    cols = table.findall("{*}tableColumns/{*}tableColumn")
                    require(right == 16)
                    for letter, label in HEADERS.items():
                        col = cols[ord(letter) - 64 - left]
                        require(norm(col.get("name")) == label and not list(col))
        require("[Content_Types].xml" in z.namelist())
    return read_rows(raw)


def digits(v):
    return re.sub(r"\D", "", str(v or ""))


REVIEWABLE = {
    "skills",
    "current_ctc",
    "expected_ctc",
    "notice_period",
    "total_experience",
}


def proposal(cell, strings, rich, field, text):
    if field not in REVIEWABLE or set(cell.attrib) - {"r", "s", "t"} or len(cell) != 1:
        return
    kind = cell.get("t", "n")
    v = cell.findtext("{*}v")
    if kind == "s" and v and v.isdigit() and int(v) not in rich:
        old = strings[int(v)]
    elif kind == "inlineStr" and len(cell[0]) == 1:
        old = cell.findtext("{*}is/{*}t")
    elif kind == "n" and v:
        if (
            field == "skills"
            or not re.fullmatch(r"(?:0|[1-9][0-9]{0,12})(?:\.[0-9]+)?", text)
            or float(text) == float(v)
        ):
            return
        old = v
    else:
        return
    if not old or not old.strip() or norm(old) == norm(text) or len(old) > 2000:
        return
    if field == "skills":
        known = {norm(term) for term in re.split("[,;]", old)}
        added = []
        for term in re.split("[,;]", text):
            if term.strip() and norm(term) not in known:
                known.add(norm(term))
                added.append(term.strip())
        if not added:
            return
        text = old + ", " + ", ".join(added)
        if (
            len(text) > 2000
            or not text.isprintable()
            or text.lstrip().startswith(("=", "+", "-", "@"))
            or re.search(r"_x[\da-fA-F]{4}_", text)
        ):
            return
    return old, text, kind == "n"


def plan(raw, records, options):
    require(options["sheet"] == "Leads" and options["header"] == 1)
    decisions = options.get("resolutions", {})
    review = options.get("review_existing", False)
    require(not decisions or review)
    used = set()
    selected = options["mapping"]
    require(selected and all(FIELDS.get(k) == v and v for k, v in selected.items()))
    rows = inspect(raw)
    bymail = {r[3]: r for r in rows if r[3]}
    emails = Counter(r[3] for r in rows)
    numbers = Counter(digits(r[4]) for r in rows)
    proposed = Counter(digits(r.get("phone")) for r in records)
    incoming = Counter(norm(r["email"]) for r in records)
    actions = []
    edits = {}
    for r in records:
        email = norm(r["email"])
        if not email or email not in bymail:
            continue
        part, i, name, _, phone, blank = bymail[email]
        a = dict(
            row=part.split("/")[-1][:-4] + " row " + str(i),
            status="conflict",
            values={},
            id=r["id"],
        )
        actions.append(a)
        mobile = digits(r.get("phone"))
        if (
            emails[email] != 1
            or incoming[email] != 1
            or not name
            or name != norm(r["name"])
        ):
            continue
        if mobile and (
            (phone and digits(phone) != mobile)
            or (not phone and numbers[mobile])
            or proposed[mobile] > 1
        ):
            continue
        a["status"] = "unchanged"
        edits.setdefault(part, {})[i] = (a, r, blank)
    if not actions:
        actions.append(dict(row="All tables", status="no_match", values={}))
    parts = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        shared = fromstring(z.read("xl/sharedStrings.xml"))
        rich = {
            i for i, si in enumerate(shared) if len(si) != 1 or si.find("{*}t") is None
        }
        strings = [
            "".join(t.text or "" for t in si.iter() if t.tag.endswith("}t"))
            for si in shared
        ]
        for part, changes in edits.items():
            xml = z.read(part)
            root = fromstring(xml)
            blocked = []
            for c in root.findall("{*}hyperlinks/{*}hyperlink") + root.findall(
                "{*}mergeCells/{*}mergeCell"
            ):
                blocked.append(range_boundaries(c.get("ref")))
            pending = {}
            numeric = set()
            for row in root.findall("{*}sheetData/{*}row"):
                i = int(row.get("r"))
                if i != 1 and i not in changes:
                    continue
                cells = {c.get("r"): c for c in row}
                for letter, field in selected.items():
                    key = letter + str(i)
                    c = cells.get(key)
                    if i == 1:
                        if letter != "D":
                            require(
                                c is not None
                                and c.get("t") == "s"
                                and norm(strings[int(c.findtext("{*}v"))])
                                == HEADERS[letter]
                            )
                        continue
                    a, r, blank = changes[i]
                    if (
                        c is None
                        or c.find("{*}f") is not None
                        or (not len(c) and set(c.attrib) - {"r", "s"})
                    ):
                        continue
                    if any(
                        l <= ord(letter) - 64 <= h and t <= i <= b
                        for l, t, h, b in blocked
                    ):
                        continue
                    text = str(r[field] if r.get(field) is not None else "").strip()
                    if not text:
                        continue
                    if field == "phone":
                        text = re.sub(r"[ ().-]", "", text)
                        if not blank or not re.fullmatch(r"\+?[0-9]{7,15}", text):
                            continue
                    elif text.startswith(("=", "+", "-", "@")):
                        continue
                    if (
                        len(text) > 2000
                        or not text.isprintable()
                        or re.search(r"_x[\da-fA-F]{4}_", text)
                    ):
                        continue
                    if len(c):
                        change = (
                            proposal(c, strings, rich, field, text) if review else None
                        )
                        if not change:
                            continue
                        old, text, is_number = change
                        token = hashlib.sha256(
                            repr((part, key, r["id"], old, text)).encode()
                        ).hexdigest()
                        choice = decisions.get(token, "keep")
                        used.add(token)
                        a.setdefault("proposals", []).append(
                            dict(
                                token=token,
                                field=field,
                                existing=old,
                                incoming=text,
                                choice=choice,
                            )
                        )
                        if choice != "replace":
                            continue
                        if is_number:
                            numeric.add(key)
                    pending[key] = text
                    a["values"][field] = text
                    a["status"] = "update"
            if not pending:
                continue
            remaining = pending.copy()

            def replace(match):
                key = match[1].decode()
                if key not in pending:
                    return match[0]
                v = remaining.pop(key)
                if key in numeric:
                    return re.sub(
                        rb"<v>[^<]*</v>",
                        lambda _: b"<v>" + v.encode() + b"</v>",
                        match[0],
                    )
                return (
                    b'<c r="'
                    + match[1]
                    + b'"'
                    + (match[2] or b"")
                    + b' t="inlineStr"><is><t>'
                    + escape(v).encode()
                    + b"</t></is></c>"
                )

            parts[part] = re.sub(
                rb'<c r="([A-Z]+[0-9]+)"( s="[0-9]+")?(?: t="(?:s|n|inlineStr)")?(?:/>|><v>[^<]*</v></c>|><is><t(?: xml:space="preserve")?>[^<]*</t></is></c>)',
                replace,
                xml,
            )
            require(not remaining)
            verified = {
                c.get("r"): c.findtext(
                    "{*}v" if c.get("r") in numeric else "{*}is/{*}t"
                )
                for c in fromstring(parts[part]).findall("{*}sheetData/{*}row/{*}c")
                if c.get("r") in pending
            }
            require(verified == pending)
        require(set(decisions) <= used)
        if not parts:
            return actions, raw
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            dst.comment = z.comment
            for n in z.namelist():
                dst.writestr(n, parts[n] if n in parts else z.read(n))
        with zipfile.ZipFile(out) as check:
            require(
                check.namelist() == z.namelist()
                and all(
                    check.read(n) == (parts[n] if n in parts else z.read(n))
                    for n in z.namelist()
                )
            )
        return actions, out.getvalue()
