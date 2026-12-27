"""Archive public data only. Verify every archive member, including GZIP and CSV row counts."""
import io,zipfile,time
from release_base import *
OUT=ROOT/'member_a'/'deliverables'
def package(src):
    manifest=json_data(src/'manifest.json')
    version={'sample':VERSION,'v1':VERSION,'v2':'movies-v2','v3':'movies-v3'}[src.name]
    name=version+('-sample' if src.name=='sample' else '')+'.zip'
    dest=OUT/name
    temporary=OUT/(name+'.pending')
    require(manifest['dataset']==src.name and manifest['version']==version,name)
    checks={}
    for line in (src/'SHA256SUMS').read_text(encoding='utf8').splitlines():
        h,k=line.split('  ',1)
        require(k not in checks and len(h)==64,k)
        checks[k]=h
    require(set(checks)==set(manifest['files'])|{'manifest.json','manifest.csv'},name)
    checks['SHA256SUMS']=digest(src/'SHA256SUMS')
    allowed=set(checks)
    require({p.relative_to(src).as_posix() for p in src.rglob('*') if p.is_file()}==allowed,'Untracked files in '+src.name)
    for k in allowed: require(src.resolve() in (src/k).resolve().parents and not (src/k).is_symlink(),k)
    with zipfile.ZipFile(temporary,'w',allowZip64=True) as archive:
        for k in sorted(allowed):
            entry=zipfile.ZipInfo(src.name+'/'+k,datetime.fromisoformat(manifest['exported_at']).timetuple()[:6])
            entry.compress_type=zipfile.ZIP_STORED if k.endswith('.gz') else zipfile.ZIP_DEFLATED
            with (src/k).open('rb') as data,archive.open(entry,'w') as output:
                shutil.copyfileobj(data,output,length=2**20)
    print('Wrote',name,temporary.stat().st_size,flush=True)
    with zipfile.ZipFile(temporary) as archive:
        prefix=src.name+'/'
        require(len(archive.namelist())==len(checks) and set(archive.namelist())=={prefix+k for k in checks},name)
        entries=list(csv.DictReader(io.StringIO(archive.read(prefix+'manifest.csv').decode('utf8'),newline='')))
        require(len(entries)==len(manifest['files']) and {r['path'] for r in entries}==set(manifest['files']),name)
        require(json.loads(archive.read(prefix+'manifest.json'))==manifest,name)
        for row in entries:
            k=row['path']
            info=manifest['files'][k]
            require(int(row['rows'])==info['rows'] and int(row['bytes'])==info['bytes']==archive.getinfo(prefix+k).file_size and row['sha256']==info['sha256']==checks[k],k)
        for k,h in sorted(checks.items()):
            p=prefix+k
            mode=archive.getinfo(p).compress_type
            require(mode==(zipfile.ZIP_STORED if k.endswith('.gz') else zipfile.ZIP_DEFLATED),k)
            with archive.open(p) as f:
                sha=hashlib.sha256()
                for block in iter(lambda:f.read(2**20),b''):sha.update(block)
                require(sha.hexdigest()==h,k)
            if k not in manifest['files']:continue
            info=manifest['files'][k]
            with archive.open(p) as data:
                stream=gzip.GzipFile(fileobj=data) if k.endswith('.gz') else data
                if '.csv' in k:
                    with io.TextIOWrapper(stream,encoding='utf-8-sig',newline='') as f:
                        csv_reader=csv.reader(f)
                        require(next(csv_reader)==info['columns'],k)
                        n=sum(1 for row in csv_reader)
                elif k.endswith('.jsonl.gz'):
                    n=sum(1 for row in stream)
                    stream.close()
                elif k.endswith('.json'):
                    json.load(stream)
                    n=1
                else: raise ValueError(k)
                require(n==info['rows'],('Row count mismatch',k,n,info['rows']))
    if dest.exists():
        require(digest(temporary)==digest(dest),f'Existing {name} differs. Preserve release before updating.')
    temporary.replace(dest)
    result=dict(name=name,edition=src.name,bytes=dest.stat().st_size,sha256=digest(dest),
                manifest_sha256=checks['manifest.json'],data_files=len(entries),verified_entries=len(checks),
                zip_crc='passed',file_sha256='passed',inner_rows='passed',reviews=manifest['quality']['reviews']['review_rows'])
    print(json.dumps(result),flush=True)
    return result
def run():
    OUT.mkdir(exist_ok=True)
    receipt=OUT/'release_verification.json'
    results=[package(SAMPLE),package(V1)]
    if (HOME/'v2').is_dir():
        results.append(dict(package(HOME/'v2'),version='movies-v2',checked_at=now()))
    elif receipt.exists():
        results.extend(r for r in json_data(receipt)['packages'] if r['edition']=='v2')
    if (HOME/'v3').is_dir():
        results.append(dict(package(HOME/'v3'),version='movies-v3',checked_at=now()))
    elif receipt.exists():
        results.extend(r for r in json_data(receipt)['packages'] if r['edition']=='v3')
    write_json(receipt,dict(version=VERSION,checked_at=now(),packages=results))
if __name__=='__main__':run()
