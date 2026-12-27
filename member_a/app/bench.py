"""Reproducible timings and plans on the same frozen schema. Guards against re-labelling an optimized run as a baseline."""
import argparse,time,datetime as dt,statistics,hashlib,platform,os,json,sys,uuid
from db import ROOT,database,value,statements
from catalog import BASE_IDS,BY_ID,bind,validate,normalize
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
def environment(db,info,run_id,phase,runs):
    engine_version=value(db,'SELECT version()' if db.engine=='opengauss' else 'SELECT sqlite_version()')
    env={'run_id':run_id,'phase':phase,'version':info['version_id'],'engine':db.engine,
         'engine_version':engine_version,'source_hash':info['source_hash'],
         'python':platform.python_version(),'platform':platform.platform(),'cpu_count':os.cpu_count(),
         'machine':platform.machine(),'processor':platform.processor(),
         'timer':'perf_counter_ns, statement submission through last result fetched; no HTTP, pool acquisition or EXPLAIN',
         'warmups':1,'runs':runs,'cache':'warm, not cleared','settings':{},
         'started_at':dt.datetime.now(dt.timezone.utc).isoformat()}
    if db.engine=='opengauss':
        env['settings']={k:value(db,'SHOW '+k) for k in ('work_mem','shared_buffers','max_connections','timezone')}
    return env

def comparison(old,new,baseline_env,optimized_env):
    """A matching answer alone does not establish a valid speed comparison."""
    differences=set()
    if not baseline_env:
        # Legacy environment.json may describe a later rerun, never infer the baseline from it.
        differences.add('missing_baseline_environment')
    else:
        for key in ('run_id','source_hash','version','engine','engine_version','python','platform',
                    'cpu_count','machine','processor','settings','cache','timer','warmups','runs'):
            if key not in baseline_env or baseline_env[key]!=optimized_env[key]:
                differences.add(key)
    for phase,item,env in [('baseline',old,baseline_env),('optimized',new,optimized_env)]:
        if item.get('mode')!=phase or (env and (item.get('phase')!=phase or env.get('phase')!=phase)):
            differences.add('phase')
        if env:
            for key in ('run_id','version','engine','source_hash','runs','warmups'):
                if item.get(key)!=env.get(key):
                    differences.add(key)
        if len(item['times_ms'])!=item['runs']:
            differences.add('runs')
    for key in ('version','engine','runs','params'):
        if old[key]!=new[key]:
            differences.add(key)
    equal=old['result_sha256']==new['result_sha256'] and old['rows']==new['rows']
    verified=equal and not differences
    return dict(query_id=new['query_id'],baseline_run_id=old.get('run_id'),optimized_run_id=new['run_id'],
                baseline_ms=old['median_ms'],optimized_ms=new['median_ms'],results_equal=equal,
                conditions_comparable=not differences,differences=sorted(differences),verified=verified,
                ratio=round(old['median_ms']/new['median_ms'],3) if verified and new['median_ms']>0 else None)

