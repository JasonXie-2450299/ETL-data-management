"""Produce strict single-movie review facts from the two final SQLite layers and original package."""
from pathlib import Path
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from datetime import datetime,timezone
import argparse,csv,gzip,hashlib,json,math,re,sqlite3,time

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
DEFAULT=ROOT/'数据仓库小组数据包/MoviesDW_HW1'
VERSION='strict_movie_review_v1.0'
def require(ok,detail):
    if not ok:raise ValueError(detail)
def read(path):return json.loads(path.read_bytes())
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def dump(path,obj):
    temp=path.with_suffix('.writing')
    temp.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    temp.replace(path)
def utc():return datetime.now(timezone.utc).isoformat()
def trace(*args):print(utc(),*args,flush=True)
def ro(path):
    require(path.is_file(),path)
    return path.resolve().as_uri()+'?mode=ro&immutable=1'
def connect(base):
    c=sqlite3.connect(ro(base/'review_layer/reviews.sqlite'),uri=True)
    c.execute('ATTACH DATABASE ? AS film',(ro(base/'film_layer/films.sqlite'),))
    c.executescript("""
       CREATE TEMP TABLE target(asin TEXT PRIMARY KEY,movie_id TEXT NOT NULL,edition_id TEXT UNIQUE NOT NULL) WITHOUT ROWID;
       INSERT INTO target SELECT p.asin,l.movie_id,p.edition_id FROM film.product_movie l
         JOIN film.product p USING(asin) JOIN film.movie m USING(movie_id)
         WHERE l.relation_type='single' AND p.category='movie' AND p.status='success'
         AND (SELECT count(*) FROM film.product_movie pm WHERE pm.asin=p.asin)=1;
    """)
    require(c.execute('SELECT count(*),count(DISTINCT movie_id) FROM target').fetchone()==(38179,32722),'Target changed')
    return c
def source(c):return c.execute("SELECT value FROM metadata WHERE key='source_sha256'").fetchone()[0]
def export_part(job):
    base,out,part,inputs=job
    file=out/'movie_reviews'/f'part-{part:03}.jsonl.gz'
    temp=file.with_suffix('.writing')
    mark=out/'checks'/f'part-{part:03}.json'
    if mark.exists() and file.exists():
        check=read(mark)
        if check['input_id']==inputs and check['sha256']==sha(file):
            trace('verified and reused',part)
            return check
    begin=time.monotonic()
    count=0
    lo=hi=None
    with closing(connect(base)) as db, temp.open('wb') as raw, gzip.GzipFile(fileobj=raw,mode='wb',filename='',mtime=0,compresslevel=2) as sink:
        root=base.parent/'MoviesDW_Full'
        src=source(db)
        for i in range(part*5,part*5+5):
            path,digest,nrows,first,last=db.execute("SELECT part_path,sha256,rows,first_number,last_number FROM shard WHERE part=? AND kind='valid'",(i,)).fetchone()
            require(sha(root/path)==digest,path)
            sql="""SELECT r.record_number,r.asin,r.review_time_unix,r.score,r.helpful_votes,r.total_votes,
                 lower(hex(r.strict_key)),r.strict_key IS NULL,t.movie_id,t.edition_id,b.valid_offset+r.batch_line
                 FROM review_base r NOT INDEXED CROSS JOIN target t ON t.asin=r.asin
                 CROSS JOIN batch b ON r.batch_id=b.batch_id
                 LEFT JOIN duplicate d ON d.record_number=r.record_number
                 WHERE r.record_number BETWEEN ? AND ? AND r.quarantined=0 AND d.record_number IS NULL
                 ORDER BY r.record_number"""
            rows=iter(db.execute(sql,(first,last)))
            item=next(rows,None)
            pos=0
            with gzip.open(root/path,'rb') as f:
                for pos,line in enumerate(f,1):
                    if item is None or pos!=item[-1]:continue
                    n,a,ts,score,h,total,strict,no_key,movie,edition,line_no=item
                    r=json.loads(line)
                    require((n,a,ts,score,h,total)==(r['record_number'],r['asin'],r['time_unix'],r['score'],r['helpful_votes'],r['total_votes']),('source',n))
                    require(1<=score<=5 and 0<=h<=total and isinstance(r['text'],str) and isinstance(r['summary'],str),n)
                    require(lo is None or n>hi,('unordered',n))
                    if lo is None:lo=n
                    hi=n
                    source_id=f'{src}:{n}'
                    r.update(movie_id=movie,edition_id=edition,source_review_id=source_id,
                        logical_review_id='L:'+(source_id if no_key else strict),
                        review_time_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime(ts)),
                        helpfulness_ratio=h/total if total else None,
                        source_part=i,source_line=pos)
                    sink.write((json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n').encode())
                    count+=1
                    item=next(rows,None)
                require(pos==nrows and item is None,('unresolved source lines',path))
    temp.replace(file)
    result={'part':part,'file':'movie_reviews/'+file.name,'input_id':inputs,'sha256':sha(file),'bytes':file.stat().st_size,
            'rows':count,'min_record_number':lo,'max_record_number':hi}
    dump(mark,result)
    trace('exported',part,count,round(time.monotonic()-begin,1),'s')
    return result
def prepare(base,out):
    base=base.resolve()
    out=out.resolve()
    (out/'movie_reviews').mkdir(parents=True,exist_ok=True)
    (out/'checks').mkdir(exist_ok=True)
    with closing(connect(base)) as db:
        manifest=sha(base.parent/'MoviesDW_Full/manifest.json')
        require(manifest==db.execute("SELECT value FROM metadata WHERE key='input_manifest_sha256'").fetchone()[0],'Manifest')
        totals=db.execute("""SELECT count(*),sum(valid_count),sum(exact_duplicates),sum(dedup_valid_count),sum(quarantine_count) FROM target JOIN asin_stats USING(asin)""").fetchone()
        require(totals==(38179,1810107,1046,1809061,15457),totals)
        lineage={'manifest':manifest,'films':sha(base/'film_layer/films.sqlite'),'reviews':sha(base/'review_layer/reviews.sqlite'),
                 'film_run_id':db.execute("SELECT value FROM film.metadata WHERE key='run_id'").fetchone()[0],
                 'rule':VERSION,'snap_source_sha256':source(db)}
    inputs=hashlib.sha256(json.dumps(lineage,sort_keys=True).encode()).hexdigest()
    trace('export start',totals)
    jobs=[(base,out,i,inputs) for i in range(10)]
    with ProcessPoolExecutor(max_workers=2) as workers:
        marks=list(workers.map(export_part,jobs))
    require(sum(x['rows'] for x in marks)==totals[3],'count')
    dump(out/'checks'/'source.json',dict(created_at=utc(),inputs=lineage,input_id=inputs,parts=marks))
    trace('export done',totals[3])
    return marks
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--base',type=Path,default=DEFAULT)
    a=ap.parse_args()
    prepare(a.base,a.base/'analysis')
