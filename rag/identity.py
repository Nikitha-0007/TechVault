"""Evidence-backed header proposals for local name review. No remote calls."""

import re
from pathlib import Path

import profile_rank as layout


def norm(s):
    return "".join(c for c in s.casefold() if c.isalpha())


noise = re.compile(
    r"\b(?:btech|bsc|bca|mca|mtech|mail|cell|home|objective|cv|resume|overview|background|about|mr|ms|mrs|myself|personal|currently|address|father|mother|spouse|husband|wife|references?|date|birth|email|linked|github|com|gmail|yahoo|bangalore|bengaluru|india|hyderabad|mumbai|delhi|pune|chennai|karnataka|telangana|india|and|the|name|page|in|it|contact|docker|linux|oracle|react|windows|azure|amazon|aws|salesforce|sap|sql|python|java|angular|management|end|back|front|machine|learning|engineer|platform|devops|cloud|developer|technologies|assistant|technical|team|work|projects?|experience|associate|responsibilities|seeking|summary|profile|software|skills|certification|education|school|university|mobile|phone|communication|present|manager|consultant|information|data|bachelor|master|computer|science|backend|frontend|solution|senior|junior|specialist|staff|private|system|demo|sample|candidate|applicant|user|test|admin|support|sales|service|business|analytics|analyst|tester|testing|quality|automation|technology|lead|design|designer|languages|english|hindi|roles?|professional|professionalism|stack|full|web|employment|career|objective|development|applications?|certified|certifications|trained|training|engineering|technical|job|title|working|worked|with|over|years?|years|yrs|on|total|current|am|an|looking|seeking|as|of|for|to|at|and|aided|india|pvt|ltd|limited|solutions|team|projects)\b",
    re.I,
)


def propose(text, filename, email):
    stem = norm(Path(filename).stem)
    local = norm((email or "").split("@")[0])
    if email and email.lower() not in text.lower():
        local = ""
    header = text[:1600]
    model = norm(layout.predict(header).get("name", ""))
    found = {}
    for i, line in enumerate(re.finditer(r"[^\r\n]+", header)):
        if i >= 16:
            break
        raw = line.group()
        if re.search(
            r"\b(father|mother|husband|wife|spouse|reference|reporting to)\b", raw, re.I
        ):
            continue
        label = re.match(
            r"^\s*(?:(?:full|candidate|applicant)\s+)?name\s*[:\-]\s*", raw, re.I
        )
        begin = label.end() if label else 0
        segment = raw[begin:]
        segment = re.split(
            r"\s*(?:\||•|[<>()/,;]|\s[-–—]\s|[\d+]|(?:e-?mail|mobile|phone|contact|linkedin|cell|gmail|address|mail)\b|[\w.+-]+@)",
            segment,
            1,
            flags=re.I,
        )[0]
        words = list(re.finditer(r"[^\W\d_]+", segment))
        if len(words) < 2:
            continue
        for k in range(2, min(len(words), 5) + 1):
            if k < len(words) and not (
                noise.match(words[k].group())
                or layout.ROLE.match(words[k].group())
                or segment[words[k - 1].end() : words[k].start()].strip()
                in ("-", ":", "–")
            ):
                continue
            start = line.start() + begin + words[0].start()
            v = text[start : line.start() + begin + words[k - 1].end()]
            if (
                not re.fullmatch(r"[^\W\d_]+(?:[ .’'\-]+[^\W\d_]+){1,4}", v)
                or len(v) > 70
            ):
                continue
            if any(
                p.search(v)
                for p in (noise, layout.ROLE, layout.ORG, layout.BAD, layout.NOT_NAME)
            ):
                continue
            tokens = [w.group().lower() for w in words[:k]]
            n = norm(v)
            if len(n) < 6 or max(map(len, tokens)) < 3 or len(set(tokens)) < 2:
                continue
            file_match = n in stem or "".join(reversed(tokens)) in stem
            email_match = len(local) >= 5 and (
                n in local or "".join(reversed(tokens)) in local
            )
            anchor = any(len(t) >= 4 and t in local for t in tokens)
            ml = n == model and bool(model)
            if not (file_match or email_match or (anchor and (ml or label or i < 3))):
                continue
            if i > 6 and not (label or file_match or email_match):
                continue
            strength = (
                5 * file_match
                + 5 * email_match
                + 2 * anchor
                + 2 * ml
                + 3 * bool(label)
                + int(i < 3)
            )
            found.setdefault(
                n,
                (
                    strength,
                    v,
                    start,
                    file_match,
                    email_match,
                    anchor,
                    ml,
                    bool(label),
                    i,
                ),
            )
    ranked = sorted(found.values(), reverse=True)
    if not ranked or (len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 2):
        return
    score, v, start, file_match, email_match, anchor, ml, label, i = ranked[0]
    tier = (
        "both"
        if file_match and anchor
        else "email"
        if email_match
        else "file"
        if file_match
        else "model"
        if ml or label
        else "weak"
    )
    return dict(
        value=v,
        start=start,
        end=start + len(v),
        line=text.count("\n", 0, start) + 1,
        field="name",
        method="layout-contact-v3",
        confidence="unverified",
        tier=tier,
        ml=ml,
        label=label,
        first=i < 4,
    )


def recover(text, filename, email):
    """Use a second, stricter pass for split lines and titles attached to names."""
    f = propose(text, filename, email)
    if f and f["tier"] != "weak":
        return f
    stem = norm(Path(filename).stem)
    local = (
        norm((email or "").split("@")[0])
        if email and email.lower() in text.lower()
        else ""
    )
    possible = {}
    for line in re.finditer(
        r"(?im)^(?:[ \t]*(?:(?:full |candidate |applicant )?name\s*[:\-]|mr\.?|ms\.?|mrs\.?)?[ \t]*)",
        text[:1300],
    ):
        if text.count("\n", 0, line.end()) > 14:
            break
        part = text[line.end() : line.end() + 80]
        hit = re.match(
            r"[^\W\d_]+(?:[ .’'\t\-]*\n?[ .’'\t\-]+[^\W\d_]+|\n[^\W\d_]+){1,4}", part
        )
        if not hit:
            continue
        words = list(re.finditer(r"[^\W\d_]+", hit.group()))
        for end in range(2, len(words) + 1):
            value = part[: words[end - 1].end()]
            if value.count("\n") > 1 or len(value) > 65:
                continue
            clean = " ".join(value.split())
            if any(
                p.search(clean)
                for p in (noise, layout.ROLE, layout.ORG, layout.BAD, layout.NOT_NAME)
            ):
                continue
            n = norm(value)
            if len(n) < 7 or len(set(n)) < 4 or n not in stem:
                continue
            anchors = [norm(w.group()) for w in words[:end] if len(w.group()) >= 4]
            if not any(w in local for w in anchors):
                continue
            if end < len(words) and not (
                noise.match(words[end].group())
                or layout.ROLE.match(words[end].group())
                or "\n" in part[words[end - 1].end() : words[end].start()]
                or n == local
            ):
                continue
            possible.setdefault(
                n,
                dict(
                    field="name",
                    value=value,
                    start=line.end(),
                    end=line.end() + len(value),
                    line=text.count("\n", 0, line.end()) + 1,
                    method="split-header-v3",
                    confidence="unverified",
                    tier="split",
                    first=False,
                    ml=False,
                    label=False,
                ),
            )
    keys = [k for k in possible if not any(k != x and k in x for x in possible)]
    if len(keys) == 1:
        return possible[keys[0]]
    return f
