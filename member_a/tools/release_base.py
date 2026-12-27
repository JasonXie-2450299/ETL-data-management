"""Release frozen ETL tables and project them into the shared works and identities."""
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,timezone
import csv,gzip,hashlib,json,sqlite3,shutil,os
ROOT=Path(__file__).resolve().parents[2]
GROUP=Path(os.environ.get('MOVIESDW_GROUP', ROOT/'数据仓库小组数据包')).resolve()
FULL=GROUP/'MoviesDW_Full'
OLD=GROUP/'MoviesDW_HW1'
SRC=OLD/'warehouse_ready'
HOME=ROOT/'member_a'/'release'
V1=HOME/'v1'
SAMPLE=HOME/'sample'
VERSION='movies-v1'
HP=['imdb:tt'+x for x in ('0241527','0295297','0304141','0330373','0373889','0417741','0926084','1201607')]
SOURCE_DB={'main':OLD/'integration/warehouse.sqlite','f':OLD/'film_layer/films.sqlite','p':OLD/'people_layer/people.sqlite','r':OLD/'review_layer/reviews.sqlite'}
def require(x,err):
    if not x:raise RuntimeError(str(err))
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(2**20),b''):h.update(chunk)
    return h.hexdigest()
def json_data(p):return json.loads(p.read_bytes())
def canonical(r):return json.dumps(r,ensure_ascii=False,separators=(',',':'),sort_keys=True)
def write_json(p,data):
    t=p.with_suffix(p.suffix+'.pending')
    t.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    t.replace(p)
def now():return datetime.now(timezone.utc).isoformat()
def connect():
    def uri(key):
        p=SOURCE_DB[key].resolve()
        require(p.is_file() and not any(x.exists() and x.stat().st_size for x in [p.with_suffix('.sqlite-wal'),p.with_suffix('.sqlite-journal')]),'Stop concurrent writers to '+p.name)
        return p.as_uri()+'?mode=ro&immutable=1'
    db=sqlite3.connect(uri('main'),uri=True)
    db.row_factory=sqlite3.Row
    for k in ['f','p','r']:db.execute('attach database ? as '+k,(uri(k),))
    db.execute('pragma query_only=on')
    # Read-only mappings avoid repeated small file reads while checking foreign keys.
    for k in SOURCE_DB:db.execute(f'pragma {k}.mmap_size=1500000000')
    return db
def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        yield from csv.DictReader(f)
def write_csv(path,columns,records):
    t=path.with_suffix(path.suffix+'.pending')
    with t.open('w',encoding='utf8',newline='') as f:
        out=csv.writer(f)
        out.writerow(columns)
        for row in records:
            out.writerow([row[k] for k in columns] if isinstance(row,dict) else row)
    t.replace(path)
def identity_table():
    source={r['person_id']:r for r in rows(V1/'person.csv')}
    directors=defaultdict(set)
    for r in rows(V1/'director_evidence.csv'):
        directors['imdb:'+r['nconst']].add((int(r['name_line']),r['name']))
    identity={}
    for r in rows(V1/'identity_map.csv'):
        k=r['identity_key']
        p=source[r['person_id']]
        if k.startswith('imdb:'):
            require(k=='imdb:'+p['external_director_id'] and len(directors[k])==1,k)
            value=(next(iter(directors[k]))[1],'imdb_director')
        else:
            require(k==p['person_id'],k)
            value=(p['canonical_name'],p['status'])
        require(k not in identity or identity[k]==value,k)
        identity[k]=value
    require(len(identity)==43863 and all(v[0] for v in identity.values()),'identity count or name')
    write_csv(V1/'identity.csv',['identity_key','canonical_name','status'],[(k,*v) for k,v in sorted(identity.items())])
def sample_dimensions():
    people={r['person_id'] for r in rows(V1/'movie_person.csv') if r['work_id'] in HP}
    identities={r['identity_key'] for r in rows(V1/'work_credit.csv') if r['work_id'] in HP}
    local={r['movie_id'] for r in rows(V1/'work_mapping.csv') if r['work_id'] in HP}
    for path in V1.glob('*.csv'):
        if path.name not in set(json_data(SRC/'SHA256SUMS.json'))|{'identity.csv'}:continue
        with path.open(encoding='utf8',newline='') as f:
            header=next(csv.reader(f))
        def picked(row):
            if 'work_id' in row:return row['work_id'] in HP
            if 'movie_id' in row:return row['movie_id'] in local
            if 'person_id' in row:return row['person_id'] in people
            if 'identity_key' in row:return row['identity_key'] in identities
            raise RuntimeError(path)
        write_csv(SAMPLE/path.name,header,(r for r in rows(path) if picked(r)))
def run():
    for folder in (V1,SAMPLE):(folder/'reviews').mkdir(parents=True,exist_ok=True)
    m=json_data(SRC/'SHA256SUMS.json')
    for rel in sorted(m,key=lambda rel:rel.startswith('reviews/')):
        if not (rel.endswith('.csv') or rel.endswith('.jsonl.gz') or rel=='imdb_manifest.json'):continue
        dest=V1/rel
        if not (dest.is_file() and digest(dest)==m[rel]):
            require(not dest.exists(),'Source changed or local edits detected. Prepare a new release prefix: '+str(dest))
            tmp=dest.with_suffix(dest.suffix+'.pending')
            shutil.copyfile(SRC/rel,tmp)
            require(digest(tmp)==m[rel],rel)
            tmp.replace(dest)
    shutil.copyfile(V1/'imdb_manifest.json',SAMPLE/'imdb_manifest.json')
    identity_table()
    sample_dimensions()
    print('v1 dimensions, original review shards, and sample dimensions ready',flush=True)
if __name__=='__main__':run()
