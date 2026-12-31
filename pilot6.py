"""Only five eligible records, encrypted staging. No profile writes."""
import hashlib,json,sys
from pathlib import Path
import main as m
import intake,resume6,resume_text

def run():
    directory=Path(r"D:\TechVault-Data\PG16\profile6-pilot")
    directory.mkdir(exist_ok=True)
    vault=m.vault()
    with m.transaction() as c:
        c.execute("set transaction read only")
        (admin,)=c.execute("select id,org from users where role='Admin'").fetchall()
        rows=c.execute("""select c.id,c.name,p.revision,p.details,u.filename,u.id uid,u.fingerprint,u.result
          from candidates c join profiles p on p.org=c.org and p.candidate=c.id
          join resume_links l on l.candidate=c.id and l.org=c.org
          join uploads u on u.id=l.upload and u.org=c.org
          where c.org=? and p.state='Pending Review' and l.version=1 and p.revision=1 and u.status='linked'
          and not exists(select from resume_links where candidate=c.id and version>1)
          and not exists(select from candidate_controls where candidate=c.id and blocked<>0)
          and not exists(select from merges where origin=c.id)
          and not exists(select from profile_events where candidate=c.id and event like ?)
          order by c.id""",(admin["org"],"profile.update.%")).fetchall()
        eligible=[]
        for r in rows:
            j=json.loads(vault.decrypt(r["result"]))
            if j.get("instruction_warning") or json.loads(vault.decrypt(r["details"])) or not r["name"].startswith("Unverified applicant "):
                continue
            size=len(j["preview"])
            if 450<=size<12000:
                eligible.append((size,r))
        selected=sorted(eligible,key=lambda pair:pair[0])[:5]
        for _,r in selected:
            r["payload"]=c.execute("select payload from uploads where id=? and org=?",(r["uid"],admin["org"])).fetchone()["payload"]
    for i,(size,r) in enumerate(selected,1):
        target=directory/f"trial-{i}.enc"
        if target.exists():
            saved=json.loads(vault.decrypt(target.read_bytes()))
            assert saved["fingerprint"]==r["fingerprint"]
            print(i,saved["metrics"],flush=True)
            continue
        print("Trial",i,size,flush=True)
        try:
            raw=vault.decrypt(r["payload"])
            assert hashlib.sha256(raw).hexdigest()==r["fingerprint"]
            intake.scan(raw)
            t=resume6.clean(intake.extract(r["filename"],raw))
            base=intake.parse(t,use_model=False)
            if base["instruction_warning"]:
                raise ValueError()
            j=resume6.enrich(t,base)
            p=j["profile6"]
            metrics=dict(name=bool(p["full_name"]),emails=len(p["emails"]),phones=len(p["phones"]),
                         jobs=len(p["professional_experience"]),projects=len(p["projects"]),degrees=len(p["education"]),skills=len(p["skills"]))
            sealed=vault.encrypt(json.dumps(dict(fingerprint=r["fingerprint"],revision=r["revision"],metrics=metrics,parsed=j)).encode())
            target.write_bytes(sealed)
            print(i,metrics,flush=True)
        except resume6.ParseError as e:
            print(i,"Parsing failed",str(e),flush=True)
        except Exception as e:
            print(i,type(e).__name__,flush=True)

if __name__=="__main__":
    run()

