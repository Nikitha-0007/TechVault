import time,hashlib,json,sqlite3
from .embedding import chunks,embed
from pathlib import Path
base=Path("D:/TechVault-Data/PG16/BankImport")
def digest(part):
    return hashlib.sha256(part.content.encode()).digest()
if __name__=="__main__":
    db=sqlite3.connect(base/"vectors.db",timeout=60)
    db.execute("pragma journal_mode=WAL")
    db.execute("create table if not exists vec(h blob primary key,v blob not null)")
    db.execute("create table if not exists processed(id text primary key,status text)")
    done={r[0] for r in db.execute("select id from processed")}
    known={r[0] for r in db.execute("select h from vec")}
    target=sum(bool(v) for v in json.loads((base/"inventory.json").read_text()).values())
    while len(done)<target:
        paths=[p for p in (base/'parsed').glob('*.json') if p.stem not in done]
        if not paths:
            time.sleep(3)
            continue
        for i in range(0,len(paths),32):
            todo={}
            rows=[]
            for path in paths[i:i+32]:
                data=json.loads(path.read_text())
                status='review'
                if 'pages' in data and not data['result']['instruction_warning']:
                    try:
                        parts=chunks(data['pages'],False)
                        for part in parts:
                            h=digest(part)
                            if h not in known:todo[h]=part
                        status='ok'
                    except ValueError:status='length'
                rows.append((path.stem,status))
            order=sorted(todo,key=lambda h:todo[h].tokens)
            for j in range(0,len(order),256):
                keys=order[j:j+256]
                vectors=embed([todo[h].content for h in keys])
                with db:db.executemany("insert into vec values(?,?)",[(h,v.tobytes()) for h,v in zip(keys,vectors,strict=True)])
            with db:db.executemany("insert into processed values(?,?)",rows)
            known.update(todo)
            done.update(r[0] for r in rows)
            print(len(done),len(known),flush=True)
