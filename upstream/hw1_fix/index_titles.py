"""Offline blocking by normalized titles; retain source keys and row numbers."""
import gzip,json,sqlite3,re,unicodedata as u,hashlib,time
from collections import defaultdict
from pathlib import Path
from imdb_sources import BASE,ROOT
OUT=ROOT.parent/'数据仓库小组数据包'/'MoviesDW_HW1'
FULL=OUT.with_name('MoviesDW_Full')
FILM=OUT/'film_layer'/'films.sqlite'
REV=OUT/'review_layer'/'reviews.sqlite'
PEOPLE=OUT/'people_layer'/'people.sqlite'
INDEX=ROOT/'match_candidates.jsonl.gz'
def key(s):
    s=u.normalize('NFKD',s.casefold())
    if not s.isascii(): s=''.join(c for c in s if not u.combining(c))
    return ' '.join(re.sub(r'[^\w]+',' ',s).split())
def js(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'),sort_keys=True)
def ro(path):
    db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    db.row_factory=sqlite3.Row
    return db
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def lines(name):
    file=BASE/(name+'.tsv.gz')
    meta=json.loads((BASE/(name+'.json')).read_bytes())
    assert file.stat().st_size==meta['bytes'] and sha(file)==meta['sha256']
    with gzip.open(file,'rb') as f:
        next(f)
        yield from enumerate(f,2)
def main():
    db=ro(FILM)
    keys={key(r[0]) for r in db.execute("select clean_title from product where category='movie'")}
    keys.discard('')
    candidates={}
    for n,row in lines('title.basics'):
        t=row.rstrip(b'\r\n').split(b'\t')
        if len(t)!=9 or t[1] not in (b'movie',b'tvMovie',b'video',b'tvSeries',b'tvMiniSeries',b'short',b'tvSpecial',b'tvShort'):continue
        if t[5].isdigit() and int(t[5])>2015:continue
        a=t[2].decode()
        b=t[3].decode()
        match={key(a),key(b)}&keys
        if not match:continue
        candidates[t[0]]=dict(id=t[0].decode(),type=t[1].decode(),title=a,original=b,keys=sorted(match),
            year=int(t[5]) if t[5].isdigit() else None,minutes=int(t[7]) if t[7].isdigit() else None,
            genres=[] if t[8]==b'\\N' else t[8].decode().split(','),line=n,crew_line=None,dirs={},name_rows={})
    print('IMDb title blocks',len(candidates),flush=True)
    writers=defaultdict(list)
    for n,row in lines('title.crew'):
        ident,_,rest=row.partition(b'\t')
        if ident not in candidates:continue
        c=candidates[ident]
        c['crew_line']=n
        for pid in rest.partition(b'\t')[0].split(b','):
            if pid.startswith(b'nm'):writers[pid].append(c)
    print('Director keys requested',len(writers),flush=True)
    for n,row in lines('name.basics'):
        pid,_,rest=row.partition(b'\t')
        if pid not in writers:continue
        name=rest.partition(b'\t')[0].decode()
        for c in writers[pid]:
            c['dirs'][pid.decode()]=name
            c['name_rows'][pid.decode()]=n
    with gzip.open(INDEX.with_suffix('.temp'),'wt',encoding='utf8',compresslevel=2) as out:
        for c in candidates.values():
            out.write(js(c)+'\n')
    INDEX.with_suffix('.temp').replace(INDEX)
    print('Director names joined',sum(bool(x['dirs']) for x in candidates.values()),flush=True)
if __name__=='__main__':main()
