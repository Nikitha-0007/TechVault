"""Inspect Excel table definitions only. Never resolve package relationships."""

import io
import json
import re
import sys
import zipfile
from pathlib import Path

from defusedxml.ElementTree import fromstring
from openpyxl.utils import range_boundaries

import intake
from tracker import ALIASES

SUGGESTIONS = ALIASES | {
    "expecteted ctc": "expected_ctc",
    "skill set": "skills",
}


def preview(raw):
    if not 0 < len(raw) <= 5000000:
        raise ValueError("Workbook size")
    intake.scan(raw)
    return metadata(raw)


def metadata(raw):
    reports = []
    with zipfile.ZipFile(io.BytesIO(raw)) as book:
        members = book.infolist()
        if (
            len(members) > 200
            or len(set(book.namelist())) != len(members)
            or sum(i.file_size for i in members) > 16000000
        ):
            raise ValueError("Package limits")
        for item in members:
            if not re.fullmatch(r"xl/tables/table[0-9]+\.xml", item.filename):
                continue
            if item.file_size > 500000:
                raise ValueError("Table metadata size")
            root = fromstring(book.read(item))
            left, top, right, bottom = range_boundaries(root.attrib["ref"])
            cols = root.findall("{*}tableColumns/{*}tableColumn")
            if len(cols) != right - left + 1 or not (
                1 <= left <= right <= 16384 and 1 <= top <= bottom <= 1048576
            ):
                raise ValueError("Inconsistent table")
            mapping = {}
            for index, col in enumerate(cols, left):
                field = SUGGESTIONS.get(
                    re.sub(r"[_-]", " ", col.attrib["name"].strip().lower())
                )
                if field:
                    mapping[index] = field
            reports.append(
                dict(
                    range=root.attrib["ref"],
                    mapped=mapping,
                    unmapped=len(cols) - len(mapping),
                    unique=len(mapping) == len(set(mapping.values())),
                )
            )
    if not reports:
        raise ValueError("No Excel tables")
    return reports


if __name__ == "__main__":
    with Path(sys.argv[1]).open("rb") as source:
        print(json.dumps(preview(source.read(5000001)), indent=2))
