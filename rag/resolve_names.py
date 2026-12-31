import collections
import json
import sys

import main as m

from .identity import norm, recover


def run():
    with m.transaction() as c:
        (actor,) = c.execute(
            "select id,role,org from users where role='Admin'"
        ).fetchall()
        rows = c.execute(
            """select c.id,c.name,c.email,p.state,p.revision,u.id as upload,u.result,u.filename,u.fingerprint
        from candidates c join resume_links l on c.id=l.candidate and c.org=l.org
        join uploads u on u.id=l.upload and u.org=l.org
        left join profiles p on p.candidate=c.id and p.org=c.org
        where c.org=? and u.status='linked' and l.version=1 and not exists(select from resume_links r where r.candidate=c.id and r.version>1)
        and not exists(select from candidate_controls b where b.candidate=c.id and b.blocked<>0)
        and not exists(select from merges g where g.origin=c.id)
        and not exists(select from profile_events e where e.candidate=c.id and e.event like ?)
        """,
            (actor["org"], "profile.update.%"),
        ).fetchall()
    stats = collections.Counter()
    updates = []
    vault = m.vault()
    for row in rows:
        r = json.loads(vault.decrypt(row["result"]))
        if r.get("instruction_warning") or not r.get("preview"):
            continue
        pending = row["state"] == "Pending Review"
        missing = row["name"] == "Unverified applicant " + row["fingerprint"][:10]
        group = "missing" if missing else "pending" if pending else "baseline"
        f = recover(r["preview"], row["filename"], row["email"])
        agree = f and norm(row["name"]) == norm(f["value"])
        if f:
            stats[
                (
                    group,
                    f["tier"],
                    "new" if missing else "agree" if agree else "disagree",
                )
            ] += 1
        else:
            stats[(group, "none")] += 1
        if not pending or row["revision"] != 1 or not f or not (missing or agree):
            continue
        quality = r.get("stack", {}).get("evidence") or any(
            a["field"] in ("company", "title", "degree", "employment_history")
            for a in r["fields"]
        )
        has_email = bool(row["email"] and row["email"].lower() in r["preview"].lower())
        promote = bool(
            has_email
            and quality
            and f["tier"] in ("both", "email")
            and (f["first"] or f["ml"] or f["label"])
        )
        # Split-line guesses disagreed with known names in the validation pass.
        if f["tier"] in ("weak","split"):
            continue
        if (
            f["tier"] == "file"
            and agree
            and f["ml"]
            and f["first"]
            and has_email
            and quality
            and any(a["field"] == "phone" and a["line"] <= 15 for a in r["fields"])
        ):
            promote = True
        if missing or promote:
            stats[("plan", group, "new" if promote else "keep")] += 1
            updates.append((row, r, f, missing, promote))
    print(sorted(stats.items()), flush=True)
    if "--apply" in sys.argv:
        apply(actor, updates, vault)


def apply(actor, updates, vault):
    counts = collections.Counter()
    with m.transaction() as c:
        c.execute("set local lock_timeout = '5s'")
        for row, r, f, missing, promote in updates:
            cid = row["id"]
            org = actor["org"]
            locked = c.execute(
                """select c.name,c.email,u.result,p.state,p.revision,p.details from candidates c
            join profiles p on p.candidate=c.id and p.org=c.org
            join resume_links l on l.candidate=c.id and l.org=c.org
            join uploads u on u.id=l.upload and u.org=c.org
            where c.id=? and c.org=? and l.upload=? and u.status='linked'
            and not exists(select 1 from resume_links newer where newer.candidate=c.id and newer.version>1)
            and not exists(select 1 from candidate_controls b where b.candidate=c.id and b.blocked<>0)
            and not exists(select 1 from merges g where g.origin=c.id)
            and not exists(select 1 from profile_events e where e.candidate=c.id and e.event like ?)
            for update of c,p,u""",
                (cid, org, row["upload"], "profile.update.%"),
            ).fetchone()
            if (
                not locked
                or locked["revision"] != 1
                or locked["state"] != "Pending Review"
                or locked["name"] != row["name"]
                or locked["email"] != row["email"]
                or locked["result"] != row["result"]
                or json.loads(vault.decrypt(locked["details"])) != {}
            ):
                counts["skipped"] += 1
                continue
            if not r["preview"][f["start"] : f["end"]] == f["value"]:
                raise ValueError("Source mismatch")
            previous = dict(
                name=row["name"],
                state=locked["state"],
                tier=f["tier"],
                method=f["method"],
            )
            if missing:
                previous["prior_names"] = [
                    x for x in r["fields"] if x["field"] == "name"
                ]
                r["fields"] = [f] + [x for x in r["fields"] if x["field"] != "name"]
                r["unknown"] = [x for x in r["unknown"] if x != "name"]
                updated = " ".join(f["value"].split())
                c.execute(
                    "update candidates set name=? where id=? and org=?",
                    (updated, cid, org),
                )
                c.execute(
                    "update uploads set result=? where id=? and org=?",
                    (vault.encrypt(json.dumps(r).encode()), row["upload"], org),
                )
                counts["recovered"] += 1
            state = "New" if promote else "Pending Review"
            c.execute(
                "update profiles set state=?,revision=revision+1 where candidate=? and org=?",
                (state, cid, org),
            )
            m.timeline(
                c, actor, cid, "profile.update.identity_v3", json.dumps(previous)
            )
            counts[state] += 1
    print("Applied", dict(counts), flush=True)


if __name__ == "__main__":
    run()
