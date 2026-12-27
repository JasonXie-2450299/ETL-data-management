"""Measure a single Spark deployment and verify the query contract before publishing."""
import argparse
from common import (RESULTS,A,B,VERSIONS, catalog, save, check, read, stages, public_path,
                    digest, equal, summarize)
from fastapi_adapter import _checked
from spark_reader import Reader, query


def exercise(reader,edition):
    def run(q,**p):
        req = dict(version=reader.version,query_id=q,params=catalog.validate(q,p))
        r = reader.execute(req)[0]
        check(_checked('spark',req,r)['status']=='ok',q)
        return r['rows']
    if edition in ('sample','demo'):
        check(run('Q01',start_year=2001,end_year=2001)==[dict(release_year=2001,movie_count=1,
              product_count=2,review_count=4)],'Q01 2001')
    month = run('Q02')
    for grain,limit in [('quarter',4),('weekday',7)]:
        rows = run('Q02',grain=grain)
        check(all(1<=r['period_no']<=limit for r in rows) and
              sum(r['review_count'] for r in rows)==sum(r['review_count'] for r in month),grain)
    check(run('Q03',title='%%_!missing')==[],'LIKE escaping')
    released = None
    actors = run('Q05',actor='Daniel Radcliffe')
    if edition=='v3':
        released = {}
        reference = read(A/'results/opengauss'/edition/'release_dates.json')
        for grain in ('month','quarter','weekday'):
            released[grain] = run('Q16',grain=grain)
            check(equal('Q16', released[grain], reference[grain]), 'Q16 '+grain)
        # Verify by identity rather than display name. A person with no proof must still return NULL.
        for row in actors:
            n = reader.spark.sql("""SELECT count(DISTINCT work_id) FROM work_credit
                WHERE credit_role='starring' AND identity_key=?""", args=[row['identity_key']]).first()[0]
            check(row['starring_count']==(n or None) and n<=row['movie_count'], 'Q05 starring evidence')
        check(bool(actors), 'Missing Daniel Radcliffe credits')
    else:
        check(actors[0]['starring_count'] is None, 'Unknown starring')
    check(run('Q10',genre='',title='Potter',actor='Daniel',director='Chris Columbus'),'Q10 semi joins')
    if edition=='sample':
        tied = [r['category'] for r in run('Q11') if r['product_count']==1]
        check(tied==['明确非电影','其他'], 'Q11 tie order')
    triples = run('Q14',size='3',genre='Adventure')
    check(all(x['id_a']<x['id_b']<x['id_c'] for x in triples),'Q14 order')
    if edition=='demo':
        check(bool(triples),'Missing triple')
    for qid in ('Q02','Q07'):
        rows = run(qid)
        fact = reader.spark.sql('SELECT count(*) FROM fact_review WHERE review_year=?',
                                args=[catalog.validate(qid,{})['year']]).first()[0]
        check(sum(x['review_count'] for x in rows)==fact,qid)
    return dict(status='passed',quarter_weekday=True,escaping=True,
                starring_null=all(r['starring_count'] is None for r in actors), release_dates=released,
                combined_filters=True,triples=len(triples),fact_totals=True,
                q11_tied_categories=tied if edition=='sample' else None)


def bench(edition):
    out = RESULTS/edition
    out.mkdir(exist_ok=True,parents=True)
    reader = Reader(edition,events=True)
    records, failures, results, baseline = [], [], {}, []
    reference = read(A/'results/opengauss'/edition/'reference_results.json') if edition!='demo' else None
    try:
        save(out/'environment.json',reader.info)
        for qid in catalog.BASE_IDS:
            params = catalog.validate(qid,{})
            req = dict(version=reader.version,query_id=qid,params=params)
            for detail in ([False,True] if qid in ('Q01','Q02','Q07') else [False]):
                mode = 'detail' if detail else 'serving'
                times = []
                try:
                    for i in range(6):
                        answer, frame = reader.execute(req,f'{qid}-{mode}-{i}',detail)
                        check(_checked('spark',req,answer)['status']=='ok','Result contract')
                        times.append(answer['elapsed_ms'])
                        rows = answer['rows']
                        if i==0 and not detail:
                            results[qid] = rows
                        check(equal(qid,rows,results[qid]),'Result changed')
                        if reference is not None:
                            check(equal(qid,rows,reference[qid]),'openGauss reference mismatch')
                    sql,args = query(qid,params,detail)
                    plan = frame._jdf.queryExecution().executedPlan().toString()
                    (out/f'{qid}_{mode}.txt').write_text(public_path(plan),encoding='utf8')
                    row = dict(engine='spark',**req,mode=mode,sql=sql,args=args,rows=len(rows),result_sha256=digest(rows),
                               warmup_ms=times[0],**summarize(times[1:]))
                    (baseline if detail else records).append(row)
                    print(qid,mode,len(rows),row['median_ms'],flush=True)
                except Exception as exc:
                    print(qid,mode,str(exc)[:1400],flush=True)
                    failures.append(dict(**req,mode=mode,times_including_warmup=times,error=str(exc)[:500]))
        save(out/'reference_results.json',results)
        save(out/'baseline.json',baseline)
        save(out/'benchmarks.json',dict(version=reader.version,records=records,failures=failures))
        check(not failures,failures)
        tests = dict(defaults=len(results),opengauss_reference='matched' if reference else 'not_applicable',
                     **exercise(reader,edition))
        positive = reader.spark.sql('SELECT * FROM ads_positive ORDER BY positive_reviews DESC,work_id LIMIT 20')
        ranking = [r.asDict() for r in positive.collect()]
        if edition in ('v2','v3'):
            check(ranking == read(B/'results'/edition/'positive.json'), 'Spark Q15 ranking mismatch')
        save(out/'positive.json',ranking)
    finally:
        reader.spark.stop()
    events = stages(reader.info['app_id'])
    save(out/'stages.json',events)
    save(out/'tests.json',dict(**tests,app_id=reader.info['app_id'],stage_count=len(events)))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('edition',choices=VERSIONS)
    bench(parser.parse_args().edition)
