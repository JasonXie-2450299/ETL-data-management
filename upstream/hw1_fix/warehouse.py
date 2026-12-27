"""Rebuild the offline field catalogue and per-work projection over the verified product cohorts."""
from index_titles import *
import sys,csv,os
from datetime import datetime,timezone
from collections import Counter
for d in ('task6','task7','task9'):
    sys.path.insert(0,str(ROOT.parent/d))
import task6_release as t6,task7_conflicts as t7,task9_lineage as t9
DEST=OUT/'integration'
MAIN=DEST/'warehouse.sqlite'
VERSION='movie-fields-1.2'
def meta():
    return {name:json.loads((BASE/(name+'.json')).read_bytes()) for name in ('title.basics','title.crew','name.basics')}
def getlist(s):return json.loads(s) if s else []
DDL="""
PRAGMA foreign_keys=ON;
CREATE TABLE etl_run(run_id text primary key,version,started_at,completed_at,status,inputs_json);
CREATE TABLE movie(movie_id text primary key,title text,normalized_title text,source_asin text,local_products int,
 imdb_id text,original_title text,release_year integer,release_date text,precision text,region text,
 release_type text,release_status text,match_status text,match_reason text,earliest_review_time text,
 earliest_record_number int,inferred_release_bound text,confidence text,missing_reason text,
 check(release_date is null),check(release_year is null or precision='year'));
CREATE TABLE page(asin text primary key,source_row int,record_sha256 text,url text,fetched_at text,raw_title text,
 category text,status text,classification_rule text,edition_id text);
CREATE TABLE mapping(asin text references page(asin),movie_id text references movie(movie_id),relation_type text,evidence text,
 primary key(asin,movie_id));
CREATE TABLE title_candidate(movie_id text references movie(movie_id),imdb_id text,imdb_type text,raw_title text,
 original_title text,start_year integer,runtime int,genres_json text,source_row int,crew_row int,
 evidence text,status text,reason text,primary key(movie_id,imdb_id));
CREATE TABLE director_evidence(movie_id text,imdb_id text,nconst text,name text,name_line int,source_asin text,
 primary key(movie_id,imdb_id,nconst,source_asin),foreign key(movie_id,imdb_id) references title_candidate);
CREATE TABLE field_assertion(assertion_id integer primary key,movie_id text not null references movie(movie_id),
 field text,raw_value text,normalized_value text,source_record_id text,locator text,rule_version text,
 status text,reason text,run_id text references etl_run);
CREATE TABLE genre(movie_id text references movie(movie_id),genre text,primary key(movie_id,genre));
CREATE TABLE genre_vocab(raw_key text primary key,genre text,rule text);
CREATE TABLE source_file(filename text primary key,source_url text,sha256 text,fetched_at text,metadata text);
CREATE INDEX candidates_by_imdb ON title_candidate(imdb_id);
CREATE INDEX mappings_by_movie ON mapping(movie_id);
CREATE INDEX movie_imdb ON movie(imdb_id);
CREATE VIEW field_selection AS SELECT movie_id,field,normalized_value,group_concat(assertion_id) selected_assertion_ids,
 group_concat(distinct reason) reason FROM field_assertion WHERE status='selected' group by movie_id,field,normalized_value;
CREATE VIEW lineage AS SELECT a.*,p.url,p.fetched_at,p.record_sha256,p.source_row,r.completed_at
 FROM field_assertion a left join page p on p.asin=a.source_record_id join etl_run r using(run_id);
CREATE VIEW lineage_edge AS SELECT source_record_id parent_id,'assertion:'||assertion_id child_id,'extract_normalize' operation,
 rule_version,run_id FROM field_assertion UNION ALL SELECT 'assertion:'||assertion_id,'movie:'||movie_id||':'||field,
 'select',rule_version,run_id FROM field_assertion WHERE status='selected';
CREATE VIEW quality_issue AS SELECT movie_id,release_status issue,missing_reason explanation FROM movie WHERE release_year IS NULL
 UNION ALL SELECT movie_id,'repeated_external_id',imdb_id FROM movie WHERE imdb_id IN
 (SELECT imdb_id FROM movie WHERE imdb_id IS NOT NULL GROUP BY imdb_id HAVING COUNT(*)>1);
"""
VOCAB={key(g):g for g in 'Action|Adventure|Animation|Biography|Comedy|Crime|Documentary|Drama|Family|Fantasy|Film-Noir|History|Horror|Music|Musical|Mystery|Romance|Sci-Fi|Sport|Thriller|War|Western'.split('|')}
VOCAB.update({'science fiction':'Sci-Fi','musicals':'Musical','westerns':'Western','sports':'Sport','military war':'War','animated':'Animation',
              'thrillers':'Thriller','kids family':'Family','children s':'Family','sci fi':'Sci-Fi','film noir':'Film-Noir','horror films':'Horror'})
