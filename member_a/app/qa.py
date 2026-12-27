"""Read-back assertions, negative constraint tests inside rollback, and all catalog queries."""
import argparse,hashlib,json
from db import ROOT,VERSION,database,value,split_sql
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
    if source['version']!=VERSION or source['dataset']!=edition:
        raise ValueError('Wrong audit manifest for '+edition)
    fields=('product_count','raw_reviews','valid_reviews','dedup_reviews','quarantine_reviews')
    def totals(rows):
        return sorted((r['category'],*(int(r[k]) for k in fields)) for r in rows)
    expected=totals(source['quality']['audit'])
    actual=totals(db.sql('SELECT * FROM scope_audit'))
    if actual!=expected:
        raise AssertionError(('scope_audit', 'expected', expected, 'observed', actual))

def audit(db,edition):
    dest=ROOT/'results'/db.engine/edition
    run=db.sql('select * from dw_release')[0]
    assert run['stage'] in ('baseline','optimized')
    sample=(edition=='sample')
    report={'engine':db.engine,'release':run,'tests':{},'counts':{},'negative':{},'queries':{}}
    expected={'dim_movie':8 if sample else 15578,'dim_edition':20 if sample else 21918,'fact_review':8285 if sample else 1291792,
              'review_text':8285 if sample else 1291792,'hp_work':8,'hp_evidence':106,'scope_audit':6,'load_progress':1 if sample else 10}
    if not sample:expected.update(dim_person=43863,work_credit=52570,movie_genre=38168)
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
    assert sum(r['page_count'] for r in defaults['Q12'])==20
    assert next(r for r in defaults['Q12'] if r['work_id']=='imdb:tt0241527')['page_count']==2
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
    report['status']='passed'
    write(dest/'qa.json',report)
    write(dest/'reference_results.json',defaults)
    print('All quality checks passed',report['counts'],flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--engine',choices=['sqlite','opengauss'],default='opengauss')
    p.add_argument('--edition',choices=['sample','v1'],default='v1')
    a=p.parse_args()
    db=database(a.engine,a.edition,True)
    try:audit(db,a.edition)
    finally:db.close()

