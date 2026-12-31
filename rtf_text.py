"""Plain-text extraction from RTF. No external dependency, no object/link resolution."""

import re

SKIP = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "header", "footer", "headerl", "headerr",
        "footerl", "footerr", "themedata", "colorschememapping", "latentstyles", "datastore", "xmlnstbl", "listtable",
        "listoverridetable", "rsidtbl", "generator", "fldinst", "bkmkstart", "bkmkend", "private", "revtbl", "wgrffmtfilter"}
TOKEN = re.compile(rb"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|([^\\{}]+)")
CHARS = {"par": "\n", "line": "\n", "sect": "\n", "page": "\n", "tab": "\t", "cell": " | ", "row": "\n",
         "emdash": "\u2014", "endash": "\u2013", "bullet": "\u2022", "lquote": "\u2018", "rquote": "\u2019",
         "ldblquote": "\u201c", "rdblquote": "\u201d"}


def rtf_text(data, limit=2_000_000):
    if not data.lstrip().startswith(b"{\\rtf"):
        raise ValueError("not rtf")
    if len(data) > limit:
        raise ValueError("too large")
    out, stack, skip_depth, uc, pending = [], [], None, 1, 0
    codec = "cp1252"
    depth = 0
    for m in TOKEN.finditer(data):
        word, num, hexa, sym, brace, text = m.groups()
        if brace == b"{":
            stack.append((uc, skip_depth))
            depth += 1
            if depth > 200:
                raise ValueError("nesting too deep")
        elif brace == b"}":
            if stack:
                uc, skip_depth = stack.pop()
            depth = max(0, depth - 1)
            if skip_depth is not None and depth < skip_depth:
                skip_depth = None
        elif skip_depth is not None:
            continue
        elif word:
            w = word.decode("ascii", "ignore")
            n = int(num) if num else None
            if w in SKIP:
                skip_depth = depth
            elif w == "uc" and n is not None:
                uc = n
            elif w == "u" and n is not None:
                out.append(chr(n % 65536))
                pending = uc
            elif w == "ansicpg" and n:
                codec = f"cp{n}"
            elif w in CHARS:
                out.append(CHARS[w])
        elif hexa:
            if pending:
                pending -= 1
            else:
                try:
                    out.append(bytes([int(hexa, 16)]).decode(codec, "replace"))
                except LookupError:
                    out.append(bytes([int(hexa, 16)]).decode("cp1252", "replace"))
        elif sym:
            s = sym.decode("ascii", "ignore")
            if s == "*":
                skip_depth = depth  # ignorable destination
            elif s in "{}\\":
                out.append(s)
            elif s == "~":
                out.append(" ")
        elif text:
            if pending:
                skipped = min(pending, len(text))
                pending -= skipped
                text = text[skipped:]
            out.append(text.replace(b"\r", b"").replace(b"\n", b"").decode(codec, "replace"))
    result = "".join(out)
    result = re.sub(r"[ \t]+\n", "\n", result)
    return re.sub(r"\n{3,}", "\n\n", result).strip()