def as_candidates():
    index=defaultdict(list)
    with gzip.open(INDEX,'rb') as f:
        for x in map(json.loads,f):
            for k in x['keys']: index[k].append(x)
    return index
def choose(rows,index):
    titles={key(p['clean_title']) for p in rows}
    dirs={name for p in rows for name in getlist(p['director_keys'])}
    yrs={int(y) for p in rows for y in getlist(p['title_year_hints'])}
    runtime={p['runtime_minutes'] for p in rows if p['runtime_minutes']}
    candidates={c['id']:c for k in sorted(titles) for c in index.get(k,[])}
    allc=[]
    for i,c in sorted(candidates.items()):
        direct={nm:name for nm,name in c['dirs'].items() if key(name) in dirs}
        corroborated=[(p['asin'],nm,name) for nm,name in direct.items() for p in rows
            if key(name) in getlist(p['director_keys']) and key(p['clean_title']) in c['keys']]
        delta=min((abs(v-c['minutes']) for v in runtime),default=None) if c['minutes'] else None
        reason='matching_title_director_and_runtime_or_year'
        if not corroborated: reason='no_exact_director_for_title'
        elif not c['year']:reason='unknown_start_year'
        elif yrs and yrs!={c['year']}:reason='year_disagreement'
        elif delta is not None and delta>max(10,c['minutes']*0.12):reason='runtime_disagreement'
        elif not (yrs=={c['year']} or delta is not None and delta<=max(5,c['minutes']*.06)):reason='need_year_or_close_runtime'
        evidence=dict(directors=corroborated,year_hints=sorted(yrs),minutes=sorted(runtime),delta=delta)
        allc.append((c,evidence,reason))
    best=[c for c,e,r in allc if r.startswith('matching_')]
    if not best:return None,'missing' if not allc else 'pending','no_supported_film_candidate',allc
    if len(best)>1:return None,'conflict','several_supported_records',allc
    if best[0]['type']!='movie':return None,'type_conflict','supported_'+best[0]['type'],allc
    return best[0],'matched','unique_title_director_runtime_or_year',allc
