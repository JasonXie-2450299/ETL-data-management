"""Read-only v1 publisher. Python >=3.11. Run --verify on a recipient machine."""
import argparse,sys,os
from release_base import *
import release_audit,release_base,release_reviews
RULES={
    'scope':'IMDb movie, ETL single + matched, release_year <= earliest valid review UTC year + 1 when known.',
    'date':'IMDb startYear with year precision only. Never replace a film date by a product date or a review.',
    'identity':'Prefer sole supported IMDb nconst and name. Otherwise retain original person_id and source display name.',
    'review':'One retained logical_review_id, same-ASIN verified eight-field equality only; no cross-ASIN removal.',
    'audit':'One row per ASIN; TV includes series and candidate tv* conflicts. Other includes candidate video conflicts.',
    'potter':'Eight fixed work ids, joined by ASIN. Snapshot paths indicate historical references only.',
    'sample':'Eight works and their complete reviews. Sample audit contains the 106 title candidates only.',
    'roles':'actor and director only. No confirmed lead labels or shared sentiment labels in source.',
}
def unique(records,key):
    result={}
    for row in records:
        k=row[key]
        require(k and k not in result,('duplicate/empty key',key,k))
        result[k]=row
    return result
def coverage(path, *, with_dates=False):
    r=lambda k:rows(path/(k+'.csv'))
    works=unique(r('movies'),'work_id')
    ed=unique(r('product_edition'),'asin')
    page=unique(r('product_page'),'asin')
    require(page.keys()==ed.keys(), 'edition and page inventories differ')
    require(len(set(e['edition_id'] for e in ed.values()))==len(ed),'duplicate editions')
    wm=unique(r('work_mapping'),'movie_id')
    require(all(w['work_id'] in works and 'imdb:'+w['imdb_id']==w['work_id'] for w in wm.values()),'film references')
    for a,e in ed.items():
        require(e['work_id']==wm[e['movie_id']]['work_id']==page[a]['work_id'],a)
        require(e['source_sha256']==page[a]['content_sha256'] and e['source_line']==page[a]['source_line'],a)
        require(e['url']==page[a]['final_url'] and page[a]['status']=='success' and page[a]['http_status']=='200',a)
        require(len(a)==10 and a.isalnum() and page[a]['source_snapshot'],a)
    items=Counter(e['work_id'] for e in ed.values())
    for w,film in works.items():
        require(film['release_year'].isdigit(),w)
        if with_dates and film['release_date']:
            from datetime import date
            require(film['precision']=='day' and date.fromisoformat(film['release_date']).isoformat()==film['release_date'] and film['release_type'],w)
        else:
            require(film['precision']=='year' and not film['release_date'],w)
        require(items[w]==int(film['product_count']),w)
    people=unique(r('person'),'person_id')
    im=unique(r('identity_map'),'person_id')
    identity=unique(r('identity'),'identity_key')
    require(people.keys()==im.keys() and {x['identity_key'] for x in im.values()}==identity.keys(),'identity projection')
    roles=Counter()
    projected=set()
    for x in r('movie_person'):
        w=x['work_id'];p=x['person_id']
        require(w in works and p in people,(w,p))
        projected.add((w,im[p]['identity_key'],x['role']))
    triples=set()
    for x in r('work_credit'):
        triple=x['work_id'],x['identity_key'],x['role']
        require(triple not in triples and triple in projected,triple)
        triples.add(triple);roles[x['role']]+=1
    require(projected==triples,'unrepresented credit')
    for kind in ('credit_evidence','person_alias','director_evidence'):
        for x in r(kind):
            a=x.get('asin',x.get('source_asin'));w=ed[a]['work_id']
            require(x['person_id'] in people and x.get('work_id',w)==w,(a,kind))
            require(x.get('movie_id',ed[a]['movie_id'])==ed[a]['movie_id'],a)
    genres=set()
    for x in r('movie_genre'):
        t=x['work_id'],x['genre']
        require(t[0] in works and t[1] and t not in genres,t)
        genres.add(t)
    hp=unique(r('harry_potter'),'work_id')
    hp_source=unique(r('harry_potter_evidence'),'asin')
    require(set(hp)==set(HP) and len(hp_source)==106,'potter list')
    require({a for a,e in ed.items() if e['work_id'] in HP}=={a for a,e in hp_source.items() if e['work_id'] in HP},'potter coverage')
    for row in hp_source.values():json.loads(row['match_evidence'])
    records=json_data(path/'review_checks.json')
    require(sum(int(w['review_count']) for w in works.values())==records['review_rows'],'review totals')
    if path==SAMPLE:
        n=0
        for part in (path/'reviews').glob('*.gz'):
            with gzip.open(part) as f:
                for o in map(json.loads,f):
                    require(o['work_id']==ed[o['asin']]['work_id'] and o['edition_id']==ed[o['asin']]['edition_id'],o['record_number'])
                    n+=1
        require(n==records['review_rows'],'bad sample reviews')
    return dict(works=len(works),products=len(ed),editions=len(ed),pages=len(page),people=len(people),
        identity_keys=len(identity),work_credits=len(triples),role_rows=roles,genre_links=len(genres),
        films_with_director=len({w for w,p,t in triples if t=='director'}),films_with_actor=len({w for w,p,t in triples if t=='actor'}),
        films_with_genre=len({w for w,g in genres}),films_with_year=len(works),films_with_release_date=sum(bool(x['release_date']) for x in works.values()),
        snapshot_refs=len(page),verified_snapshots=sum(int(x['snapshot_verified']) for x in page.values()),
        editions_with_field={k:sum(bool(e[k]) for e in ed.values()) for k in ['format','language','subtitles','region_code','cut','publisher','product_release_date']},
        audit=list(r('audit')),potter_candidates=len(hp_source),potter_pages=sum(int(t['page_count']) for t in hp.values()),
        reviews=records,foreign_key_checks='passed')
