"""Offline cross-check of the submitted measurements against A's frozen references."""
import argparse
from collections import Counter
import hashlib
import json
import math
from common import A, B, VERSIONS, catalog, check, compare, digest, equal, read, summarize
from fastapi_adapter import ENGINES

ROOT = B/'results'


def verify_times(row):
    check(all(type(n) in (int,float) and math.isfinite(n) and n>=0
              for n in [row['warmup_ms'],*row['times_ms']]),'Invalid time')
    for key,value in summarize(row['times_ms']).items():
        check(row[key]==value,(row['query_id'],key))


def spark_results(scope):
    dr = ROOT/scope
    edition = dr.name
    env = read(dr/'environment.json')
    qa = read(dr/'quality.json')
    storage = read(dr/'storage.json')
    tests = read(dr/'tests.json')
    stages = read(dr/'stages.json')
    bench = read(dr/'benchmarks.json')
    answers = read(dr/'reference_results.json')
    expected = read(A/'results/opengauss'/edition/'reference_results.json')
    pkg = next(p for p in read(A/'deliverables/release_verification.json')['packages'] if p['edition']==edition)
    check(env['database']==qa['database']==storage['database'],'database')
    check(env['manifest_sha256']==qa['manifest_sha256']==pkg['manifest_sha256'],'manifest')
    check(bench['version']==qa['version']==VERSIONS[edition],'version')
    manifest = read(A/'results/manifests'/edition/'manifest.json')['quality']
    check(qa['counts']['dim_movie']==manifest['works'] and qa['counts']['dim_edition']==manifest['products']
          and qa['counts']['fact_review']==pkg['reviews'] and len(qa['violations'])==14
          and all(n==0 for n in qa['violations'].values()),'quality')
    if edition=='v3':
        check(qa['stats']['dated_works']==manifest['films_with_release_date'] and
              qa['stats']['starring_links']==manifest['role_rows']['starring'],'Date and starring coverage')
        check(tests['release_dates']==read(A/'results/opengauss'/edition/'release_dates.json'),'Q16')
    labels = read(dr/'labels.json')
    check(labels['manifest_sha256']==pkg['manifest_sha256'] and labels['id_set_match'] and
          labels['version']==qa['version'] and labels['method_version']==qa['method_version']=='en-body-count-v1' and
          labels['coverage']==round(1-qa['labels'].get('unknown',0)/pkg['reviews'],6) and
          labels['unique_ids']==sum(qa['labels'].values())==pkg['reviews'] and labels['labels']==qa['labels'],'labels')
    check(tests['status']=='passed' and tests['opengauss_reference']=='matched' and
          len(stages)==tests['stage_count']>0 and all(s['app_id']==env['app_id']==tests['app_id'] for s in stages),'event file')
    check(not bench['failures'] and len(bench['records'])==len(catalog.BASE_IDS)
          and set(expected)==set(answers)=={r['query_id'] for r in bench['records']},'query coverage')
    baseline = read(dr/'baseline.json')
    check(sorted(r['query_id'] for r in baseline)==['Q01','Q02','Q07'],'baseline')
    for r in bench['records']+baseline:
        q = r['query_id']
        check(r['params']==catalog.validate(q,{}) and equal(q,answers[q],expected[q]) and
              digest(answers[q])==r['result_sha256'] and len(answers[q])==r['rows'],q)
        verify_times(r)
    workers = Counter()
    for s in stages:
        for w in s['workers']:
            workers[w['executor']] += w['tasks']
    if scope.startswith('cluster/'):
        check(len(workers)>=2 and 'driver' not in workers,'executors')
        check(env['fs_default'].startswith('hdfs://') and storage['ods_uri'].startswith('hdfs://'),'HDFS')
        check(len(storage['ods_files'])==pkg['verified_entries'] and len(storage['tables'])==15,'HDFS inventory')
        check(all(f['file'].startswith(storage['ods_uri']+'/') and
                  all(len(set(b))>=2 for b in f['block_nodes']) for f in storage['ods_files']),'ODS files')
        for t in storage['tables'].values():
            check(t['provider'].lower()=='parquet' and t['location'].startswith('hdfs://'),'Hive location')
            blocks = [nodes for f in t['files'] for nodes in f['block_nodes']]
            check(blocks and all(len(set(b))>=2 for b in blocks),'block replication')
    print(scope,tests['defaults'],'queries,',len(stages),'stages, task starts by executor',dict(workers))


def verify_acceptance(dr, env, pkg, manifest):
    page = read(dr/'page_qa.json')
    check(all(page[k]==env[k] for k in ('version','run_id','phase')) and
          page['homepage_status']==200 and page['exchange_matches']==len(catalog.BASE_IDS)*len(ENGINES)
          and page['file_errors']==page['rejected']==0,'Page benchmark history')
    gauss = read(dr/'opengauss_qa.json')
    check(gauss['version']==env['version'] and gauss['phase']==env['phase']
          and gauss['status']=='passed' and gauss['scope_totals']=='matched'
          and len(gauss['tests'])>=12 and all(n==0 for n in gauss['tests'].values()),'openGauss checks')
    graph = read(dr/'graph_qa.json')
    record = graph['release_record']
    check(graph['passed'] and not graph['failures'] and record['observed']==record['expected']
          and record['observed']['version']==env['version'] and record['observed']['stage']=='complete'
          and record['observed']['fingerprint']==read(dr/'graph.json')['content_fingerprint'],'Neo4j release')
    check(len(graph['nodes'])==10 and len(graph['relationships'])==9 and
          all(item['pass'] and item['expected']==item['observed'] and item['difference']==0
              for key in ('nodes','relationships') for item in graph[key].values()),'Neo4j counts')
    if manifest['dataset']=='v3':
        coverage = graph['enrichment']
        check(coverage['dated_works']['observed']==manifest['quality']['films_with_release_date'] and
              coverage['starring_links']['observed']==manifest['quality']['role_rows']['starring'] and
              coverage['starring_without_actor']['observed']==coverage['inconsistent_dates']['observed']==0 and
              all(item['pass'] for item in coverage.values()), 'Neo4j date and starring coverage')
    if env['phase']=='optimized':
        check(len(graph['indexes'])==6 and all(v=='ONLINE' for v in graph['indexes'].values()),'Neo4j indexes')
    spark = read(ROOT/dr.name/'quality.json')
    for name,node,expected in [('dim_movie','Movie',manifest['quality']['works']),
                               ('dim_edition','Edition',manifest['quality']['products']),
                               ('fact_review','Review',pkg['reviews'])]:
        check(spark['counts'][name]==gauss['counts'][name]==graph['nodes'][node]['observed']==expected,name)


