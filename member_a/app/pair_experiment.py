"""Separate Q09 experiment. Build a session-only aggregate, check against the full query and roll back."""
from db import database,ROOT,value
from catalog import normalize,bind,validate
from bench import write,optimized
import hashlib,json,statistics,time
from pathlib import Path

D=ROOT/'results/opengauss/v1'
MATERIALIZE="""CREATE TEMP TABLE a_pair_counts AS
 SELECT a.identity_key AS id_a,b.identity_key AS id_b,COUNT(*) AS movie_count
 FROM work_credit a JOIN work_credit b
 ON a.work_id=b.work_id AND a.identity_key<b.identity_key
 WHERE a.credit_role='actor' AND b.credit_role='actor'
 GROUP BY a.identity_key,b.identity_key"""
CREATE_INDEX='CREATE INDEX a_pair_rank ON a_pair_counts(movie_count DESC,id_a,id_b)'
QUERY="""SELECT p.canonical_name AS actor_a,q.canonical_name AS actor_b,x.movie_count,x.id_a,x.id_b
 FROM (SELECT id_a,id_b,movie_count FROM a_pair_counts WHERE movie_count>=:min_films
 ORDER BY movie_count DESC,id_a,id_b LIMIT :limit) x
 JOIN dim_person p ON x.id_a=p.identity_key JOIN dim_person q ON x.id_b=q.identity_key
 ORDER BY x.movie_count DESC,x.id_a,x.id_b"""
def millis(start):
    return round((time.perf_counter_ns()-start)/1e6,4)
def experiment(db):
    info=db.sql('SELECT * FROM dw_release')[0]
    assert info['version_id']=='movies-v1' and info['stage']=='optimized'
    assert info['source_hash']==json.loads((D/'environment.json').read_bytes())['source_hash']
    db.sql('BEGIN')
    try:
        t=time.perf_counter_ns()
        for cmd in [MATERIALIZE,CREATE_INDEX,'ANALYZE a_pair_counts']:db.sql(cmd)
        build=millis(t)
        n=int(value(db,'SELECT COUNT(*) FROM a_pair_counts'))
        report=dict(version='movies-v1',query_id='Q09',params=validate('Q09',{}),engine='opengauss',
            scope='temporary table; one transaction, rolled back',build_index_and_analyze_ms=build,groups=n,variants={})
        reference=json.loads((D/'reference_results.json').read_bytes())['Q09']
        for mode,query in [('live',optimized('Q09')),('temporary',QUERY)]:
            sql,args=bind('Q09',{},query)
            times=[]
            for i in range(6):
                t=time.perf_counter_ns()
                rows=db.sql(sql,args)
                times.append(millis(t))
                assert normalize('Q09',rows)==reference
            stats=times[1:]
            report['variants'][mode]=dict(warmup_ms=times[0],times_ms=stats,median_ms=statistics.median(stats),
                mean_ms=round(statistics.mean(stats),4),rows=len(reference),verified=True)
            plan=db.sql('EXPLAIN ANALYZE '+sql,args)
            (D/('Q09_experiment_'+mode+'.txt')).write_text('\n'.join(next(iter(x.values())) for x in plan)+'\n',encoding='utf8')
        for params in [dict(min_films=1,limit=200),dict(min_films=3,limit=30),dict(min_films=500,limit=1)]:
            assert db.sql(*bind('Q09',params,QUERY))==db.sql(*bind('Q09',params))
        report['other_parameter_checks']=3
    finally:db.sql('ROLLBACK')
    write(D/'pair_experiment.json',report)
    print(report)
if __name__=='__main__':
    db=database('opengauss','v1',True)
    try:experiment(db)
    finally:db.close()
