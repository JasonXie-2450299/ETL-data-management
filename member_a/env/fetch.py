"""Optional resumable private mirror of the exact official PPA package."""
import concurrent.futures as cf
from pathlib import Path
import hashlib,os,time,urllib.request

url='https://ppa.launchpadcontent.net/opengauss/opengauss/ubuntu/pool/main/o/opengauss/opengauss_6.0.0~ubuntu22.04_amd64.deb'
expected='954f1d790b0479fccfe60b64418cb4fb385830e729670ba1949e69a359ac90ed'
total=85214928
root=Path.home()/'.local/movies-a/packages'
os.umask(0o077)
root.mkdir(exist_ok=True,parents=True)
dest=root/'verified.deb'
def check(p):
    return p.is_file() and p.stat().st_size==total and hashlib.sha256(p.read_bytes()).hexdigest()==expected
def get(bounds):
    start,end=bounds
    file=root/f'part-{start}-{end}'
    for trial in range(4):
        if check(dest):return
        current=file.stat().st_size if file.exists() else 0
        a=start+current
        if a==end:return file
        try:
            req=urllib.request.Request(url,headers={'Range':f'bytes={a}-{end-1}'})
            with urllib.request.urlopen(req,timeout=70) as f:
                if f.status!=206 or f.getheader('Content-Range')!=f'bytes {a}-{end-1}/{total}':
                    raise ValueError('PPA did not return the requested range')
                with file.open('ab') as out:
                    while data:=f.read(65536):
                        out.write(data)
            if file.stat().st_size==end-start:
                print('OK',start,end,flush=True)
                return file
        except Exception as exc:
            print(str(exc),flush=True)
            time.sleep(3+trial)
    raise ValueError('download incomplete')

if not check(dest):
    prev=root/'opengauss.deb'
    begin=prev.stat().st_size if prev.exists() else 0
    if begin>=total and not check(prev):begin=0
    prefix=prev.read_bytes()[:begin] if begin else b''
    step=4*1024*1024
    prefix=prefix[:begin//step*step]
    if check(prev):prefix=prev.read_bytes()
    print('reusing',len(prefix),'bytes',flush=True)
    parts=[(i,min(total,i+step)) for i in range(len(prefix),total,step)]
    with cf.ThreadPoolExecutor(6) as ex:
        segments=list(ex.map(get,parts))
    temp=root/'verified.tmp'
    with temp.open('wb') as f:
        f.write(prefix)
        for s in segments:f.write(s.read_bytes())
    if not check(temp):raise ValueError('package hash mismatch')
    temp.replace(dest)
print('PPA SHA-256 verified.')
