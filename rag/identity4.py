"""Identity evidence from active indexed documents and independently supplied metadata."""

import collections
import json
import re
import sys
from pathlib import Path

import main as m

from .identity import layout, noise, norm


def records():
    with m.transaction() as c:
        (actor,) = c.execute(
            "select id,org,role from users where role='Admin'"
        ).fetchall()
        rows = c.execute(
            """select c.id,c.name,c.email,p.state,p.revision,u.filename,u.fingerprint,u.id as upload
        from candidates c join resume_links l on l.candidate=c.id and l.org=c.org join uploads u on u.id=l.upload and u.org=c.org
        left join profiles p on p.candidate=c.id and p.org=c.org
        where c.org=? and l.version=1 and u.status='linked' and (p.state is null or p.state='Pending Review')
        and not exists(select from resume_links newer where newer.candidate=c.id and newer.version>1)
        and not exists(select from candidate_controls b where b.candidate=c.id and b.blocked<>0)
        and not exists(select from merges g where g.origin=c.id)
        and not exists(select from profile_events e where e.candidate=c.id and e.event like ? and e.event<>?)
        """,
            (actor["org"], "profile.update.%", "profile.update.identity_v3"),
        ).fetchall()
        c.execute("set local role techvault_rag_worker")
        docs = collections.defaultdict(list)
        for h in c.execute(
            """select d.candidate_id,encode(d.file_hash,'hex') as hash,h.char_start,h.content,h.id
        from rag.documents d join rag.chunks h on h.document_id=d.id and h.org=d.org
        where d.org=? and d.is_active and d.processing_status='ready' order by h.chunk_index""",
            (actor["org"],),
        ):
            docs[h["candidate_id"], h["hash"]].append(h)
    return actor, rows, docs


def filekey(filename):
    match = re.fullmatch(
        r"naukri[_ -]+([a-z .'-]+)\[\d+y_\d+m\]", Path(filename).stem, re.I
    )
    return norm(match[1]) if match else ""


