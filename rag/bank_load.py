"""Local, resumable TechVault bank import. No new login or session is created."""

import collections
import hashlib
import json
import re
from pathlib import Path

import intake
import main as m
from rag.bank_embed import base




def key(s):
    return re.sub("[^a-z]", "", s.lower())


def field(result, k):
    return next((x["value"].strip() for x in result["fields"] if x["field"] == k), "")


def emails(result):
    return {
        x["value"].lower().strip()
        for x in result["fields"]
        if x["field"] in ("email", "alternate_email")
        and re.fullmatch(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", x["value"].strip())
    }


def phone(result):
    for x in result["fields"]:
        if x["field"] == "phone" and x["line"] <= 25:
            n = re.sub(r"\D", "", x["value"])
            if len(n) in (10, 11, 12) and n[-10] in "6789":
                return n[-10:]
    return ""


def name(r):
    for f in r["fields"]:
        if f["field"] != "name" or f["line"] > 18:
            continue
        n = " ".join(f["value"].strip(" .:-").split())
        if (
            not re.fullmatch(r"[^\W\d_][^\W\d_ .'-]*(?:[ .'-]+[^\W\d_]+){0,5}", n)
            or len(n) > 75
            or len(n) < 3
        ):
            continue
        if re.search(
            r"\b(?:curriculum|resume|vitae|developer|name|engineer|profile|phone|email|contact|consultant|technical|summary|manager|software|analyst|details|skills|objective|professional|experience|information|education|career|technology|technologies|senior|mobile|project|address|years|java|python|fullstack|full stack|devops|solution|certified|cloud|architect|lead|specialist|associate|professional|scientist|administrator|services|linkedin|data|page|work|employment|test|testing|personal|india|roles|responsibilities|bengaluru|bangalore|hyderabad|chennai|pune|delhi)\b",
            n,
            re.I,
        ):
            continue
        return n
    return ""


def read(h):
    return json.loads((base / "parsed" / (h + ".json")).read_text())


def info(h):
    d = read(h)
    if "error" in d:
        return None
    r = d["result"]
    n = name(r)
    es = emails(r)
    e = next(iter(es)) if len(es) == 1 else None
    p = phone(r)
    text = "\n".join(d["pages"])
    match = bool(
        n
        and len(n.split()) >= 2
        and any(
            len(w) >= 4 and key(w) in key((e or "").split("@")[0]) for w in n.split()
        )
    )
    content = hashlib.sha256(" ".join(text.split()).casefold().encode()).hexdigest()
    return dict(
        n=n,
        e=e,
        p=p,
        match=match,
        content=content,
        warn=r["instruction_warning"],
        many=len(es) > 1,
        resume=bool((es or p or n) and (len(text) > 350 or r["stack"].get("evidence"))),
        size=len(text),
    )


def progress(stats):
    (base / "import.json").write_text(json.dumps(stats))
    print(dict(stats), flush=True)


def run():
    inventory = json.loads((base / "inventory.json").read_text())
    items = {h: v for h, v in inventory.items() if v}
    assert len(items) == 2844 and all(
        (base / (Path(v[0]).parent.name + ".clean")).exists() for v in items.values()
    )
    assert all((base / "parsed" / (h + ".json")).exists() for h in items)
    meta = {h: info(h) for h in items}
    stats = collections.Counter()
    bymail = {}
    byphone = {}
    bytext = {}
    with m.transaction() as c:
        admins = c.execute(
            "select id,org,role from users where role='Admin'"
        ).fetchall()
        assert len(admins) == 1
        u = admins[0]
        org = u["org"]
        assert (
            c.execute("select current_setting('techvault.org') as org").fetchone()[
                "org"
            ]
            == org
        )
        old = {
            r["fingerprint"]: r
            for r in c.execute(
                "select id,status,fingerprint from uploads where org=?", (org,)
            )
        }
        for r in c.execute(
            """select c.id,c.name,c.email,u.result,u.fingerprint from candidates c
            left join resume_links l on l.candidate=c.id left join uploads u on u.id=l.upload where c.org=?""",
            (org,),
        ):
            if r["email"]:
                bymail[r["email"].lower()] = r["id"]
            if r["result"]:
                p = phone(json.loads(m.vault().decrypt(r["result"])))
                if p:
                    byphone[p] = r["id"]
            x = meta.get(r["fingerprint"])
            if x:
                bytext[x["content"]] = r["id"]
    order = sorted(
        items,
        key=lambda h: (
            not meta[h] or meta[h]["warn"],
            not meta[h] or not meta[h]["match"],
            -(meta[h] or {}).get("size", 0),
            h,
        ),
    )
    vault = m.vault()
    for start in range(0, len(order), 30):
        with m.transaction() as c:
            for h in order[start : start + 30]:
                x = meta[h]
                if h in old:
                    stats["existing_" + old[h]["status"]] += 1
                    continue
                path, filename = items[h]
                raw = Path(path).read_bytes()
                assert hashlib.sha256(raw).hexdigest() == h
                if not intake.safe_name(filename) or "/" in filename:
                    filename = "Resume-" + h[:12] + Path(path).suffix
                d = read(h)
                r = d.get("result")
                reason = None
                if not x:
                    reason = "unreadable"
                elif x["warn"]:
                    reason = "instruction warning"
                elif not x["resume"]:
                    reason = "insufficient resume evidence"
                elif x["content"] in bytext:
                    reason = "duplicate text"
                elif x["e"] and x["e"] in bymail:
                    reason = "shared email"
                elif x["p"] and x["p"] in byphone:
                    reason = "shared phone"
                elif x["many"]:
                    reason = "multiple emails"
                if r:
                    r["automation"] = (
                        "Import review: " + reason
                        if reason
                        else "Imported locally. Verify extracted details against the source."
                    )
                uid = m.uid()
                status = "failed" if not x else "review"
                c.execute(
                    """insert into uploads(id,org,actor,filename,fingerprint,status,payload,result,created,attempts)
                    values(?,?,?,?,?,?,?,?,?,?)""",
                    (
                        uid,
                        org,
                        u["id"],
                        filename,
                        h,
                        status,
                        vault.encrypt(raw),
                        vault.encrypt(json.dumps(r).encode()) if r else None,
                        m.now(),
                        0,
                    ),
                )
                m.audit(c, u, "upload.imported", uid)
                if reason:
                    stats[reason] += 1
                    continue
                label = x["n"] or "Name not found"
                review = m.Review(name=label, email=x["e"], incomplete=not x["e"])
                linked = m.link_review(c, u, uid, review, missing_name=not x["n"])
                cid = linked["id"]
                if x["e"]:
                    bymail[x["e"]] = cid
                if x["p"]:
                    byphone[x["p"]] = cid
                bytext[x["content"]] = cid
                if not x["match"] or not x["e"]:
                    c.execute(
                        """insert into profiles(candidate,org,state,revision,details) values(?,?,?,1,?)
                              on conflict(candidate) do nothing""",
                        (cid, org, "Pending Review", vault.encrypt(b"{}")),
                    )
                    stats["pending"] += 1
                else:
                    stats["created"] += 1
                c.execute(
                    "insert into rag.link_index(upload) values(?) on conflict do nothing",
                    (uid,),
                )
        if start % 300 == 0:
            progress(stats)
    progress(stats)


if __name__ == "__main__":
    run()
