"""Extract portable fields from the signed-offline-bundle manifests. No network."""
from pathlib import Path
import ast, hashlib, json, gzip, csv, re, unicodedata, sqlite3, sys
from collections import Counter

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
PACK=ROOT/'数据仓库小组数据包'/'MoviesDW_Full'
OUT=PACK.parent/'MoviesDW_HW1'/'film_layer'
DB=OUT/'films.sqlite'
FULL='products/products_with_candidates.jsonl.gz'
COUNTS='audit/asin_counts.csv'
TASK3=ROOT/'task3/task3_filter.py'
TASK4=ROOT/'task4/task4_match.py'

def original(path,names):
    nodes=[node for node in ast.parse(path.read_text(encoding='utf-8-sig')).body
           if isinstance(node,ast.FunctionDef) and node.name in names]
    if len(nodes)!=len(names): raise RuntimeError('Source version mismatch')
    # Do not load the inactive task2 dependency, or start either legacy pipeline.
    exec(compile(ast.Module(nodes,type_ignores=[]),str(path),'exec'),globals())
original(TASK3,['decide','ratio','dumps'])
original(TASK4,['normalize_title','sha'])
def verify(ok,msg):
    if not ok:
        raise ValueError(msg)
def stage():
    files=json.loads((PACK/'manifest.json').read_bytes())['files']
    keys={}
    for name in (FULL,COUNTS):
        digest=sha(PACK/name)
        verify(files[name]['sha256']==digest and files[name]['bytes']==(PACK/name).stat().st_size,name)
        keys[name]=digest
    keys['stage.py']=sha(Path(__file__))
    temp=HERE/('source_'+hashlib.sha256(dumps(keys).encode()).hexdigest()[:16]+'.sqlite')
    con=sqlite3.connect(temp)
    if con.execute("SELECT name FROM sqlite_master WHERE name='done'").fetchone():
        if con.execute('select status from done').fetchone()==('ok',):
            con.close()
            return temp
    con.execute('pragma journal_mode=memory')
    con.execute('pragma synchronous=off')
    con.execute('pragma cache_size=-64000')
    con.executescript("""drop table if exists candidates; drop table if exists done;
        CREATE TABLE candidates(asin TEXT PRIMARY KEY, status TEXT NOT NULL, title TEXT, line INT, sha TEXT,
          url TEXT,fetched_at TEXT,source_round TEXT,fields TEXT,review_count INTEGER,valid_count INTEGER,reason TEXT);
    """)
    with (PACK/COUNTS).open(encoding='utf-8-sig',newline='') as f:
        stats={x['asin']:(int(x['review_count']),int(x['valid_count']),int(x['has_product_details'])) for x in csv.DictReader(f)}
    verify(len(stats)==253059,'Inventory differs from expected ASIN count')
    statuses=Counter()
    with gzip.open(PACK/FULL,'rb') as inp:
        for line,raw in enumerate(inp,1):
            x=json.loads(raw)
            a=x['asin']
            ok=x['status']=='success'
            count,valid,expected=stats.pop(a)
            verify(expected==int(ok) and re.fullmatch('[A-Z0-9]{10}',a),a)
            statuses[x['status']]+=1
            fields={}
            if ok:
                verify(x['details_asin']==a and set(x['observed_asins'])=={a} and
                        x['content_sha256']==x['details_sha256'] and x['http_status']==200 and
                        x['title'].strip() and x['source_snapshot'],a)
                for k,items in x['field_candidates'].items():
                    values=[str(v.get('raw_name') or v.get('raw_value') or '').strip() for v in items]
                    fields[k]=list(dict.fromkeys(s for s in values if s))
            con.execute('insert into candidates values (?,?,?,?,?,?,?,?,?,?,?,?)',
                (a,x['status'],x['title'] if ok else None,line,x['content_sha256'],
                x['final_url'],x['fetched_at'],x['source_round'],dumps(fields),count,valid,x['reason']))
            if line%50000==0:print('Verified',line,flush=True)
    verify(not stats and statuses['success']==212673,'Source count mismatch')
    con.execute('create table done(status text)')
    con.execute("insert into done values('ok')")
    con.commit()
    con.close()
    print('Verified full source and inventory.',dict(statuses),flush=True)
    return temp
if __name__=='__main__':
    print(stage().name)
