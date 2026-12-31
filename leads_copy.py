"""Offline copy-only fill of a reviewed missing mobile in the confirmed Leads layout."""

import argparse
import getpass
import io
import re
import zipfile
from pathlib import Path

from defusedxml.ElementTree import fromstring
from openpyxl.utils import range_boundaries

from table_preview import preview


def require(condition):
    if not condition:
        raise ValueError("Unsupported layout, ambiguous identity or protected cell")


def norm(v):
    return " ".join(v.split()).casefold()


def inspect_leads(raw):
    preview(raw)
    return read_rows(raw)


def read_rows(raw):
    rows = []
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(
            not any(
                n.lower().startswith("_xmlsignatures/")
                or n.lower().endswith("vbaproject.bin")
                for n in z.namelist()
            )
        )
        strings = [
            "".join(t.text or "" for t in si.iter() if t.tag.endswith("}t"))
            for si in fromstring(z.read("xl/sharedStrings.xml"))
        ]

        def value(c):
            if c is None or c.find("{*}f") is not None:
                return ""
            v = c.findtext("{*}v", "")
            if c.get("t") == "s":
                require(v.isdigit() and int(v) < len(strings))
                return strings[int(v)]
            if c.get("t") == "inlineStr":
                return c.findtext("{*}is/{*}t", "")
            return v

        for part in [
            n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)
        ]:
            rel = "xl/worksheets/_rels/" + part.split("/")[-1] + ".rels"
            if rel not in z.namelist():
                continue
            root = fromstring(z.read(part))
            require(root.find("{*}sheetProtection") is None)
            ids = {
                c.get(
                    "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
                )
                for c in root.findall("{*}tableParts/{*}tablePart")
            }
            limits = []
            for r in fromstring(z.read(rel)):
                if r.get("Id") not in ids or not r.get("Type", "").endswith("/table"):
                    continue
                target = r.get("Target", "")
                require(
                    re.fullmatch(r"\.\./tables/table\d+\.xml", target)
                    and r.get("TargetMode", "Internal") == "Internal"
                )
                table = fromstring(z.read("xl/" + target[3:]))
                left, top, right, last = range_boundaries(table.get("ref"))
                cols = table.findall("{*}tableColumns/{*}tableColumn")
                if not left <= 3 or right < 5:
                    continue
                require(
                    [norm(c.get("name")) for c in cols[3 - left : 6 - left]]
                    == ["rname", "contact", "email"]
                )
                require(
                    top == 1
                    and table.get("totalsRowCount", "0") == "0"
                    and not list(cols[4 - left])
                )
                limits.append(last)
            if not limits:
                continue
            require(len(limits) == 1)
            blocked = []
            for c in root.findall("{*}hyperlinks/{*}hyperlink") + root.findall(
                "{*}mergeCells/{*}mergeCell"
            ):
                a, b, d, e = range_boundaries(c.get("ref"))
                if a <= 4 <= d:
                    blocked.append((b, e))
            seen = set()
            for row in root.findall("{*}sheetData/{*}row"):
                i = int(row.get("r"))
                if i > limits[0]:
                    continue
                require(i not in seen)
                seen.add(i)
                cells = {c.get("r"): c for c in row}
                require(len(cells) == len(row))
                name, phone, email = [cells.get(k + str(i)) for k in "CDE"]
                if i == 1:
                    require(
                        [norm(value(c)) for c in (name, phone, email)]
                        == ["rname", "contact", "email"]
                    )
                    continue
                blank = (
                    phone is not None
                    and not len(phone)
                    and set(phone.attrib) <= {"r", "s"}
                    and not any(b <= i <= e for b, e in blocked)
                )
                rows.append(
                    (
                        part,
                        i,
                        norm(value(name)),
                        norm(value(email)),
                        value(phone),
                        blank,
                    )
                )
            require(1 in seen)
    require(rows)
    return rows


def fill(raw, name, email, mobile):
    require(
        re.fullmatch(r"\+?[0-9]{7,15}", mobile)
        and norm(name)
        and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
    )
    rows = inspect_leads(raw)
    matches = [r for r in rows if r[3] == norm(email)]
    require(len(matches) == 1 and matches[0][2] == norm(name))
    part, i, _, _, old, blank = matches[0]
    if old == mobile:
        return raw
    require(
        blank and not any(re.sub(r"\D", "", r[4]) == mobile.lstrip("+") for r in rows)
    )
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src:
        xml = src.read(part)
        pattern = rb'<c r="D' + str(i).encode() + rb'"(?: s="[0-9]+")?/>'
        hits = list(re.finditer(pattern, xml))
        require(len(hits) == 1)
        hit = hits[0]
        replacement = (
            hit.group()[:-2]
            + b' t="inlineStr"><is><t>'
            + mobile.encode()
            + b"</t></is></c>"
        )
        updated = xml[: hit.start()] + replacement + xml[hit.end() :]
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            dst.comment = src.comment
            for n in src.namelist():
                dst.writestr(n, updated if n == part else src.read(n))
        with zipfile.ZipFile(out) as check:
            require(check.namelist() == src.namelist())
            for n in src.namelist():
                require(check.read(n) == (updated if n == part else src.read(n)))
    result = out.getvalue()
    after = inspect_leads(result)
    require(
        after
        == [
            (p, j, n, e, mobile, False) if (p, j) == (part, i) else (p, j, n, e, v, b)
            for p, j, n, e, v, b in rows
        ]
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    with args.source.open("rb") as f:
        raw = f.read(5000001)
    result = fill(
        raw,
        getpass.getpass("Confirmed name: "),
        getpass.getpass("Confirmed email: "),
        getpass.getpass("Mobile with digits and optional leading +: "),
    )
    if result == raw:
        print("Already present")
    else:
        target = args.source.with_suffix(".review.xlsx")
        with target.open("xb") as f:
            f.write(result)
        print("Review copy created beside original")