def times():
    if os.environ.get("MOVIESDW_ARCHIVE") != "1":
        reviews=ro(REV)
        try:
            expected=json.loads((FULL/'audit/review_source.json').read_bytes())['source_sha256']
            assert reviews.execute("select value from metadata where key='source_sha256'").fetchone()[0]==expected
            rows=reviews.execute("""SELECT asin, review_time_unix, record_number FROM (
                SELECT asin, review_time_unix, record_number,
                row_number() OVER (PARTITION BY asin ORDER BY review_time_unix, record_number) AS rn
                FROM review_base WHERE quarantined=0 AND review_time_unix IS NOT NULL
            ) WHERE rn=1""")
            for asin,ts,n in rows:
                yield asin,(ts,n)
        finally:
            reviews.close()
        return
    path=ROOT.parent/'task6/output/scan_09b99bcf8a339644348250f6c95c92ce/review_times.sqlite'
    stats=json.loads((path.parent/'scan_report.json').read_bytes())
    for name,file in [('manifest','manifest.json'),('products','products.jsonl.gz'),('index','index.sqlite')]:
        assert stats['inputs'][name]==sha(ROOT.parent/'task1'/file)
    t=ro(path)
    existing=json.loads((FULL/'audit/review_source.json').read_bytes())['source_sha256']
    for r in t.execute("select asin,earliest_unix,witness_json from product_time where kind='valid' and earliest_unix is not null"):
        witness=json.loads(r[2])
        assert witness['source_review_id'].startswith(existing+':') and int(witness['raw_time'])==r[1]
        yield r[0],(r[1],witness['record_number'])
    t.close()
