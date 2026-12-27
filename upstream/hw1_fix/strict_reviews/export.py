"""Export the strict review subset with an explicitly selected, stable IMDb work_id."""
from pathlib import Path
from collections import Counter
from concurrent.futures import ProcessPoolExecutor,as_completed
import sqlite3,gzip,hashlib,json,time,os,struct
HERE=Path(__file__).resolve().parent
HW=HERE.parents[1]/'数据仓库小组数据包'/'MoviesDW_HW1'
DB=HW/'integration/warehouse.sqlite'
SRC=HW/'analysis/movie_reviews'
DEST=HW/'warehouse_ready/reviews'
SQL="""SELECT x.asin,m.movie_id,'imdb:'||m.imdb_id AS work_id
FROM movie m JOIN mapping x ON x.movie_id=m.movie_id
WHERE m.match_status='matched' AND m.imdb_id IS NOT NULL
AND (m.earliest_review_time IS NULL OR m.release_year<=cast(substr(m.earliest_review_time,1,4) as int)+1)"""
def verify(ok,why):
    if not ok:raise ValueError(why)
def lookup():
    con=sqlite3.connect(DB.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    data=list(con.execute(SQL))
    con.close()
    mapping={a:(m,w) for a,m,w in data}
    verify(len(mapping)==len(data)>0,'Duplicate or empty ASIN inventory')
    return mapping
def digest(file):
    with file.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def part(name):
    mapping=lookup()
    read=kept=0
    by_asin=Counter()
    source_hash=hashlib.sha256()
    expected=hashlib.sha256()
    original=SRC/name
    tmp=HERE/(name+'.tmp')
    with gzip.open(original,'rb') as f, tmp.open('wb') as stream, gzip.GzipFile(filename='',mode='wb',fileobj=stream,compresslevel=2,mtime=0) as out:
        for line in f:
            read+=1
            obj=json.loads(line)
            a=obj['asin']
            if a not in mapping:continue
            mid,wid=mapping[a]
            verify(mid==obj['movie_id'] and 'work_id' not in obj and line.startswith(b'{'),a)
            source_hash.update(line)
            emitted=b'{"work_id":"'+wid.encode('ascii')+b'",'+line[1:]
            out.write(emitted)
            expected.update(emitted)
            kept+=1
            by_asin[a]+=1
    actual=hashlib.sha256()
    restored=hashlib.sha256()
    second=Counter()
    shas=set()
    with gzip.open(tmp,'rb') as f, (HERE/(name+'.ids')).open('wb') as ids:
        for line in f:
            obj=json.loads(line)
            a=obj['asin']
            verify(mapping[a]==(obj['movie_id'],obj['work_id']),a)
            verify('text' in obj and 'summary' in obj and obj['edition_id']=='ed_'+a,a)
            rec=obj['record_number']
            sha,number=obj['source_review_id'].split(':')
            shas.add(sha)
            verify(number==str(rec) and obj['logical_review_id'].startswith('L:'),rec)
            binary=bytes.fromhex(obj['logical_review_id'][2:])
            verify(len(binary)==32,rec)
            ids.write(struct.pack('<I32s',rec,binary))
            actual.update(line)
            restored.update(b'{'+line.split(b',',1)[1])
            second[a]+=1
    verify(by_asin==second and expected.digest()==actual.digest() and source_hash.digest()==restored.digest(),name)
    return dict(name=name,source_rows=read,rows=kept,uncompressed_sha256=actual.hexdigest(),sha256=digest(tmp),
                source_sha256=digest(original),bytes=tmp.stat().st_size,original_selected_lines_sha256=restored.hexdigest()),by_asin,shas
def main():
    start=time.monotonic()
    DEST.mkdir(parents=True,exist_ok=True)
    mapping=lookup()
    parts=sorted(p.name for p in SRC.glob('part-*.jsonl.gz'))
    verify(parts==[f'part-{i:03d}.jsonl.gz' for i in range(10)],'Unexpected partition list')
    print('Eligible ASINs',len(mapping),'work IDs',len(set(w for m,w in mapping.values())),flush=True)
    rows=[]
    combined=Counter()
    hashes=set()
    with ProcessPoolExecutor(max_workers=3) as workers:
        jobs=[workers.submit(part,name) for name in parts]
        for job in as_completed(jobs):
            info,by_asin,shas=job.result()
            combined.update(by_asin)
            rows.append(info)
            hashes.update(shas)
            print(info['name'],info['rows'],'rows',len(rows),'of 10, seconds',round(time.monotonic()-start,1),flush=True)
    verify(lookup()==mapping,'Source inventory changed during export')
    verify(len(hashes)==1,'Multiple input review sources')
    source_records=set()
    logical_ids=set()
    for name in parts:
        spool=HERE/(name+'.ids')
        for n,l in struct.iter_unpack('<I32s',spool.read_bytes()):
            verify(n not in source_records and l not in logical_ids,('duplicate review',n))
            source_records.add(n)
            logical_ids.add(l)
    n=sum(x['rows'] for x in rows)
    verify(n==len(source_records)==len(logical_ids)==sum(combined.values()),'Review count mismatch')
    summary=dict(sql=SQL,source='analysis/movie_reviews/',destination='warehouse_ready/reviews/',
        relation='strict subset; do not append to source',source_rows=sum(x['source_rows'] for x in rows),
        rows=n,unique_logical_ids=len(logical_ids),unique_source_ids=len(source_records),
        source_review_sha256=next(iter(hashes)),eligible_asins=len(mapping),asins_with_reviews=len(combined),
        eligible_movie_ids=len(set(m for m,w in mapping.values())),movie_ids_with_reviews=len(set(mapping[a][0] for a in combined)),
        eligible_work_ids=len(set(w for m,w in mapping.values())),work_ids_with_reviews=len(set(mapping[a][1] for a in combined)),
        missing_eligible_asins=sorted(mapping.keys()-combined.keys()),
        strict_mapping_verified=True,original_selected_bytes_verified=True,
        bytes=sum(x['bytes'] for x in rows),parts=sorted(rows,key=lambda r:r['name']),
        elapsed_seconds=round(time.monotonic()-start,2))
    for name in parts:
        os.replace(HERE/(name+'.tmp'),DEST/name)
        (HERE/(name+'.ids')).unlink()
    (HERE/'check.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf8')
    print('Verified output',n,len(combined),summary['work_ids_with_reviews'],summary['bytes'],flush=True)
if __name__=='__main__':main()