def source_checks():
    c=connect()
    result={}
    def query(q):return c.execute(q).fetchone()[0]
    result['sqlite_integrity']={}
    for alias in SOURCE_DB:
        print('Source checks',alias,flush=True)
        result['sqlite_integrity'][alias]=query('pragma '+alias+'.quick_check')
        require(result['sqlite_integrity'][alias]=='ok',alias)
        require(c.execute('pragma '+alias+'.foreign_key_check').fetchone() is None,alias)
        print('Database constraints passed',alias,flush=True)
    result['review_base']=query('select count(*) from r.review_base')
    result['product_count']=query('select count(*) from f.product')
    result['person_count']=query('select count(*) from p.person')
    result['warehouse_works']=query('select count(*) from main.movie')
    result['states']=dict(c.execute('select status,count(*) from main.page group by status'))
    result['postscreens']=dict(c.execute("select match_status,count(*) from main.movie group by match_status"))
    result['episode_counts']=dict(c.execute("select m.match_reason,count(*) from main.mapping x join main.movie m using(movie_id) where m.match_status='type_conflict' group by m.match_reason"))
    result['initial_categories']=dict(c.execute('select category,count(*) from f.product group by category'))
    result['confirmed_local']=query("select count(*) from main.movie where match_status='matched' and (earliest_review_time is null or release_year<=cast(substr(earliest_review_time,1,4) as int)+1)")
    result['source_reviews_with_asin']=query('select sum(review_count) from r.asin_stats')
    require(result['source_reviews_with_asin']==7911684 and result['confirmed_local']==17256,'ETL baseline changed')
    approved={(r[0],'imdb:'+r[1]) for r in c.execute("select movie_id,imdb_id from main.movie where match_status='matched' and (earliest_review_time is null or release_year<=cast(substr(earliest_review_time,1,4) as int)+1)")}
    require(approved=={(r['movie_id'],r['work_id']) for r in rows(V1/'work_mapping.csv')},'strict join changed')
    people={r['person_id']:r['canonical_name'] for r in rows(V1/'person.csv')}
    for k,name in c.execute('select person_id,canonical_name from p.person'):
        if k in people: require(people.pop(k)==name,k)
    require(not people,'Missing published identities')
    c.close()
    return result
def file_info(path,base,qa):
    rel=path.relative_to(base).as_posix()
    columns=None
    if rel.endswith('.jsonl.gz'):
        n=qa['reviews']['by_part'][path.name]
        with gzip.open(path) as f:columns=list(json.loads(next(f)))
    elif rel.endswith('.csv') or rel.endswith('.csv.gz'):
        with (gzip.open if rel.endswith('.gz') else open)(path,'rt',encoding='utf-8-sig',newline='') as f:
            reader=csv.reader(f)
            columns=next(reader)
            n=sum(1 for x in reader)
    elif rel.endswith('.json'):
        n=1
        json_data(path)
    else: raise ValueError('Unexpected file '+rel)
    return dict(rows=n,bytes=path.stat().st_size,sha256=digest(path),columns=columns)
