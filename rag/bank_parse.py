from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import json,io,hashlib,time,logging,os,sys
import intake
from rag.extract import docx_text
from pypdf import PdfReader
base=Path("D:/TechVault-Data/PG16/BankImport")
logging.disable(logging.CRITICAL)
os.environ["TV_LOCAL_MODEL"]=""
def one(item):
    digest,p=item
    target=base/"parsed"/(digest+".json")
    if target.exists():return "cached"
    try:
        raw=p.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError()
        if p.suffix==".pdf":
            pdf=PdfReader(io.BytesIO(raw),strict=True)
            if pdf.is_encrypted or not 1<=len(pdf.pages)<=30:raise ValueError()
            pages=[page.extract_text() or "" for page in pdf.pages]
        elif p.suffix==".docx":pages=[docx_text(raw)]
        else:pages=[intake.extract(p.name,raw)]
        pages=[p.replace("\r\n","\n").replace("\r","\n").replace("\0","") for p in pages]
        text="\n".join(pages)
        if not text.strip() or len(text)>100000:raise ValueError()
        result=intake.parse(text)
        obj=dict(pages=pages,result=result)
        status="warning" if result["instruction_warning"] else "parsed"
    except Exception as exc:
        status=type(exc).__name__
        obj=dict(error=status)
    tmp=target.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj))
    tmp.replace(target)
    return status
if __name__=="__main__":
    import collections
    (base/"parsed").mkdir(exist_ok=True)
    stats=collections.Counter()
    with ProcessPoolExecutor(max_workers=5) as pool:
        for d in sorted(base.glob("batch[0-9][0-9][0-9]")):
            for _ in range(180):
                if (base/(d.name+".clean")).exists():break
                time.sleep(1)
            else:continue
            stats.update(pool.map(one,[(p.stem,p) for p in d.iterdir()],chunksize=3))
            print(d.name,stats,flush=True)