def team_results(edition, probes=False, full=False):
    dr = ROOT/'team'/edition
    bench = read(dr/'benchmarks.json')
    raw = read(dr/'raw.json')
    env = read(dr/'environment.json')
    ref = read(A/'results/opengauss'/edition/'reference_results.json')
    pkg = next(p for p in read(A/'deliverables/release_verification.json')['packages'] if p['edition']==edition)
    manifest = read(A/'results/manifests'/edition/'manifest.json')
    qa = manifest['quality']
    if (dr/'graph.json').is_file():
        graph = read(dr/'graph.json')
        files = {name:meta['sha256'] for name,meta in manifest['files'].items()}
        fingerprint = hashlib.sha256(json.dumps(files,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        check(graph['version']==VERSIONS[edition] and graph['status']=='complete'
              and graph['content_fingerprint']==fingerprint
              and graph['reviews_read']==graph['reviews_in_graph']==pkg['reviews'],'Neo4j import')
    check(env['manifest_sha256']==pkg['manifest_sha256'] and
          env['api_counts']==dict(movies=qa['works'],products=qa['products'],reviews=pkg['reviews']),'API counts')
    check(all(g['started_utc']==env['started_utc']==bench['started_utc'] for g in raw),'Mixed benchmark runs')
    check(env.get('phase') in ('baseline','optimized') and env.get('run_id') and
          all(row.get('run_id')==env['run_id'] and row.get('phase')==env['phase']
              for row in [bench,*raw]),'Run ID or phase mismatch')
    check(read(dr/'exchange.json')==bench,'Team exchange is incomplete')
    check(env['version']==bench['version'] and env['warmup']==1 and env['repeats']==5,'team settings')
    check(bench['version']==VERSIONS[edition] and bench['all_defaults_matched'] and not bench['failures'],'team status')
    groups = {(r['query_id'],r['engine']):r for r in bench['records']}
    check(len(groups)==len(bench['records'])==len(catalog.BASE_IDS)*len(ENGINES),'engine coverage')
    check(len(raw)==len(catalog.BASE_IDS) and {g['query_id'] for g in raw}==set(catalog.BASE_IDS),'raw cases')
    for g in raw:
        q = g['query_id']
        attempts = g['attempts']
        check(g['version']==bench['version'] and g['params']==catalog.validate(q,{}),q)
        check(len(attempts)==6 and all(a['status']==a['comparison']=='matched' and a['consistent'] is True
              and a['iteration']==i and a['phase']==('measured' if i else 'warmup')
              and set(a['engines'])==set(ENGINES) for i,a in enumerate(attempts)),q)
        for e in ENGINES:
            r = groups[q,e]
            check(r['version']==g['version'] and r['params']==g['params'],q)
            check(all(a['engines'][e]['status']=='ok' and a['engines'][e]['row_count']==r['rows']==len(ref[q])
                      and a['engines'][e]['result_sha256']==digest(ref[q]) for a in attempts),(q,e,'result digest'))
            check([a['engines'][e]['elapsed_ms'] for a in attempts]==[r['warmup_ms']]+r['times_ms'],q)
            verify_times(r)
    if full:
        verify_acceptance(dr,env,pkg,manifest)
    if probes or full:
        req = dict(version=bench['version'],query_id='Q01',params=catalog.validate('Q01',{}))
        for name,state in [('Q01','matched'),('outage','partial')]:
            response = read(dr/(name+'.json'))
            check(all(response[k]==v for k,v in req.items()),name)
            result = compare(req,response['results'])
            check(response['status']==result['status']==state and
                  response['consistent'] is result['consistent'],name)
            ok = [r for r in response['results'] if r['status']=='ok']
            check(len(response['results'])==3 and len(ok)==(3 if state=='matched' else 2) and
                  all(equal('Q01',r['rows'],ref['Q01']) for r in ok),name)
            check(all(r['elapsed_ms'] is None and r['row_count'] is None
                      for r in response['results'] if r['status']!='ok'),name)
    print(edition,len(raw),'matched queries,',len(groups),'engine summaries')


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('scope',choices=['sample','v1','v2','v3','cluster/sample','cluster/v1','cluster/v2','cluster/v3','team/sample','team/v1','team/v2','team/v3'])
    p.add_argument('--probes',action='store_true',help='Also check the online and outage Q01 responses')
    p.add_argument('--full',action='store_true',help='Check team probes, warehouse counts, graph indexes and web results')
    args = p.parse_args()
    scope = args.scope
    if scope.startswith('team/'):
        team_results(scope.split('/')[1],args.probes,args.full)
    else:
        if args.full or args.probes:
            p.error('--full and --probes require a team scope')
        spark_results(scope)