def propose(row, parts):
    stem = filekey(row["filename"])
    email = (row["email"] or "").lower()
    local = norm(email.split("@")[0])
    if not any(email in p["content"].lower() for p in parts):
        local = ""
    header = parts[0]["content"]
    predicted = norm(layout.predict(header).get("name", ""))
    hits = {}
    for i, p in enumerate(parts):
        text = p["content"]
        for line in re.finditer(r"[^\n]+", text):
            t = line.group()
            if len(t) > 350 or re.search(
                r"\b(father|mother|spouse|reference|wife|husband|reporting to|manager name)\b",
                t,
                re.I,
            ):
                continue
            label = re.match(
                r"^\s*(?:(?:full|candidate|applicant)\s+)?name\s*[:\-]\s*", t, re.I
            )
            early = p["char_start"] + line.start() < 850
            tail = i >= len(parts) - 2
            if not (early or label or tail):
                continue
            words = list(re.finditer(r"[^\W\d_]+", t))
            for start in range(min(len(words), 4)):
                if start and not (
                    label
                    or re.search(
                        r"[:|•\d,()>]|\s{2,}|(?:mr|ms|mrs)\.?\s*$",
                        t[: words[start].start()],
                        re.I,
                    )
                ):
                    continue
                for stop in range(start + 1, min(start + 5, len(words)) + 1):
                    a, b = words[start].start(), words[stop - 1].end()
                    raw = t[a:b]
                    n = norm(raw)
                    exact = n == stem
                    if len(n) < 5 or len(raw) > 65 or (not exact and stop - start == 1):
                        continue
                    if not re.fullmatch(r"[^\W\d_]+(?:[ .’'\t\-]+[^\W\d_]+)*", raw):
                        continue
                    tokens = [w.group().lower() for w in words[start:stop]]
                    if len(set(tokens)) != len(tokens) or max(map(len, tokens)) < 3:
                        continue
                    if any(
                        pat.search(raw)
                        for pat in (
                            noise,
                            layout.BAD,
                            layout.NOT_NAME,
                            layout.ROLE,
                            layout.ORG,
                        )
                    ):
                        continue
                    if re.search(
                        r"\b(?:na|unknown|confidential|candidate|naukri|user|hidden|not available|resume|profile|updated|freshers?|firstname|lastname|placeholder|curriculum|technical|years|anonymous|consultancy|training|none|sample|private|graduate)\b",
                        raw,
                        re.I,
                    ):
                        continue
                    left = t[:a].strip()
                    right = t[b:].strip()
                    if left.endswith(("@", "_", "/")) or right.startswith(("@", "_")):
                        continue
                    full = bool(
                        len(local) >= 6
                        and (n == local or "".join(reversed(tokens)) == local)
                    )
                    anchor = any(len(w) >= 4 and w in local for w in tokens)
                    ml = predicted == n
                    alone = not left.strip(" :.-()•") and not right.strip(" :.-()•")
                    named = bool(label and a == label.end())
                    if not (
                        exact or full or (ml and anchor and early) or (named and anchor)
                    ):
                        continue
                    if not exact and not (alone or ml or named):
                        continue
                    if not early and not named and not (alone and exact and anchor):
                        continue
                    if exact and not (alone or ml or named or anchor):
                        continue
                    single = len(tokens) == 1
                    if single and not (anchor and (alone or named) and len(n) >= 5):
                        continue
                    if (
                        not exact
                        and stem
                        and len(stem) >= 5
                        and not (stem in n or n in stem or anchor and named)
                    ):
                        continue
                    if (
                        left
                        and not named
                        and re.search(r"[a-zA-Z]\s*$", left)
                        and not re.search(r"(?:mr|ms|mrs|resume|name|cv)$", left, re.I)
                    ):
                        continue
                    if (
                        right
                        and re.match(r"^[a-zA-Z]", right)
                        and not re.match(
                            r"^(?:e-?mail|mobile|phone|contact|cell|linkedin|address|mail|ph\b|mob\b|[\w.+-]+@)",
                            right,
                            re.I,
                        )
                        and not noise.match(right)
                        and not layout.ROLE.match(right)
                    ):
                        continue
                    if single:
                        continue
                    tier = (
                        "single"
                        if single
                        else "file_contact"
                        if exact and anchor
                        else "file_model"
                        if exact and ml
                        else "file"
                        if exact
                        else "email_full"
                        if full
                        else "label"
                        if named
                        else "ml"
                    )
                    score = (
                        6 * exact
                        + 3 * full
                        + 2 * anchor
                        + 2 * ml
                        + named
                        + alone
                        + early
                    )
                    origin = line.start() + a
                    hit = dict(
                        value=raw,
                        field="name",
                        start=p["char_start"] + origin,
                        end=p["char_start"] + origin + len(raw),
                        chunk=p["id"],
                        offset=origin,
                        method="document-v4",
                        confidence="unverified",
                        tier=tier,
                        score=score,
                        standalone=alone or named,
                        model=ml,
                    )
                    if n not in hits or score > hits[n]["score"]:
                        hits[n] = hit
    ranked = sorted(hits.values(), key=lambda x: -x["score"])
    if not ranked or len(ranked) > 1 and ranked[0]["score"] - ranked[1]["score"] < 2:
        return
    return ranked[0]


