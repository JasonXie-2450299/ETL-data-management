"""Transactional import with per-shard checksums. Repeating the same input skips committed chunks."""
import sys,csv,gzip,hashlib,json,time,datetime as dt,itertools,argparse
from pathlib import Path
from db import ROOT,VERSION,VERSIONS,database,value,statements
sys.path.insert(0,str(ROOT/'tools'))
from release import verify
MAP={'movies':'dim_movie','product_edition':'dim_edition','identity':'dim_person','movie_genre':'movie_genre',
    'work_credit':'work_credit','product_page':'product_page','audit':'scope_audit','harry_potter':'hp_work',
    'harry_potter_evidence':'hp_evidence'}
def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
    return h.hexdigest()
def read_csv(path):
    with path.open('r',encoding='utf-8-sig',newline='') as f:
        src=csv.reader(f)
        header=next(src)
        for row in src:
            if len(row)!=len(header):raise ValueError((path.name,len(row),len(header)))
            yield tuple(None if x=='' else x for x in row)
def days():
    day=dt.date(1997,1,1)
    while day<=dt.date(2012,12,31):
        yield (int(day.strftime('%Y%m%d')),str(day),day.year,day.month,(day.month-1)//3+1,day.isoweekday())
        day+=dt.timedelta(days=1)
def reviews(db,part):
    total=0
    with gzip.open(part,'rb') as f:
        while True:
            facts=[];text=[]
            for raw in itertools.islice(f,5000):
                x=json.loads(raw);n=x['record_number']
                day=int(x['review_time_utc'][:10].replace('-',''))
                facts.append((n,x['logical_review_id'],x['source_review_id'],x['work_id'],x['asin'],x['user_id'],x['profile_name'],
                              x['helpfulness'],x['helpful_votes'],x['total_votes'],x['helpfulness_ratio'],x['score'],x['time_unix'],
                              x['review_time_utc'],day,x['source_part'],x['source_line']))
                text.append((n,x['summary'],x['text']))
            if not facts:break
            db.copy('fact_review',facts);db.copy('review_text',text)
            total+=len(facts)
    return total
def exists(db,name):
    if db.engine=='sqlite':return int(value(db,"select count(*) from sqlite_master where type='table' and name=?",(name,)))>0
    return int(value(db,"select count(*) from information_schema.tables where table_schema=? and table_name=?",(db.schema,name)))>0
def preflight(edition):
    """Fail before opening a writable database. Pin the manifest outside the input package."""
    if edition not in VERSIONS:
        raise ValueError('Unknown edition')
    release=ROOT/'release'/edition
    pins=json.loads((ROOT/'deliverables/release_verification.json').read_bytes())
    matches=[p for p in pins['packages'] if p['edition']==edition]
    expected=VERSION if edition=='sample' else VERSIONS[edition]
    if (len(matches)!=1 or matches[0].get('version',pins['version'])!=expected
            or not matches[0].get('manifest_sha256')):
        raise ValueError('Missing or invalid frozen release record for '+edition)
    manifest=verify(release,edition=edition,manifest_sha256=matches[0]['manifest_sha256'])
    if manifest['version']!=expected:
        raise ValueError('Unsupported warehouse version')
    declared=manifest['files']
    parts=sorted(name for name in declared if name.startswith('reviews/part-') and name.endswith('.jsonl.gz'))
    names=[k+'.csv' for k in MAP]+parts
    if len(parts)!=(1 if edition=='sample' else 10) or not set(names)<=declared.keys():
        raise ValueError('Incomplete warehouse inputs')
    # Preserve the original fingerprint format so existing checkpoints are reusable.
    hashes={Path(name).name:declared[name]['sha256'] for name in names}
    hashes['schema']=digest(ROOT/'sql/01_schema.sql')
    return release,[release/name for name in parts],hashes

def load(db,edition,stop_after=None):
    return _load_verified(db,edition,stop_after,preflight(edition))

def _load_verified(db,edition,stop_after,inputs):
    release,parts,hashes=inputs
    version=VERSIONS[edition]
    log=ROOT/'results'/db.engine/edition/'load.jsonl'
    log.parent.mkdir(parents=True,exist_ok=True)
    def event(**data):
        row=json.dumps(dict(time=now(),**data),ensure_ascii=False)
        with log.open('a',encoding='utf8') as f:f.write(row+'\n')
        print(row,flush=True)
    t=time.monotonic()
    source_hash=hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()
    event(status='start',version=version,source_hash=source_hash)
    checkpoint='dimensions'
    try:
        if not exists(db,'dw_release'):
            db.sql('BEGIN')
            statements(db,'01_schema.sql')
            db.sql("insert into dw_release values (?,?,?,'loading')",(version,source_hash,now()))
            db.copy('dim_day',days())
            for name,table in MAP.items():
                path=release/(name+'.csv')
                if table=='movie_genre':db.copy('dim_genre',[(v,) for v in sorted(set(r[1] for r in read_csv(path)))])
                db.copy(table,read_csv(path))
            db.sql('COMMIT')
            event(status='dimensions_committed')
        info=db.sql('select * from dw_release')
        if len(info)!=1 or info[0]['version_id']!=version or info[0]['source_hash']!=source_hash:
            raise ValueError('Source or schema changed. Keep the existing release and use a new schema.')
        loaded={r['part_name']:r['source_hash'] for r in db.sql('select * from load_progress')}
        for i,part in enumerate(parts,1):
            checkpoint=part.name
            if part.name in loaded:
                if loaded[part.name]!=hashes[part.name]:raise ValueError(part.name)
                event(status='reuse',part=part.name);continue
            db.sql('BEGIN')
            rows=reviews(db,part)
            db.sql('insert into load_progress values(?,?,?,?)',(part.name,hashes[part.name],rows,now()))
            db.sql('COMMIT')
            event(status='committed',part=part.name,rows=rows,elapsed_s=round(time.monotonic()-t,2))
            if stop_after==i:
                event(status='intentional_pause');return
        total=int(value(db,'select count(*) from fact_review'))
        if total!=int(value(db,'select sum(review_count) from dim_movie')) or total!=int(value(db,'select count(*) from review_text')):
            raise ValueError('Fact count mismatch')
        if info[0]['stage']=='loading':
            db.sql("update dw_release set stage='baseline'")
            for table in ['dim_movie','dim_edition','fact_review','dim_person','work_credit','movie_genre','dim_day']:db.sql('ANALYZE '+table)
        event(status='complete',reviews=total,elapsed_s=round(time.monotonic()-t,2))
    except BaseException as exc:
        try:db.sql('ROLLBACK')
        except Exception:pass
        event(status='failed',checkpoint=checkpoint,error=str(exc)[:450])
        raise
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--engine',choices=['sqlite','opengauss'],default='opengauss')
    p.add_argument('--edition',choices=VERSIONS,default='v1')
    p.add_argument('--pause-after',type=int)
    args=p.parse_args()
    inputs=preflight(args.edition)
    db=database(args.engine,args.edition,True)
    try:_load_verified(db,args.edition,args.pause_after,inputs)
    finally:db.close()

