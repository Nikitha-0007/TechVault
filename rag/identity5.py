"""Local evidence pass. Preview by default. No generated or filename-only names."""
import collections
import re
import sys

from .identity4 import records, commit, filekey, norm, layout, noise

LINE = re.compile(
    r"^[ \t•()|]*(?:(?:full |candidate )?name\s*[:\-]\s*|(?:mr|ms|mrs)\.? +)?"
    r"(?P<name>[A-Za-z][A-Za-z. '\t\-]{0,65}?)"
    r"(?=[ \t.()]*$|[ \t]*(?:[|,:•+]|\b(?:mobile|contact|e-?mail|phone|linkedin)\b)|[ \t]+[\w.+-]+@)",
    re.I | re.M,
)


def glyph_name(raw):
    groups = re.split(r"[ \t]{2,}", raw)
    if 2 <= len(groups) <= 5 and all(re.fullmatch(r"[A-Za-z](?: [A-Za-z])*", group) for group in groups):
        return " ".join(group.replace(" ", "") for group in groups)
    return raw


def contact_spacing(raw, email, key):
    """Use explicit email separators only for an exact sequence of PDF glyphs."""
    if not re.fullmatch(r"[A-Za-z](?: [A-Za-z]){6,40}", raw) or norm(raw) != key:
        return raw
    mailbox = email.split("@")[0]
    if not re.fullmatch(r"[a-z]{2,}(?:[._-][a-z]{2,}){1,3}\d*", mailbox) or norm(mailbox)!=key:
        return raw
    letters = raw.replace(" ", "")
    groups = []
    for token in re.findall(r"[a-z]+", mailbox):
        groups.append(letters[:len(token)])
        letters = letters[len(token):]
    return " ".join(groups)


def abbreviated(words, key):
    """Match one spelled-out name and the other initial in either order."""
    if len(words) != 2 or min(map(len, words)) < 3:
        return False
    return any(len(a)>=5 and key in (a+b[0], b[0]+a) for a,b in (words,words[::-1]))


def propose(row, parts):
    text = parts[0]["content"][:1600]
    email = (row["email"] or "").lower()
    local = norm(email.split("@")[0]) if email and email in text.lower() else ""
    key = filekey(row["filename"])
    pred = norm(layout.predict(text).get("name", ""))
    hits = {}
    spans = [m.span("name") for m in LINE.finditer(text)]
    # Accept a wrapped header only when both lines together match the export.
    wrapped = [(a,y) for (a,b),(x,y) in zip(spans, spans[1:])
               if re.fullmatch(r"[ \t]*\n[ \t]*", text[b:x]) and norm(text[a:y]) == key]
    spans.extend(wrapped)
    for a, b in spans:
        if a > 450 or re.search(r"father|mother|reference|spouse|husband|wife|manager", text[:a], re.I):
            continue
        raw = text[a:b].strip(" .\t")
        display = glyph_name(raw)
        if display == raw and local:
            display = contact_spacing(raw, email, key)
        n = norm(display)
        words = re.findall("[a-z]+", display.lower())
        if not 5 <= len(n) <= 42 or not 1 <= len(words) <= 5 or max(map(len,words)) < 4:
            continue
        if len(set(words)) != len(words) or any(p.search(display) for p in (noise,layout.BAD,layout.ORG,layout.ROLE,layout.NOT_NAME)):
            continue
        if re.search(r"\b(?:confidential|unknown|anonymous|curriculum|vitae|naukri|hidden|fresher|updated|none|personal|details|declaration|signature|summary)\b",display,re.I):
            continue
        exact = key == n
        anchor = any(len(w)>=4 and w in local for w in words)
        model = pred == n
        multi = len(words)>1
        full = len(local)>=6 and local in (n, "".join(reversed(words)))
        related = key and (key in n or n in key or key=="".join(reversed(words)))
        if not multi and (text[b:].split("\n",1)[0].strip(" .\t") or (len(n)<6 and n!=local)):
            continue
        shared = any(len(w)>=4 and w in key and w in local for w in words)
        reverse = len(words)==2 and key=="".join(reversed(words))
        if display != raw and not (exact and anchor):
            continue
        if exact and anchor and (multi or a < 100):
            tier = "header_contact" if multi else "single_header"
        elif multi and reverse and anchor and a < 120:
            tier = "related_contact"
        elif (len(words)==2 and a<100 and len(key)>=5 and key in words and
              key in local and min(map(len, words))==1):
            tier = "initial_contact"
        elif multi and related and (full or (model and anchor)):
            tier = "related_contact"
        elif multi and exact and a < 120:
            tier = "header_file"
        elif multi and model and anchor and a < 120 and not key:
            tier = "header_model"
        elif multi and model and shared and a < 120:
            tier = "partial_contact"
        elif model and a < 100 and local and abbreviated(words, key):
            tier = "model_initial"
        elif (multi and model and a < 100 and
              any(len(w)>=5 and (key.startswith(w) or key.endswith(w)) for w in words)):
            tier = "model_file_token"
        else:
            continue
        start = parts[0]["char_start"] + a
        hits[n] = dict(field="name", value=raw, display=display, tier=tier, start=start,end=start+len(raw),
                       offset=a, chunk=parts[0]["id"], method="document-v5", confidence="unverified",
                       model=model, standalone=True)
    if len(hits)==1:
        return next(iter(hits.values()))


def run():
    actor, rows, docs = records()
    stats = collections.Counter()
    plan = []
    for r in rows:
        parts = docs.get((r["id"],r["fingerprint"]))
        if not parts:
            continue
        f = propose(r,parts)
        if not f:
            continue
        missing = r["name"] == "Unverified applicant "+r["fingerprint"][:10]
        same = norm(r["name"]) == norm(f["value"])
        group = "control" if not r["state"] else "pending"
        stats[group,f["tier"],"missing" if missing else "same" if same else "conflict"]+=1
        supported = f["tier"] in {
            "header_contact", "single_header", "related_contact",
            "initial_contact", "header_file", "model_initial",
        }
        if group=="pending" and (same or (missing and supported)):
            plan.append((r,f,missing))
    print(sorted(stats.items()),flush=True)
    commit(actor,plan,version=5,dry_run="--apply" not in sys.argv)


if __name__=="__main__":
    run()