def alternative(row, parts):
    stem = filekey(row["filename"])
    email = (row["email"] or "").lower()
    local = norm(email.split("@")[0])
    if (
        len(stem) < 6
        or len(stem) > 42
        or not local
        or not any(email in p["content"].lower() for p in parts)
    ):
        return
    # Match the entire filename name in source order, including PDF glyph spacing.
    pat = re.compile(
        r"(?<![\w@./])"
        + r"[ \t.'’\-]{0,4}".join(re.escape(c) for c in stem)
        + r"(?![\w@])",
        re.I,
    )
    for p in parts:
        for hit in pat.finditer(p["content"]):
            text = p["content"]
            line = text[text.rfind("\n", 0, hit.start()) + 1 : hit.start()].strip()
            value = hit.group()
            rest = text[hit.end() :].split("\n")[0].strip()
            if len(value) > 70 or re.search(
                r"father|mother|spouse|reference|husband|wife|manager", line, re.I
            ):
                continue
            if line and not re.fullmatch(
                r"(?:[^\w]+|(?:candidate|applicant|full)?\s*name\s*[:\-]|(?:mr|ms|mrs)\.?)",
                line,
                re.I,
            ):
                continue
            if rest and not re.match(
                r"^(?:[\d+|,•(:\-]|e-?mail|mobile|phone|contact|linkedin|cell|address|mail|[\w.+-]+@)",
                rest,
                re.I,
            ):
                continue
            tokens = re.findall("[a-z]+", value.lower())
            if not 2 <= len(tokens) <= 5 or not any(
                len(t) >= 4 and t in local for t in tokens
            ):
                continue
            if any(
                pat.search(value)
                for pat in (noise, layout.BAD, layout.ORG, layout.ROLE, layout.NOT_NAME)
            ):
                continue
            if not (
                hit.start() + p["char_start"] < 1600
                or "name" in line.lower()
                or p is parts[-1]
            ):
                continue
            return dict(
                value=value,
                start=hit.start() + p["char_start"],
                end=hit.end() + p["char_start"],
                field="name",
                tier="document",
                method="document-v4",
                confidence="unverified",
                chunk=p["id"],
                offset=hit.start(),
                standalone=True,
                model=False,
            )


def run():
    actor, rows, docs = records()
    stats = collections.Counter()
    plan = []
    for row in rows:
        parts = docs.get((row["id"], row["fingerprint"]))
        if not parts:
            continue
        f = propose(row, parts) or alternative(row, parts)
        missing = row["name"] == "Unverified applicant " + row["fingerprint"][:10]
        group = "missing" if missing else "pending" if row["state"] else "control"
        if not f:
            stats[group, "none"] += 1
            continue
        same = norm(f["value"]) == norm(row["name"])
        stats[
            group, f["tier"], "match" if same else "new" if missing else "different"
        ] += 1
        if row["state"] == "Pending Review" and (missing or same):
            plan.append((row, f, missing))
    print(sorted(stats.items()), flush=True)
    if "--apply" in sys.argv:
        commit(actor, plan)


