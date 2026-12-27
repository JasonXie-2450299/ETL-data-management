"""Rebuild the task-1/8 review index from the immutable full export or verified archived task-8 run.
Python 3.11+ standard library only. No legacy movie relationship is copied.
"""
from pathlib import Path
import argparse, csv, datetime, gzip, hashlib, json, sqlite3, time, sys

HERE=Path(__file__).resolve().parent
import os
ARCHIVE=os.environ.get("MOVIESDW_ARCHIVE") == "1"
ROOT=HERE.parents[1]
SHARE=ROOT/'数据仓库小组数据包'
FULL=SHARE/'MoviesDW_Full'
DEFAULT=SHARE/'MoviesDW_HW1'/'review_layer'
OLD=ROOT/'task8'/'output'/'run_8ebe229ce84c3f75e98a42be57b4f3a8'
VERSION='review.hw1.2'
def read(p):return json.loads(p.read_bytes())
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def ensure(value,why):
    if not value:raise ValueError(why)
def trace(*args):print(now(),*args,flush=True)

def build(out,stop=None):
    init=time.monotonic()
    out.mkdir(parents=True,exist_ok=True)
    stamp=sha(FULL/'manifest.json')
    m=read(FULL/'manifest.json')['files']
    def verify(key):
        path=FULL/key
        h=sha(path)
        ensure(h==m[key]['sha256'] and path.stat().st_size==m[key]['bytes'],key)
        return h
    for key in ['audit/review_source.json','audit/review_parts.json','audit/exact_duplicates.csv','audit/asin_counts.csv']:
        verify(key)
    info=read(FULL/'audit/review_source.json')
    src=info['source_sha256']
    if ARCHIVE:
        old_input=read(OLD/'inputs.json')
        for k,f in [('manifest','manifest.json'),('products','products.jsonl.gz')]:
            ensure(sha(ROOT/'task1'/f)==old_input[k+'_sha256'],'Task 1 '+f)
        ensure(src==read(ROOT/'task1/manifest.json')['source']['sha256']==read(OLD/'report.json')['source_sha256'],'source')
    layers=read(FULL/'audit/review_parts.json')
    ensure(len(layers)==50 and layers[0]['first']==1 and layers[-1]['last']==info['source_stats']['records'],'part list')
    db=sqlite3.connect((out/'reviews.sqlite').resolve().as_uri(),uri=True,timeout=60)
    db.executescript('PRAGMA journal_mode=DELETE;PRAGMA synchronous=NORMAL;PRAGMA cache_size=-150000;PRAGMA temp_store=FILE;')
    if ARCHIVE:
        db.execute('ATTACH DATABASE ? AS old',((OLD/'reviews.sqlite').resolve().as_uri()+'?mode=ro&immutable=1',))
        oldmeta=dict(db.execute('SELECT key,value FROM old.metadata'))
        ensure(oldmeta['source_sha256']==src and oldmeta['status']=='complete' and oldmeta['duplicates_verified']=='true','task8 metadata')
    db.executescript("""
    CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS etl_run(run_id INTEGER PRIMARY KEY,started_utc TEXT,ended_utc TEXT,status TEXT,message TEXT);
    CREATE TABLE IF NOT EXISTS shard(part INTEGER,kind TEXT,part_path TEXT,sha256 TEXT,rows INTEGER,first_number INTEGER,last_number INTEGER,
       PRIMARY KEY(part,kind)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS batch(batch_id INTEGER PRIMARY KEY,part INTEGER,valid_offset INTEGER,quarantine_offset INTEGER,
       valid_path TEXT,quarantine_path TEXT,valid_sha256 TEXT,quarantine_sha256 TEXT);
    CREATE TABLE IF NOT EXISTS duplicate(record_number INTEGER PRIMARY KEY,keep_number INTEGER NOT NULL,asin TEXT NOT NULL,
       CHECK(keep_number<record_number));
    CREATE TABLE IF NOT EXISTS review_base(
       record_number INTEGER PRIMARY KEY,batch_id INTEGER NOT NULL,batch_line INTEGER NOT NULL,quarantined INTEGER NOT NULL,
       asin TEXT,reviewer_id TEXT,score REAL,review_time_unix INTEGER,helpful_votes INTEGER,total_votes INTEGER,
       raw_sha BLOB NOT NULL,strict_key BLOB,
       CHECK(quarantined IN (0,1)), CHECK(length(raw_sha)=32), CHECK(score IS NULL OR score BETWEEN 1 AND 5),
       CHECK(quarantined=1 OR (asin IS NOT NULL AND reviewer_id IS NOT NULL AND helpful_votes>=0 AND total_votes>=helpful_votes AND score IS NOT NULL AND review_time_unix IS NOT NULL)));
    CREATE TABLE IF NOT EXISTS quality_issue(record_number INTEGER,code TEXT,PRIMARY KEY(record_number,code)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS cleaning_delta(record_number INTEGER,field TEXT,cleaned_value TEXT,PRIMARY KEY(record_number,field)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS asin_stats(asin TEXT PRIMARY KEY, has_product_details INTEGER, review_count INTEGER,valid_count INTEGER,
       quarantine_count INTEGER,exact_duplicates INTEGER,dedup_valid_count INTEGER,avg_score REAL,dedup_avg_score REAL) WITHOUT ROWID;
    """)
    if ARCHIVE:
        config={'source_sha256':src,'input_manifest_sha256':stamp,'rule_version':VERSION,'task8_version':old_input['version'],'task1_manifest_sha256':old_input['manifest_sha256']}
    else:
        config={'source_sha256':src,'input_manifest_sha256':stamp,
                'rule_version':VERSION+'.full','task8_version':'task8-1.0.0','batch_scope':'full_partition'}
    for k,v in config.items():
        db.execute('INSERT OR IGNORE INTO metadata VALUES(?,?)',(k,v))
        ensure(db.execute('SELECT value FROM metadata WHERE key=?',(k,)).fetchone()[0]==v,'Changed source or rules. Choose another --out.')
    rid=db.execute('INSERT INTO etl_run(started_utc,status) VALUES(?,?)',(now(),'running')).lastrowid
    db.execute("UPDATE etl_run SET status='interrupted' WHERE run_id<? AND status='running'",(rid,))
    db.commit()
    def finish(status,msg):
        with db:db.execute('UPDATE etl_run SET ended_utc=?,status=?,message=? WHERE run_id=?',(now(),status,msg,rid))
        db.close()
        trace(status,msg)
    try:
        if not db.execute('select count(*) from asin_stats').fetchone()[0]:
            with db:
                if ARCHIVE:
                    valid=quar=0
                    for b,vpath,qpath,vsha,qsha,n,nv,nq in db.execute('select * from old.batch order by batch_id'):
                        if (b-1)%32==0:valid=quar=0
                        db.execute('INSERT INTO batch VALUES(?,?,?,?,?,?,?,?)',(b,(b-1)//32,valid,quar,vpath,qpath,vsha,qsha))
                        valid+=nv
                        quar+=nq
                with (FULL/'audit/exact_duplicates.csv').open(encoding='utf-8-sig',newline='') as f:
                    db.executemany('INSERT INTO duplicate VALUES(?,?,?)',((int(r['duplicate_record_number']),int(r['keep_record_number']),r['asin']) for r in csv.DictReader(f)))
                with (FULL/'audit/asin_counts.csv').open(encoding='utf-8-sig',newline='') as f:
                    rows=csv.reader(f)
                    next(rows)
                    db.executemany('INSERT INTO asin_stats VALUES(?,?,?,?,?,?,?,?,?)',([x or None for x in r] for r in rows))
                if ARCHIVE:
                    db.execute('INSERT INTO quality_issue SELECT * FROM old.quality_issue')
                    db.execute('INSERT INTO cleaning_delta SELECT * FROM old.cleaning_delta')
            trace('review inventory ready')
        resumed=0
        for i,r in enumerate(layers):
            ensure(i==r['part'] and r['last']-r['first']+1==r['valid']+r['quarantine'],'shard count')
            data=[]
            for kind in ['valid','quarantine']:
                key=f'reviews/{kind}/part-{i:03}.jsonl.gz'
                data.append((i,kind,key,verify(key),r[kind],r['first'],r['last']))
            if db.execute('SELECT count(*) FROM shard WHERE part=?',(i,)).fetchone()[0]==2:
                resumed+=1
                continue
            with db:
                if ARCHIVE:
                    db.execute("""INSERT INTO review_base
                       SELECT record_number,batch_id,file_line,kind='quarantine',asin,reviewer_id,score,review_time_unix,
                              helpful_votes,total_votes,raw_record_sha256,strict_key
                       FROM old.review WHERE record_number BETWEEN ? AND ? ORDER BY record_number""",(r['first'],r['last']))
                else:
                    from replay_full import load_part
                    load_part(db,FULL,r,src)
                n,bad=db.execute('SELECT count(*),sum(quarantined) FROM review_base WHERE record_number BETWEEN ? AND ?',(r['first'],r['last'])).fetchone()
                ensure(n==r['last']-r['first']+1 and bad==r['quarantine'],'source shard bounds')
                db.executemany('INSERT INTO shard VALUES(?,?,?,?,?,?,?)',data)
            if i%5==4 or i==0:trace('shards',i+1,'/ 50',round(time.monotonic()-init,1),'s')
            if stop and i+1>=stop:
                finish('checkpoint','controlled interruption at part '+str(i))
                return
        trace('checking duplicate mappings and all ASIN counts')
        if ARCHIVE:
            matches=db.execute("""SELECT count(*) FROM duplicate d JOIN review_base r USING(record_number)
              JOIN review_base k ON k.record_number=d.keep_number JOIN old.exact_group g ON g.strict_key=r.strict_key
              WHERE r.asin=d.asin AND k.asin=d.asin AND r.strict_key=k.strict_key AND r.quarantined=0 AND k.quarantined=0
              AND g.status='verified_equal' AND g.members=g.checked_count AND g.representative=d.keep_number""").fetchone()[0]
        else:
            from replay_full import validate_duplicates
            matches=validate_duplicates(db)
        ensure(matches==5034==db.execute('SELECT count(*) FROM duplicate').fetchone()[0],'invalid duplicates')
        if not db.execute("SELECT 1 FROM metadata WHERE key='verified'").fetchone():
            db.executescript("""
            CREATE INDEX IF NOT EXISTS review_asin ON review_base(asin);
            CREATE INDEX IF NOT EXISTS review_user ON review_base(reviewer_id,quarantined);
            """)
            trace('indexes ready')
            row=db.execute("""SELECT count(*),sum(v) FROM (SELECT reviewer_id,min(quarantined)=0 AS v FROM review_base
               WHERE reviewer_id IS NOT NULL AND reviewer_id!='' GROUP BY reviewer_id)""").fetchone()
            ensure(row==(info['distinct_counts']['users'],info['distinct_counts']['valid_users']),'distinct users')
            db.executescript("""
              CREATE TEMP TABLE counts AS
              SELECT r.asin,count(*) AS n,sum(r.quarantined) AS q,count(d.record_number) AS dup,
              avg(CASE WHEN r.quarantined=0 THEN r.score END) AS av,
              avg(CASE WHEN r.quarantined=0 AND d.record_number IS NULL THEN r.score END) AS dav
              FROM review_base r NOT INDEXED LEFT JOIN duplicate d USING(record_number)
              WHERE r.asin IS NOT NULL GROUP BY r.asin;
            """)
            diff=db.execute("""SELECT count(*) FROM counts c JOIN asin_stats s ON s.asin=c.asin WHERE
               c.n=s.review_count AND c.n-c.q=s.valid_count AND c.q=s.quarantine_count AND c.dup=s.exact_duplicates
               AND c.n-c.q-c.dup=s.dedup_valid_count AND (c.av IS s.avg_score OR abs(c.av-s.avg_score)<0.0000001)
               AND (c.dav IS s.dedup_avg_score OR abs(c.dav-s.dedup_avg_score)<0.0000001)""").fetchone()[0]
            ensure(diff==253059==db.execute('SELECT count(*) FROM counts').fetchone()[0]==db.execute('SELECT count(*) FROM asin_stats').fetchone()[0],f'ASIN counts and scores only matched {diff}')
            with db:
                db.executemany('INSERT INTO metadata VALUES(?,?)',[('users',str(row[0])),('valid_users',str(row[1])),('verified',str(diff))])
        finish('complete',f'50 partitions checked, {resumed} reused, {matches} duplicates, 253059 ASINs')
    except BaseException as exc:
        db.rollback()
        finish('failed',str(exc)[:300])
        raise

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,default=DEFAULT)
    p.add_argument('--pause-after',type=int)
    args=p.parse_args()
    build(args.out,args.pause_after)