def verify(path, *, edition=None, manifest_sha256=None):
    """Verify the exact file inventory and column order, optionally pinned by the loader."""
    raw=(path/'manifest.json').read_bytes()
    m=json.loads(raw)
    require(m['version']==({'v2':'movies-v2','v3':'movies-v3'}.get(m['dataset'],VERSION)),'Incorrect version')
    require(m['dataset'] in ('sample','v1','v2','v3') and (edition is None or m['dataset']==edition),
            'Incorrect release dataset')
    if manifest_sha256 is not None:
        require(hashlib.sha256(raw).hexdigest()==manifest_sha256,'Not the frozen manifest for '+m['dataset'])
    declared=set(m['files'])|{'manifest.csv','manifest.json','SHA256SUMS'}
    actual={p.relative_to(path).as_posix() for p in path.rglob('*') if p.is_file()}
    require(actual==declared,('Missing or untracked file',actual^declared))
    tab=unique(rows(path/'manifest.csv'),'path')
    require(tab.keys()==m['files'].keys(),'CSV and JSON manifests differ')
    for rel,details in m['files'].items():
        require(all(str(details[k])==tab[rel][k] for k in ('bytes','sha256','rows')),rel)
        require(all(m[k]==tab[rel][k] for k in ('version','dataset','exported_at')),rel)
        target=(path/rel).resolve()
        require(path.resolve() in target.parents and target.is_file(),rel)
        if rel.endswith(('.csv','.csv.gz','.jsonl.gz')):
            with (gzip.open if rel.endswith('.gz') else open)(target,'rt',encoding='utf-8-sig',newline='') as f:
                columns=list(json.loads(next(f))) if rel.endswith('.jsonl.gz') else next(csv.reader(f),None)
            require(columns and columns==details['columns'],'Incorrect columns or order: '+rel)
        require(target.stat().st_size==details['bytes'] and digest(target)==details['sha256'],
                'File size or SHA-256 mismatch: '+rel)
    seen=set()
    for s in (path/'SHA256SUMS').read_text(encoding='utf8').splitlines():
        checksum,rel=s.split('  ',1)
        require(rel not in seen,rel)
        seen.add(rel)
        require(rel in m['files'] or rel in ['manifest.csv','manifest.json'],rel)
        require(checksum==(m['files'][rel]['sha256'] if rel in m['files'] else digest(path/rel)),rel)
    require(seen==declared-{'SHA256SUMS'},'Incomplete SHA256SUMS')
    print('Verified',m['version'],m['dataset'],len(m['files']),'data files',flush=True)
    return m
def publish(stage):
    if stage=='build':
        release_base.run()
        release_reviews.run()
        release_audit.run()
    qa0=source_checks()
    print('Four read-only database checks passed.',flush=True)
    inputs={}
    for p in [*SOURCE_DB.values(),SRC/'SHA256SUMS.json',FULL/'manifest.json']:
        inputs[p.relative_to(GROUP).as_posix()]=dict(bytes=p.stat().st_size,sha256=digest(p))
    for base in (SAMPLE,V1):
        quality=coverage(base)
        print('Relational scope',base.name,quality['works'],quality['products'],quality['reviews']['review_rows'],flush=True)
        files={}
        for path in sorted(base.rglob('*')):
            if not path.is_file() or path.name in ('manifest.csv','manifest.json','SHA256SUMS'):continue
            rel=path.relative_to(base).as_posix()
            files[rel]=file_info(path,base,quality)
        if base==V1:
            for name,d in files.items():
                origin=json_data(SRC/'SHA256SUMS.json').get(name)
                if origin:require(d['sha256']==origin,name)
        manifest=dict(version=VERSION,dataset=base.name,exported_at=now(),encoding='UTF-8',timezone='UTC',
                 potter_work_ids=HP,quality=quality,files=files,sources=inputs,source_checks=qa0,rules=RULES)
        manifest_file=base/'manifest.json'
        if manifest_file.exists():
            old=json_data(manifest_file)
            if old['files']==files:manifest['exported_at']=old['exported_at']
        write_json(manifest_file,manifest)
        write_csv(base/'manifest.csv',['version','dataset','exported_at','path','rows','bytes','sha256'],[(VERSION,base.name,manifest['exported_at'],k,r['rows'],r['bytes'],r['sha256']) for k,r in files.items()])
        checks={p:d['sha256'] for p,d in files.items()}
        checks.update({p:digest(base/p) for p in ['manifest.csv','manifest.json']})
        (base/'SHA256SUMS').write_text(''.join(x+'  '+k+'\n' for k,x in sorted(checks.items())),encoding='utf8')
        verify(base)
if __name__=='__main__':
    p=argparse.ArgumentParser(description='Export, audit or verify movies-v1.')
    x=p.add_mutually_exclusive_group()
    x.add_argument('--verify',type=Path,help='Read-only checksum check of v3, v2, v1 or sample')
    x.add_argument('--seal',action='store_true',help='Use only after running the three generator modules separately.')
    args=p.parse_args()
    if args.verify: verify(args.verify)
    else:publish('seal' if args.seal else 'build')