def commit(actor, plan, *, version=4, dry_run=False):
    vault = m.vault()
    out = collections.Counter()
    with m.transaction() as c:
        c.execute("set local lock_timeout='5s'")
        for row, f, missing in plan:
            cid = row["id"]
            org = actor["org"]
            locked = c.execute(
                """select c.name,c.email,p.state,p.revision,p.details,u.result,u.fingerprint,u.filename from candidates c
             join profiles p on p.candidate=c.id and p.org=c.org
             join resume_links l on l.candidate=c.id and l.org=c.org join uploads u on u.id=l.upload and u.org=c.org
             where c.org=? and c.id=? and l.upload=? and u.status='linked' and p.state='Pending Review'
             and not exists(select from resume_links where candidate=c.id and version>1)
             and not exists(select from candidate_controls where candidate=c.id and blocked<>0)
             and not exists(select from merges where origin=c.id)
             and not exists(select from profile_events where candidate=c.id and event like ? and event<>?)
             for update of c,p,u""",
                (
                    org,
                    cid,
                    row["upload"],
                    "profile.update.%",
                    "profile.update.identity_v3",
                ),
            ).fetchone()
            if (
                not locked
                or any(
                    locked[k] != row[k]
                    for k in ("name", "email", "revision", "fingerprint", "filename")
                )
                or locked["revision"] not in (1, 2)
                or json.loads(vault.decrypt(locked["details"])) != {}
            ):
                out["skipped"] += 1
                continue
            c.execute("set local role techvault_rag_worker")
            evidence = c.execute(
                """select h.content,h.char_start from rag.documents d join rag.chunks h on h.document_id=d.id
             where d.is_active and d.org=? and d.candidate_id=? and d.file_hash=? and h.id=? for share of d,h""",
                (org, cid, bytes.fromhex(row["fingerprint"]), f["chunk"]),
            ).fetchone()
            c.execute("reset role")
            if (
                not evidence
                or evidence["char_start"] + f["offset"] != f["start"]
                or evidence["content"][f["offset"] : f["offset"] + len(f["value"])]
                != f["value"]
            ):
                out["stale"] += 1
                continue
            data = json.loads(vault.decrypt(locked["result"]))
            if data.get("instruction_warning"):
                continue
            fields = data["fields"]
            preview = data["preview"]
            if (
                f["start"] < len(preview)
                and preview[f["start"] : f["end"]] != f["value"]
            ):
                out["offset_conflict"] += 1
                continue
            email = (row["email"] or "").lower()
            emails = {
                x["value"].strip().lower()
                for x in fields
                if x["field"] in ("email", "alternate_email")
            }
            phones = {
                re.sub(r"\D", "", x["value"])[-10:]
                for x in fields
                if x["field"] == "phone"
                and x["line"] <= 15
                and len(re.sub(r"\D", "", x["value"])) >= 10
            }
            contact = (
                email
                and emails == {email}
                and email in preview.lower()
                and len(phones) <= 1
            )
            quality = data.get("stack", {}).get("evidence") or any(
                x["field"] in ("degree", "company", "title", "employment_history")
                for x in fields
            )
            strong = f["tier"] in ("email_full", "label") or (
                f["tier"] == "file_contact" and (f["model"] or f["standalone"])
            )
            if (
                not missing
                and len(phones) == 1
                and f["tier"] in ("file_model", "ml")
                and f["model"]
                and f["standalone"]
            ):
                strong = True
            if version == 5:
                strong = f["tier"] in ("header_contact", "related_contact") or (
                    not missing and len(phones) == 1 and
                    f["tier"] in ("header_file", "header_model", "partial_contact", "model_file_token", "model_initial")
                )
            promote = bool(contact and quality and strong)
            if not (missing or promote):
                continue
            if dry_run:
                out[f["tier"], "recover" if missing else "retain", "new" if promote else "pending"] += 1
                continue
            previous = dict(
                name=row["name"],
                state=locked["state"],
                tier=f["tier"],
                chunk=f["chunk"],
            )
            if missing:
                previous["old_names"] = [x for x in fields if x["field"] == "name"]
                if f["start"] < len(preview):
                    f["line"] = preview.count("\n", 0, f["start"]) + 1
                else:
                    c.execute("set local role techvault_rag_worker")
                    prior = c.execute(
                        "select char_start,content from rag.chunks where candidate_id=? and document_id=(select document_id from rag.chunks where id=?) and char_start<? order by char_start",
                        (cid, f["chunk"], f["start"]),
                    ).fetchall()
                    c.execute("reset role")
                    pos = 0
                    lines = 1
                    for part in prior:
                        a = part["char_start"]
                        lines += part["content"][
                            max(0, pos - a) : f["start"] - a
                        ].count("\\n")
                        pos = a + len(part["content"])
                    f["line"] = lines
                    f["line_estimated"] = True
                data["fields"] = [f] + [x for x in fields if x["field"] != "name"]
                data["unknown"] = [x for x in data["unknown"] if x != "name"]
                display = f.get("display", f["value"])
                if norm(display) != norm(f["value"]):
                    raise ValueError("Name does not match source")
                c.execute(
                    "update candidates set name=? where id=? and org=?",
                    (" ".join(display.split()), cid, org),
                )
                c.execute(
                    "update uploads set result=? where id=? and org=?",
                    (vault.encrypt(json.dumps(data).encode()), row["upload"], org),
                )
                out["recovered"] += 1
            state = "New" if promote else "Pending Review"
            c.execute(
                "update profiles set state=?,revision=revision+1 where candidate=? and org=?",
                (state, cid, org),
            )
            m.timeline(
                c, actor, cid, f"profile.update.identity_v{version}", json.dumps(previous)
            )
            out[state] += 1
            if missing and promote:
                out["overlap"] += 1
    print(dict(out))


if __name__ == "__main__":
    run()
