"""Plain-text readers only. No Office automation or link resolution."""

import io
import re
import struct


def word(raw):
    import olefile

    with olefile.OleFileIO(io.BytesIO(raw)) as doc:
        names = {part.lower() for path in doc.listdir() for part in path}
        if names.intersection({"macros", "vba", "objectpool", "encryptedpackage"}):
            raise ValueError("Active or encrypted document")
        data = doc.openstream("WordDocument").read()
        ident, version = struct.unpack_from("<HH", data)
        flags = struct.unpack_from("<H", data, 10)[0]
        if ident != 0xA5EC or version < 193 or flags & 0x8100:
            raise ValueError("Unsupported DOC version")
        table = doc.openstream("1Table" if flags & 512 else "0Table").read()
        chars = sum(struct.unpack_from("<8I",data,76))  # Include headers, footers and text boxes.
        pos, size = struct.unpack_from("<II", data, 418)
        if chars > 100000 or pos + size > len(table):
            raise ValueError("Invalid DOC limits")
        clx = table[pos : pos + size]
        p = 0
        while p < len(clx) and clx[p] == 1:
            p += 3 + struct.unpack_from("<H", clx, p + 1)[0]
        if p >= len(clx) or clx[p] != 2:
            raise ValueError("Missing piece table")
        size = struct.unpack_from("<I", clx, p + 1)[0]
        p += 5
        n = (size - 4) // 12
        if not 0 < n <= 10000 or size != 12 * n + 4 or p + size > len(clx):
            raise ValueError("Malformed piece table")
        boundaries = struct.unpack_from(f"<{n + 1}I", clx, p)
        if (
            boundaries[0]
            or boundaries[-1] < chars
            or sorted(boundaries) != list(boundaries)
        ):
            raise ValueError()
        parts = []
        for i, start in enumerate(boundaries[:-1]):
            if start >= chars:
                break
            ptr = struct.unpack_from("<I", clx, p + 4 * (n + 1) + 8 * i + 2)[0]
            compressed = bool(ptr & 0x40000000)
            off = (ptr & 0x3FFFFFFF) // (2 if compressed else 1)
            length = (min(chars, boundaries[i + 1]) - start) * (1 if compressed else 2)
            if off + length > len(data):
                raise ValueError()
            parts.append(
                data[off : off + length].decode("cp1252" if compressed else "utf-16le")
            )
        return re.sub(r"[\x00-\x08\x0b-\x1f]", "\n", "".join(parts))


def spreadsheet(raw, ext):
    import tracker

    if (ext == ".xls") != raw.startswith(b"\xd0\xcf"):
        raise ValueError("Signature mismatch")
    book = tracker.read(raw)
    lines = []
    for sheet in book:
        if sheet.sheet_state != "visible":
            continue
        for row in sheet:
            vals = [
                str(c.value).strip()
                for c in row
                if c.value is not None and c.data_type != "f"
            ]
            if vals:
                lines.append(": ".join(vals))
    if len(set(re.findall(r"[\w.+-]+@[\w.-]+\.\w+", "\n".join(lines)))) > 1:
        raise ValueError("Use tracker import for multiple contacts")
    return "\n".join(lines)
