"""Read-back assertions, negative constraint tests inside rollback, and all catalog queries."""
import argparse,hashlib,json
from db import ROOT,VERSION,VERSIONS,database,value,split_sql
from catalog import bind,normalize,validate,BASE_IDS
from bench import optimized,write

def check_scope(db,edition):
    """The SQL checks reconcile movie facts. The manifest also covers excluded categories."""
    manifest=(ROOT/'results/manifests'/edition/'manifest.json').read_bytes()
    pins=json.loads((ROOT/'deliverables/release_verification.json').read_bytes())
    digest=hashlib.sha256(manifest).hexdigest()
    if [p['manifest_sha256'] for p in pins['packages'] if p['edition']==edition]!=[digest]:
        raise ValueError('Unverified audit manifest for '+edition)
    source=json.loads(manifest)
    if source['version']!=(VERSION if edition=='sample' else VERSIONS[edition]) or source['dataset']!=edition:
        raise ValueError('Wrong audit manifest for '+edition)
    fields=('product_count','raw_reviews','valid_reviews','dedup_reviews','quarantine_reviews')
    def totals(rows):
        return sorted((r['category'],*(int(r[k]) for k in fields)) for r in rows)
    expected=totals(source['quality']['audit'])
    actual=totals(db.sql('SELECT * FROM scope_audit'))
    if actual!=expected:
        raise AssertionError(('scope_audit', 'expected', expected, 'observed', actual))

    if edition in ('v2','v3'):
        reviews = source['quality']['reviews']
        observed = int(value(db, "SELECT dedup_reviews FROM scope_audit WHERE category='movie'"))
        kept = int(value(db, 'SELECT COUNT(*) FROM fact_review'))
        if (observed != reviews['source_rows'] or kept != reviews['review_rows'] or
                observed - kept != reviews['removed_observations'] or
                observed != source['files']['review_lineage.csv.gz']['rows']):
            raise AssertionError('Unreconciled ASIN and work-level review counts')


def check_work_grain(db, fetch, defaults, edition, quality):
    from catalog import BY_ID
    hanks, = defaults['Q05']
    assert (hanks['identity_key'], hanks['movie_count']) == ('imdb:nm0000158', 33 if edition=='v3' else 32)
    matches = fetch('Q10', {'actor':'Tom Hanks', 'director':'Steven Spielberg'})
    # Filter the whole Q13 aggregation, not just its first page.
    query = BY_ID['Q13']['sql'].split(' ORDER BY ')[0]
    sql, args = bind('Q13', {}, query)
    pairs = db.sql('SELECT movie_count FROM (' + sql + ') t WHERE actor_id=? AND director_id=?',
                   [*args, hanks['identity_key'], 'imdb:nm0000229'])
    assert len(pairs) == 1 and int(pairs[0]['movie_count']) == len(matches) == 3
    for combo in (defaults['Q09'], defaults['Q14'], fetch('Q14', {'size':'3'})):
        for item in combo:
            keys = [item[k] for k in ('id_a','id_b','id_c') if item.get(k)]
            assert len(keys) == len(set(keys))
            labels = [item[k].casefold() for k in ('actor_a','actor_b','actor_c') if item.get(k)]
            assert len(labels) == len(set(labels)), item
    potter_reviews = quality['reviews']['potter_reviews']
    assert sum(r['review_count'] for r in defaults['Q12']) == potter_reviews
    first = next(r for r in defaults['Q12'] if r['work_id']=='imdb:tt0241527')['review_count']
    if edition=='v2':assert first==2
    return dict(hanks_works=hanks['movie_count'], director_actor_films=len(matches), default_pairs_and_trios='passed',
                potter_reviews=potter_reviews, first_film_reviews=first)


