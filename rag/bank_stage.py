from pathlib import Path
import hashlib,io,json,zipfile,collections,subprocess,os
base=Path("D:/TechVault-Data/PG16/BankImport")
base.mkdir(exist_ok=True)
source=Path.home()/"Downloads/Resumes.zip"
stats=collections.Counter()
files={}
def walk(z,level=0):
    assert level<=4
    for member in z.infolist():
        if member.is_dir(): continue
        ext=Path(member.filename).suffix.lower()
        if ext not in ('.pdf','.doc','.docx','.txt','.zip'):continue
        assert member.file_size<=250_000_000 and stats['read']<4_000_000_000
        data=z.read(member)
        stats['read']+=len(data)
        if ext=='.zip':
            stats['nested']+=1
            with zipfile.ZipFile(io.BytesIO(data)) as inner:walk(inner,level+1)
            continue
        digest=hashlib.sha256(data).hexdigest()
        if digest in files:
            stats['duplicates']+=1
            continue
        if not 0<len(data)<=4194304:
            stats['size']+=1
            files[digest]=None
            continue
        stats[ext]+=1
        group='batch%03d'%(len(files)//200)
        d=base/group
        d.mkdir(exist_ok=True)
        p=d/(digest+ext)
        p.write_bytes(data)
        files[digest]=[str(p),Path(member.filename.replace('\\','/')).name]
with zipfile.ZipFile(source) as z:walk(z)
print(stats,flush=True)
(base/'inventory.json').write_text(json.dumps(files))
for folder in sorted(base.glob("batch*")):
    proc=subprocess.run([r'C:\Program Files\Windows Defender\MpCmdRun.exe','-Scan','-ScanType','3','-File',str(folder),'-DisableRemediation'],capture_output=True,timeout=300,creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode or b'found no threats' not in proc.stdout.lower():
        print('No clean verdict',folder.name,proc.returncode,flush=True)
        continue
    (base/(folder.name+'.clean')).touch()
    print(folder.name,'clean',flush=True)
