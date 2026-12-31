"""Read-only integrity check for the v5 pass. Output aggregate counts only."""
import collections
import json

import main as m

from .database import profiles


def run():
    counts = collections.Counter()
    vault = m.vault()
    with m.transaction() as c:
        c.execute("set transaction isolation level repeatable read, read only")
        (actor,) = c.execute("select id,org,role from users where role='Admin'").fetchall()
        c.execute("select set_config('techvault.org',?,true),set_config('techvault.user_id',?,true),set_config('techvault.role',?,true)",
                  (actor["org"],actor["id"],actor["role"]))
        rows = {p["id"]:p for p in profiles(c, actor)}
        events = c.execute("""select e.candidate,e.body,u.result,u.fingerprint from profile_events e
            join resume_links l on l.candidate=e.candidate and l.org=e.org and l.version=1
            join uploads u on u.id=l.upload and u.org=l.org
            where e.org=? and e.event='profile.update.identity_v5'""",(actor["org"],)).fetchall()
        c.execute("set local role techvault_rag_api")
        for event in events:
            cid = event["candidate"]
            row = rows[cid]
            prior = json.loads(vault.decrypt(event["body"]))
            assert prior["state"] == "Pending Review"
            assert row["state"] in ("New", "Pending Review")
            counts[row["state"]] += 1
            if not prior["name"].startswith("Unverified applicant "):
                assert row["name"] == prior["name"]
                counts["unchanged names"] += 1
                continue
            data = json.loads(vault.decrypt(event["result"]))
            (f,) = [x for x in data["fields"] if x["field"]=="name"]
            chunk = c.execute("""select h.content,h.char_start from rag.chunks h join rag.documents d on h.document_id=d.id
                where d.org=? and d.candidate_id=? and d.is_active and d.file_hash=? and h.id=?""",
                (actor["org"],cid,bytes.fromhex(event["fingerprint"]),prior["chunk"])).fetchone()
            assert f["method"] == "document-v5" and f["confidence"] == "unverified"
            assert chunk["char_start"] + f["offset"] == f["start"]
            assert chunk["content"][f["offset"]:f["end"]-chunk["char_start"]] == f["value"]
            assert "".join(row["name"].split()) == "".join(f["value"].split())
            counts["source matches"] += 1
        print("Changes", dict(counts))
        print("Total, pending, missing", len(rows),
              sum(x["state"]=="Pending Review" for x in rows.values()),
              sum(x["name"].startswith("Unverified applicant ") for x in rows.values()))


if __name__=="__main__":
    run()
