"""Revalidate the five staged outputs with corrected deterministic rules."""
import json
from pathlib import Path
import main as m
import resume6 as parser

folder=Path(r"D:\TechVault-Data\PG16\profile6-pilot")
vault=m.vault()
for i in range(1,6):
    path=folder/f"trial-{i}.enc"
    if not path.exists():
        continue
    saved=json.loads(vault.decrypt(path.read_bytes()))
    j=saved["parsed"]
    text=j["preview"]
    with m.transaction() as c:
        c.execute("set transaction read only")
        row=c.execute("select filename from uploads where fingerprint=? and status='linked'",(saved["fingerprint"],)).fetchone()
    facts=[x for x in j["evidence6"] if x["field"] not in parser.CONTACT]
    assert len(text)<3200
    result=parser.enrich(text,j,lambda t,e:{"facts":facts})
    parser.header_match(result,row["filename"])
    p=result["profile6"]
    metrics=dict(name=bool(p["full_name"]),emails=len(p["emails"]),phones=len(p["phones"]),
                 jobs=len(p["professional_experience"]),projects=len(p["projects"]),degrees=len(p["education"]),skills=len(p["skills"]))
    saved["metrics"]=metrics
    dest=folder/f"checked-{i}.enc"
    dest.write_bytes(vault.encrypt(json.dumps(saved).encode()))
    assert json.loads(vault.decrypt(dest.read_bytes()))["metrics"]==metrics
    print(i,metrics)

