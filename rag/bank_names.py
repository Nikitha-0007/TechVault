"""Propose only source-backed names for provisional records; never replace a user edit."""

import collections
import json
import re
import sys
from pathlib import Path

import main as m

base = Path("D:/TechVault-Data/PG16/BankImport")
inventory = json.loads((base / "inventory.json").read_text())
stats = collections.Counter()
reject = set(
    """career summary program java web developer development contact education school profile executive designer years data senior work experience professional skills personal objective name software systems engineer design technology technologies private solutions analyst services limited india manager project projects application curriculum vitae academic email address phone mobile contact details stack full management testing team lead cloud support digital engineering devops development consultant technical client certified science intern internship azure developer junior sales human resources specialist oracle engineer platform search senior test business fresher bangalore chennai pune hyderabad mumbai delhi resume information associate architect code ecommerce declaration bachelor master immediate certifications experienced english page about me system associate analyst curriculum professional training linkedin github""".split()
)


def norm(v):
    return re.sub("[^a-z]", "", v.lower())


def proposal(text, filename, email):
    stem = norm(Path(filename).stem)
    local = norm((email or "").split("@")[0])
    matches = []
    for i, match in enumerate(re.finditer(r"[^\n\r\t|•:;/,@()<>]{3,75}", text[:1200])):
        candidate = match.group().strip(" -.")
        if not re.fullmatch(r"[a-zA-Z]+(?:[ .'-]+[a-zA-Z]+){1,4}", candidate):
            continue
        words = re.findall("[a-z]+", candidate.lower())
        if set(words) & reject or len(norm(candidate)) < 6:
            continue
        if sum(len(w) > 1 for w in words) < 1:
            continue
        in_file = norm(candidate) in stem
        related = any(len(w) >= 4 and w in local for w in words)
        if not (in_file and related):
            continue
        start = match.start() + match.group().index(candidate)
        if text.count("\n", 0, start) > 14:
            continue
        matches.append((len(candidate), candidate, start))
    if not matches:
        return
    _, n, start = max(matches)
    return dict(
        field="name",
        value=n,
        start=start,
        end=start + len(n),
        line=text.count("\n", 0, start) + 1,
        method="header-file-email",
        confidence="unverified",
    )


with m.transaction() as c:
    actor = c.execute("select id,org,role from users where role='Admin'").fetchone()
    rows = c.execute(
        """select c.id,c.name,c.email,u.filename,u.fingerprint,u.id upload,u.result
        from candidates c join resume_links l on l.candidate=c.id join uploads u on u.id=l.upload
        join profiles p on p.candidate=c.id where c.org=? and c.name like ? and p.state='Pending Review' and p.revision=1""",
        (actor["org"], "Unverified applicant %"),
    ).fetchall()
vault = m.vault()
changes = []
for r in rows:
    h = r["fingerprint"]
    if h not in inventory or r["name"] != "Unverified applicant " + h[:10]:
        continue
    d = json.loads((base / "parsed" / (h + ".json")).read_text())
    old = next((f for f in d["result"]["fields"] if f["field"] == "name"), None)
    stats[old["method"] if old else "none"] += 1
    if old:
        if old["line"] > 18:
            stats["late"] += 1
        if norm(old["value"]) in norm(r["filename"]):
            stats["filename"] += 1
    text = "\n".join(d["pages"])
    f = proposal(text, r["filename"], r["email"])
    if f:
        assert text[f["start"] : f["end"]] == f["value"]
        changes.append((r, f))
print(stats, len(changes), flush=True)
if "--apply" in sys.argv:
    with m.transaction() as c:
        for r, f in changes:
            data = json.loads(vault.decrypt(r["result"]))
            data["fields"] = [f] + [x for x in data["fields"] if x["field"] != "name"]
            data["unknown"] = [k for k in data["unknown"] if k != "name"]
            assert (
                c.execute(
                    "update candidates set name=? where org=? and id=? and name=?",
                    (f["value"], actor["org"], r["id"], r["name"]),
                ).rowcount
                == 1
            )
            assert (
                c.execute(
                    "update uploads set result=? where id=? and result=?",
                    (
                        vault.encrypt(json.dumps(data).encode()),
                        r["upload"],
                        r["result"],
                    ),
                ).rowcount
                == 1
            )
            m.audit(c, actor, "profile.update.import_name", r["id"])
    print("Updated", len(changes))