def run(db,edition,runs=5):
    d=ROOT/'results'/db.engine/edition
    d.mkdir(parents=True,exist_ok=True)
    info=db.sql('SELECT * FROM dw_release')[0]
    stage=info['stage']
    if stage not in ('baseline','optimized'):raise ValueError('Incomplete load')
    version=info['version_id']
    run_id=uuid.uuid4().hex
    def measure(mode,ids):
        items=[]
        for qid in ids:
            params=validate(qid,{})
            template=(optimized(qid) if mode=='optimized' else BY_ID[qid]['sql'])
            sql,args=bind(qid,params,template)
            start=time.perf_counter_ns()
            raw=db.sql(sql,args)
            warmup=round((time.perf_counter_ns()-start)/1e6,4)
            initial=normalize(qid,raw)
            times=[]
            for i in range(runs):
                start=time.perf_counter_ns()
                rows=db.sql(sql,args)
                times.append(round((time.perf_counter_ns()-start)/1e6,4))
                if normalize(qid,rows)!=initial:
                    raise ValueError(f'{qid} {mode}: result changed between repetitions')
            plan='EXPLAIN ANALYZE ' if db.engine=='opengauss' else 'EXPLAIN QUERY PLAN '
            planrows=db.sql(plan+sql,args)
            (d/(qid+'_'+mode+'.txt')).write_text('\n'.join(' | '.join(map(str,r.values())) for r in planrows)+'\n',encoding='utf8')
            key=hashlib.sha256(json.dumps(initial,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            items.append(dict(engine=db.engine,query_id=qid,version=version,mode=mode,params=params,sql=sql,args=args,
                run_id=run_id,phase=mode,source_hash=info['source_hash'],warmups=1,
                rows=len(initial),result_sha256=key,warmup_ms=warmup,times_ms=times,runs=runs,median_ms=statistics.median(times),
                mean_ms=round(statistics.mean(times),4),min_ms=min(times),max_ms=max(times)))
            print(mode,qid,len(initial),'median',items[-1]['median_ms'],flush=True)
        return items
    ids=['Q01','Q02','Q07','Q09']
    baseline_path=d/'baseline_environment.json'
    if stage=='baseline':
        baseline_env=environment(db,info,run_id,'baseline',runs)
        before=measure('baseline',ids)
        write(d/'baseline.json',before)
        write(baseline_path,baseline_env)
        db.sql('BEGIN')
        try:
            statements(db,'02_optimize.sql')
            if int(value(db,'select sum(review_count) from agg_day_score'))!=int(value(db,'select sum(loaded_rows) from load_progress')):
                raise ValueError('Optimized review count differs from the loaded facts')
            db.sql('COMMIT')
        except Exception:
            db.sql('ROLLBACK');raise
        for table in ['agg_day_score','agg_release_year','work_credit','fact_review','movie_genre','dim_edition']:db.sql('ANALYZE '+table)
    else:
        before=json.loads((d/'baseline.json').read_bytes())
        baseline_env=json.loads(baseline_path.read_bytes()) if baseline_path.is_file() else None
    if sorted(item['query_id'] for item in before)!=ids:
        raise ValueError('Missing or duplicated baseline queries')
    current=db.sql('SELECT * FROM dw_release')[0]
    if current['stage']!='optimized' or current['version_id']!=version or current['source_hash']!=info['source_hash']:
        raise ValueError('Release changed during optimization')
    optimized_env=environment(db,current,run_id,'optimized',runs)
    after=measure('optimized',list(BASE_IDS))
    pairs=[]
    for old in before:
        new=next(x for x in after if x['query_id']==old['query_id'])
        pairs.append(comparison(old,new,baseline_env,optimized_env))
    differences=sorted({key for pair in pairs for key in pair['differences']})
    if differences:
        print('测量条件不同或证据不足，跳过加速比。差异字段：'+', '.join(differences),file=sys.stderr)
    if any(not pair['results_equal'] for pair in pairs):
        write(d/'failed_comparison.json',dict(environment=optimized_env,comparison=pairs))
        raise ValueError('Baseline and optimized results differ, see failed_comparison.json')
    write(d/'optimized_environment.json',optimized_env)
    write(d/'environment.json',optimized_env)
    write(d/'comparison.json',pairs)
    write(d/'benchmarks.json',dict(version=version,run_id=run_id,phase='optimized',records=after))
    print(pairs,flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--engine',choices=['sqlite','opengauss'],default='opengauss')
    p.add_argument('--edition',choices=['sample','v1','v2','v3'],default='v1')
    p.add_argument('--runs',type=int,default=5)
    a=p.parse_args()
    if not 3<=a.runs<=30:p.error('3 to 30 repetitions')
    conn=database(a.engine,a.edition,True)
    try:run(conn,a.edition,a.runs)
    finally:conn.close()

