"""Reproducible timings and plans on the same frozen schema. Guards against re-labelling an optimized run as a baseline."""
import argparse,time,datetime as dt,statistics,hashlib,platform,os,json,sys
from db import ROOT,database,value,statements
from catalog import BY_ID,bind,validate,normalize
FAST={
'Q01':"""SELECT release_year,movie_count,product_count,review_count FROM agg_release_year
 WHERE release_year BETWEEN :start_year AND :end_year ORDER BY release_year""",
'Q02':"""SELECT CASE CAST(:grain AS VARCHAR(12)) WHEN 'month' THEN d.month_no WHEN 'quarter' THEN d.quarter_no ELSE d.iso_weekday END AS period_no,
 SUM(r.review_count) AS review_count,ROUND(CAST(SUM(r.score*r.review_count)*1.0/SUM(r.review_count) AS NUMERIC),3) AS avg_score
 FROM agg_day_score r JOIN dim_day d ON d.day_id=r.day_id WHERE d.calendar_year=:year GROUP BY 1 ORDER BY 1""",
'Q07':"""SELECT score,SUM(review_count) AS review_count FROM agg_day_score WHERE day_id BETWEEN :day_min AND :day_max GROUP BY score ORDER BY score""",
# Foreign keys ensure a pair has both people. Get the top keys before looking up their names.
'Q09':"""SELECT p.canonical_name AS actor_a,q.canonical_name AS actor_b,x.movie_count,x.id_a,x.id_b FROM
 (SELECT a.identity_key AS id_a,b.identity_key AS id_b,COUNT(*) AS movie_count FROM work_credit a JOIN work_credit b
 ON a.work_id=b.work_id AND a.identity_key<b.identity_key
 WHERE a.credit_role='actor' AND b.credit_role='actor' GROUP BY a.identity_key,b.identity_key HAVING COUNT(*)>=:min_films
 ORDER BY movie_count DESC,id_a,id_b LIMIT :limit) x
 JOIN dim_person p ON x.id_a=p.identity_key JOIN dim_person q ON x.id_b=q.identity_key
 ORDER BY x.movie_count DESC,x.id_a,x.id_b"""
}
def optimized(qid):return FAST.get(qid,BY_ID[qid]['sql'])
def write(path,data):
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
    temp.replace(path)
def run(db,edition,runs=5):
    d=ROOT/'results'/db.engine/edition
    d.mkdir(parents=True,exist_ok=True)
    info=db.sql('SELECT * FROM dw_release')[0]
    stage=info['stage']
    if stage not in ('baseline','optimized'):raise ValueError('Incomplete load')
    version=info['version_id']
    engine_version=value(db,'SELECT version()' if db.engine=='opengauss' else 'SELECT sqlite_version()')
    env={'version':version,'engine':db.engine,'engine_version':engine_version,'source_hash':info['source_hash'],
         'python':platform.python_version(),'platform':platform.platform(),'cpu_count':os.cpu_count(),
         'timer':'perf_counter_ns, statement submission through last result fetched; no HTTP, pool acquisition or EXPLAIN',
         'warmups':1,'runs':runs,'cache':'warm, not cleared','started_at':dt.datetime.now(dt.timezone.utc).isoformat()}
    if db.engine=='opengauss':
        env['settings']={k:value(db,'SHOW '+k) for k in ('work_mem','shared_buffers','max_connections','timezone')}
    write(d/'environment.json',env)
    def measure(mode,ids):
        items=[]
        for qid in ids:
            params=validate(qid,{})
            template=(optimized(qid) if mode=='optimized' else BY_ID[qid]['sql'])
            sql,args=bind(qid,params,template)
            start=time.perf_counter_ns()
            initial=normalize(qid,db.sql(sql,args))
            warmup=round((time.perf_counter_ns()-start)/1e6,4)
            times=[]
            for i in range(runs):
                start=time.perf_counter_ns()
                rows=db.sql(sql,args)
                times.append(round((time.perf_counter_ns()-start)/1e6,4))
                assert normalize(qid,rows)==initial,(qid,mode)
            plan='EXPLAIN ANALYZE ' if db.engine=='opengauss' else 'EXPLAIN QUERY PLAN '
            planrows=db.sql(plan+sql,args)
            (d/(qid+'_'+mode+'.txt')).write_text('\n'.join(' | '.join(map(str,r.values())) for r in planrows)+'\n',encoding='utf8')
            key=hashlib.sha256(json.dumps(initial,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            items.append(dict(engine=db.engine,query_id=qid,version=version,mode=mode,params=params,sql=sql,args=args,
                rows=len(initial),result_sha256=key,warmup_ms=warmup,times_ms=times,runs=runs,median_ms=statistics.median(times),
                mean_ms=round(statistics.mean(times),4),min_ms=min(times),max_ms=max(times)))
            print(mode,qid,len(initial),'median',items[-1]['median_ms'],flush=True)
        return items
    ids=['Q01','Q02','Q07','Q09']
    if stage=='baseline':
        before=measure('baseline',ids)
        write(d/'baseline.json',before)
        db.sql('BEGIN')
        try:
            statements(db,'02_optimize.sql')
            assert int(value(db,'select sum(review_count) from agg_day_score'))==int(value(db,'select sum(loaded_rows) from load_progress'))
            db.sql('COMMIT')
        except Exception:
            db.sql('ROLLBACK');raise
        for table in ['agg_day_score','agg_release_year','work_credit','fact_review','movie_genre','dim_edition']:db.sql('ANALYZE '+table)
    else:before=json.loads((d/'baseline.json').read_bytes())
    after=measure('optimized',list(BY_ID))
    pairs=[]
    for old in before:
        new=next(x for x in after if x['query_id']==old['query_id'])
        assert old['result_sha256']==new['result_sha256'] and old['params']==new['params'] and old['version']==new['version'],(old,new)
        pairs.append({'query_id':new['query_id'],'baseline_ms':old['median_ms'],'optimized_ms':new['median_ms'],
        'ratio':round(old['median_ms']/max(new['median_ms'],.0001),3),'verified':True})
    write(d/'comparison.json',pairs)
    write(d/'benchmarks.json',dict(version=version,records=after))
    print(pairs,flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--engine',choices=['sqlite','opengauss'],default='opengauss')
    p.add_argument('--edition',choices=['sample','v1'],default='v1')
    p.add_argument('--runs',type=int,default=5)
    a=p.parse_args()
    if not 3<=a.runs<=30:p.error('3 to 30 repetitions')
    conn=database(a.engine,a.edition,True)
    try:run(conn,a.edition,a.runs)
    finally:conn.close()