def audit(db,edition):
    dest=ROOT/'results'/db.engine/edition
    run=db.sql('select * from dw_release')[0]
    assert run['stage'] in ('baseline','optimized')
    assert run['version_id']==VERSIONS[edition]
    sample=(edition=='sample')
    quality=json.loads((ROOT/'results/manifests'/edition/'manifest.json').read_bytes())['quality']
    review_count=quality['reviews']['review_rows']
    report={'engine':db.engine,'release':run,'tests':{},'counts':{},'negative':{},'queries':{}}
    expected={'dim_movie':8 if sample else 15578,'dim_edition':20 if sample else 21918,'fact_review':review_count,
              'review_text':review_count,'hp_work':8,'hp_evidence':106,'scope_audit':6,'load_progress':1 if sample else 10}
    if not sample:expected.update(dim_person=43863,work_credit=52570,movie_genre=38168)
    if edition=='v2':expected.update(dim_person=26300,work_credit=51568)
    if edition=='v3':expected.update(dim_person=quality['identity_keys'],work_credit=quality['work_credits'],
        dim_edition=quality['products'],product_page=quality['pages'],hp_evidence=quality['potter_candidates'])
    for table in ['dim_movie','dim_edition','dim_genre','dim_person','work_credit','movie_genre','fact_review','review_text','hp_work','hp_evidence','product_page','scope_audit','load_progress']:
        n=int(value(db,'select count(*) from '+table))
        report['counts'][table]=n
        if table in expected:assert n==expected[table],(table,n)
    assert int(value(db,'select sum(product_count) from scope_audit'))==(106 if sample else 253059)
    if not sample:assert int(value(db,'select sum(raw_reviews) from scope_audit'))==7911684
    for q in split_sql((ROOT/'sql/03_checks.sql').read_text(encoding='utf8')):
        row=db.sql(q)[0]
        name,n=next(iter(row.items()))
        if int(n)!=0:
            raise AssertionError((name,n))
        report['tests'][name]=int(n)
        print(name,n,flush=True)
    check_scope(db,edition)
    report['scope_totals']='matched'
    for key,sql in [('duplicate','INSERT INTO dim_genre SELECT * FROM dim_genre LIMIT 1'),
             ('fk',"INSERT INTO movie_genre VALUES ('absent_work','absent_genre')"),
             ('check','UPDATE fact_review SET score=6 WHERE record_number=(SELECT min(record_number) FROM fact_review)')]:
        db.sql('BEGIN')
        try:
            db.sql(sql)
        except Exception as err:
            desc=str(err)
            report['negative'][key]=desc[:200]
            assert any(x in desc.lower() for x in ['unique','duplicate','constraint','foreign key','violates']),(key,desc)
        finally:db.sql('ROLLBACK')
        assert key in report['negative'],key
    def fetch(qid,params):
        return normalize(qid,db.sql(*bind(qid,params,optimized(qid) if run['stage']=='optimized' else None)))
    defaults={}
    for qid in BASE_IDS:
        rows=fetch(qid,{})
        assert sample or len(rows)>0,qid
        defaults[qid]=rows
        report['queries'][qid]={'params':validate(qid,{}),'row_count':len(rows),'first_two':rows[:2]}
    assert len(fetch('Q03',{'title':'Harry Potter'}))==8
    assert sum(r['page_count'] for r in defaults['Q12'])==quality['potter_pages']
    assert next(r for r in defaults['Q12'] if r['work_id']=='imdb:tt0241527')['page_count']==(3 if edition=='v3' else 2)
    assert fetch('Q03',{'title':"x%' OR 1=1 --"})==[]
    if not sample:
        both=fetch('Q10',{'genre':'','actor':'Tom Hanks','director':'Steven Spielberg'})
        assert len(both)==3 and any(m['title']=='The Terminal' for m in both),both
        assert fetch('Q10',{'genre':'','actor':'Tom Hanks','director':'Steven Spielberg','title':'The Terminal'})==[m for m in both if m['title']=='The Terminal']
        assert fetch('Q10',{'genre':'','title':'x%_!unmatched'})==[]
        report['combined_filter']=[m['work_id'] for m in both]
    for qid,params in [('Q01',{'start_year':2001,'end_year':2000}),('Q14',{'size':'4'}),('Q03',{'limit':1000}),('Q02',{'year':'NaN'}),('Q12',{'untrusted':1})]:
        try:validate(qid,params)
        except ValueError:pass
        else:raise AssertionError(params)
    for g in ('month','quarter','weekday'):
        rows=fetch('Q02',{'grain':g,'year':2011})
        assert sum(r['review_count'] for r in rows)==sum(r['review_count'] for r in defaults['Q07'])
    report['three_actor_combos']=len(fetch('Q14',{'size':'3','genre':'Adventure'}))
    if edition=='v3':
        from collections import Counter
        import datetime
        data=[datetime.date.fromisoformat(str(r['d'])) for r in db.sql("SELECT release_date AS d FROM dim_movie WHERE release_date IS NOT NULL")]
        assert len(data)==quality['films_with_release_date']
        known=[d for d in data if d.year==2001]
        calendars={}
        for grain, fn in [('month',lambda d:d.month),('quarter',lambda d:(d.month-1)//3+1),('weekday',lambda d:d.isoweekday())]:
            answer=fetch('Q16',{'grain':grain})
            assert answer==[dict(period_no=k,movie_count=v) for k,v in sorted(Counter(fn(d) for d in known).items())]
            calendars[grain]=answer
        write(dest/'release_dates.json',calendars)
        star=quality['enrichment']['people']
        assert int(value(db,"SELECT COUNT(*) FROM work_credit WHERE credit_role='starring'"))==star['starring_links']
        assert int(value(db,"SELECT COUNT(DISTINCT work_id) FROM work_credit WHERE credit_role='starring'"))==star['films_with_starring']
        assert defaults['Q05'][0]['starring_count']==33
        assert int(value(db,"SELECT COUNT(*) FROM hp_evidence WHERE asin='B00003CXI0' AND work_id='imdb:tt0241527' AND category='movie'"))==1
        report['enrichment']=dict(year=2001,year_rows=len(known),verified_grains=list(calendars),release_dates=len(data),
                                  starring=star['starring_links'],films_with_starring=star['films_with_starring'])
    if edition in ('v2','v3'):
        report['work_grain']=check_work_grain(db,fetch,defaults,edition,quality)
        from sentiment import loaded, B
        if loaded(db,edition):
            actual=fetch('Q15',{})
            expected=json.loads((B/'results'/edition/'positive.json').read_bytes())
            if actual!=expected:raise AssertionError('Q15 positive ranking differs from the label handoff')
            write(dest/'positive.json',actual)
            report['q15']={'row_count':len(actual),'matched':True,'first':actual[0]}
    report['status']='passed'
    write(dest/'qa.json',report)
    write(dest/'reference_results.json',defaults)
    print('All quality checks passed',report['counts'],flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--engine',choices=['sqlite','opengauss'],default='opengauss')
    p.add_argument('--edition',choices=VERSIONS,default='v1')
    a=p.parse_args()
    db=database(a.engine,a.edition,True)
    try:audit(db,a.edition)
    finally:db.close()