def build():
    DEST.mkdir(exist_ok=True,parents=True)
    base=ro(FILM)
    started=t9.utc()
    inputs={'imdb':meta(),'films':sha(FILM),'manifest':sha(FULL/'manifest.json'),'code':sha(Path(__file__)),
            'rules':[t6.VERSION,t7.VERSION,t9.VERSION],'candidates':sha(INDEX)}
    run=t6.uid('run',js(inputs))
    temp=ROOT/('warehouse_'+run+'.building')
    if temp.exists():
        raise FileExistsError(temp)
    db=sqlite3.connect(temp)
    db.execute('pragma cache_size=-100000')
    db.executescript(DDL)
    db.execute('insert into etl_run values(?,?,?,null,?,?)',(run,VERSION,started,'building',js(inputs)))
    for k,v in inputs['imdb'].items():
        db.execute('insert into source_file values(?,?,?,?,?)',(k,v['source_url'],v['sha256'],v['fetched_at'],js(v)))
    prod='products/products_with_candidates.jsonl.gz'
    db.execute('insert into source_file values(?,?,?,?,?)',(prod,'Amazon ASIN',json.loads((FULL/'manifest.json').read_bytes())['files'][prod]['sha256'],None,'page.fetched_at'))
    db.executemany('insert into genre_vocab values(?,?,?)',[(k,v,VERSION) for k,v in VOCAB.items()])
    db.executemany('insert into page values(?,?,?,?,?,?,?,?,?,?)',base.execute('select asin,source_line,source_sha256,url,fetched_at,title,category,status,reason,edition_id from product'))
    db.commit()
    print('Page catalogue ready',flush=True)
    review_time=dict(times())
    index=as_candidates()
    grouped=defaultdict(list)
    for row in base.execute('select pm.movie_id,pm.evidence as map_evidence,p.* from product p join product_movie pm using(asin) where pm.relation_type="single" order by pm.movie_id,p.asin'):
        grouped[row['movie_id']].append(row)
    for count,m in enumerate(base.execute('select * from movie order by movie_id'),1):
        mid=m['movie_id']
        rows=grouped[mid]
        assert len(rows)==m['member_count']>0
        chosen,state,reason,candidates=choose(rows,index)
        evidence=[]
        def add(field,value,normal,src,loc,status,why):
            evidence.append((mid,field,value,normal,src,loc,VERSION,status,why,run))
        earliest=min((review_time[x['asin']] for x in rows if x['asin'] in review_time),default=(None,None))
        year,tt,original=(chosen['year'],chosen['id'],chosen['original']) if chosen else (None,None,None)
        if year:
            date=t6.normalized_date(str(year),'year')
            assert date['release_date'] is None
        db.execute('insert into movie values('+','.join('?'*20)+')',(mid,m['title'],m['normalized_title'],m['source_asin'],len(rows),tt,original,year,
            None,'year' if year else None,None,'imdb_start_year','verified' if year else state,state,reason,t6.utc(earliest[0]),earliest[1],
            None,'rule_supported' if year else None,None if year else reason))
        if earliest[0]!=None:
            add('earliest_review_time',str(earliest[0]),t6.utc(earliest[0]),'review:'+str(earliest[1]),'review/time','selected','min_valid_review_utc_not_a_release')
        genre_candidates=[]
        def genre(raw,src,loc):
            g=VOCAB.get(key(raw))
            genre_candidates.append((raw,g,src,loc))
        for p in rows:
            a=p['asin']
            db.execute('insert into mapping values(?,?,?,?)',(a,mid,'single',p['map_evidence']))
            add('title',p['title'],m['title'] if a==m['source_asin'] else p['clean_title'],a,'title',
                'selected' if a==m['source_asin'] else 'supporting','cluster_representative' if a==m['source_asin'] else 'retain_edition_title')
            for val in getlist(p['title_year_hints']):
                add('release_year',p['title'],str(val),a,'title','supporting' if str(val)==str(year) else 'pending','bracket_year_is_only_a_hint')
            for val in getlist(p['product_release_date']):
                add('release_year',val,None,a,'field_candidates.product_release_date','rejected','edition_date_retained_not_film_date')
            for j,raw in enumerate(getlist(p['raw_genres'])):
                for part in raw.split(','):genre(part.strip(),a,f'field_candidates.genre[{j}]')
        for c,ev,why in candidates:
            cid=c['id']
            label='selected' if tt==cid else 'pending' if why.startswith('matching_') else 'rejected'
            if label=='pending':why=reason
            db.execute('insert into title_candidate values(?,?,?,?,?,?,?,?,?,?,?,?,?)',(mid,cid,c['type'],c['title'],c['original'],c['year'],
                c['minutes'],js(c['genres']),c['line'],c['crew_line'],js(ev),label,why))
            for a,nm,name in ev['directors']:
                db.execute('insert into director_evidence values(?,?,?,?,?,?)',(mid,cid,nm,name,c['name_rows'][nm],a))
            if c['year']:
                add('release_year',str(c['year']),str(c['year']),cid,'title.basics:startYear@'+str(c['line']),label,why)
            if label=='selected':
                add('original_title',c['original'],c['original'],cid,'title.basics:originalTitle@'+str(c['line']),label,why)
                for g in c['genres']:genre(g,cid,'title.basics:genres@'+str(c['line']))
        if genre_candidates:
            assertions=[dict(assertion_id=i,quality='eligible' if g else 'pending',value=g,quality_reason='not_in_controlled_vocabulary')
                        for i,(_,g,_,_) in enumerate(genre_candidates)]
            status,vals,decisions,why=t7.resolve(assertions,mode='set')
            for i,(raw,g,src,loc) in enumerate(genre_candidates): add('genre',raw,g,src,loc,*decisions[i])
            if vals:db.executemany('insert into genre values(?,?)',[(mid,v) for v in vals])
        db.executemany('insert into field_assertion values(null,?,?,?,?,?,?,?,?,?,?)',evidence)
        if count%5000==0:
            db.commit()
            print('Integrated',count,flush=True)
    db.executescript('create index by_field on field_assertion(movie_id,field);create index by_source on field_assertion(source_record_id);')
    db.execute('update etl_run set completed_at=?,status="complete"',(t9.utc(),))
    db.commit()
    assert db.execute('pragma integrity_check').fetchone()[0]=='ok' and not db.execute('pragma foreign_key_check').fetchone()
    assert db.execute("select count(*) from movie where release_year is not null and release_date is null").fetchone()[0]==db.execute("select count(*) from title_candidate where status='selected'").fetchone()[0]
    print('Matches',db.execute('select match_status,count(*) from movie group by 1').fetchall(),flush=True)
    db.close()
    temp.replace(MAIN)
    (DEST/'imdb_manifest.json').write_text(json.dumps(meta(),indent=2),encoding='utf8')
if __name__=='__main__':
    build()
