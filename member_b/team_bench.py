"""End-to-end contract test and per-engine measurement through the team's actual API."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import time
from uuid import uuid4
from urllib.request import Request, urlopen

from common import A,B,VERSIONS,catalog,check,compare,digest,elapsed,equal,read,save,summarize
from fastapi_adapter import ENGINES


def request(url, payload=None):
    data = None if payload is None else json.dumps(payload).encode('utf8')
    req = Request(url,data=data,headers={'Content-Type':'application/json'})
    with urlopen(req, timeout=120) as res:
        return json.load(res)


def group(call, req, expected=None):
    attempts, tags = [], {k:[] for k in ENGINES}
    reference = expected
    for i in range(6):
        t = time.perf_counter_ns()
        entry = dict(iteration=i,phase='warmup' if not i else 'measured',engines={})
        attempts.append(entry)
        try:
            response = call(req)
            entry['http_ms'] = elapsed(t)
            check(all(response[k]==v for k,v in req.items()),'Response scope changed')
            verified = compare(req,response['results'])
            entry.update(comparison=verified['status'],consistent=verified['consistent'],
                         difference=verified['difference'])
            check(response.get('status')==verified['status'] and
                  response.get('consistent') is verified['consistent'],'Invalid comparison state')
            for r in verified['results']:
                if r['engine'] in ENGINES:
                    state = {k:r[k] for k in ('status','row_count','elapsed_ms','error')}
                    if r['status']=='ok':
                        state['result_sha256'] = digest(r['rows'])
                    entry['engines'][r['engine']] = state
            check(response.get('status')=='matched' and response.get('consistent') is True and
                  verified['status']=='matched',f"{verified['status']} {verified['difference']}")
            for r in verified['results']:
                if r['engine'] not in ENGINES:
                    continue
                if reference is None:
                    reference = r['rows']
                check(equal(req['query_id'],reference,r['rows']),'Cross-run or reference mismatch')
                tags[r['engine']].append(r['elapsed_ms'])
            entry['status'] = 'matched'
        except Exception as err:
            entry.update(status='failed',http_ms=elapsed(t),
                         reason=str(err)[:220] if isinstance(err,ValueError) else type(err).__name__)
    if any(row['status']!='matched' for row in attempts):
        return attempts, []
    return attempts,[dict(engine=e,**req,rows=len(reference),warmup_ms=times[0],
                          **summarize(times[1:])) for e,times in tags.items()]


def check_history(data, web):
    """Only the published run can supply the three columns, even with local history."""
    check(web['version']==data['version'] and web['rejected']==web['file_errors']==0,
          'Wrong page version or rejected records')
    check(data.get('all_defaults_matched') and data['run_id'] and not data['failures'],'Incomplete team run')
    keys = {(q,e) for q in catalog.BASE_IDS for e in ENGINES}
    actual = [r for r in web['records'] if r['source']=='exchange' and r['run_id']==data['run_id']
              and r['phase']==data['phase']]
    fields = ('version','params','median_ms','mean_ms','runs')
    def keyed(rows):
        entries = {(r['query_id'],r['engine']):[r[k] for k in fields] for r in rows}
        check(set(entries)==keys and len(entries)==len(rows),'Missing or duplicate published rows')
        return entries
    check(keyed(actual)==keyed(data['records']),'Displayed benchmarks differ from this run')
    return dict(version=data['version'],run_id=data['run_id'],phase=data['phase'],
                exchange_matches=len(actual),local_history=sum(r['source']=='local' for r in web['records']),
                rejected=web['rejected'],file_errors=web['file_errors'])


def probe(base, edition, name):
    """Capture a live Q01 response without starting or stopping any services."""
    if name=='history':
        out = B/'results/team'/edition
        data = read(out/'benchmarks.json')
        check(data['version']==VERSIONS[edition],'Wrong edition')
        with urlopen(base+'/',timeout=20) as res:
            check(res.status==200 and res.read(),'Missing homepage')
        result = check_history(data,request(base+'/api/benchmarks'))
        save(out/'page_qa.json',dict(result,homepage_status=200))
        print(edition,data['run_id'],result['exchange_matches'],'verified page records')
        return
    req = dict(version=VERSIONS[edition],query_id='Q01',params=catalog.validate('Q01',{}))
    response = request(base+'/api/query',req)
    check(all(response[k]==v for k,v in req.items()),'Unexpected probe parameters')
    verified = compare(req,response['results'])
    expected = 'matched' if name=='Q01' else 'partial'
    check(verified['status']==response['status']==expected and
          verified['consistent'] is response['consistent'],'Unexpected probe status')
    rows = read(A/'results/opengauss'/edition/'reference_results.json')['Q01']
    check(len(response['results'])==3 and
          sum(r['status']=='ok' for r in response['results'])==(3 if name=='Q01' else 2),'Probe engine count')
    for r in response['results']:
        if r['status']=='ok':
            check(equal('Q01',r['rows'],rows),'Probe reference mismatch')
        else:
            check(r['elapsed_ms'] is None and r['row_count'] is None,'Missing engine must have null metrics')
    save(B/'results/team'/edition/(name+'.json'),response)
    print(edition,name,expected)


def execute(base, edition, config, cases, custom=False):
    version = VERSIONS[edition]
    phase = config.get('phase')
    check(phase in ('baseline','optimized'),'Set phase to baseline or optimized for the actual deployment')
    run_id = f'team-{edition}-{uuid4().hex}'
    fields = (*ENGINES,'hardware','cache')
    check(all(config.get(k) for k in fields),'Record hardware, cache and all engine configurations')
    config = {k:config[k] for k in fields}
    cat = request(base+'/api/catalog')
    check(cat['version']==version and cat['mode']=='compare','Wrong API version or no comparison')
    check({q['id'] for q in cat['queries']}>=set(cases),'Queries missing in API')
    pkg = next(p for p in read(A/'deliverables/release_verification.json')['packages'] if p['edition']==edition)
    qa = read(A/'results/manifests'/edition/'manifest.json')['quality']
    counts = dict(movies=qa['works'],products=qa['products'],reviews=pkg['reviews'])
    check(all(cat['stats'].get(k)==v for k,v in counts.items()),'API release counts differ from the manifest')
    out = B/'results/team'/edition
    if custom:
        out = out/'custom'
    ref = read(A/'results/opengauss'/edition/'reference_results.json')
    if 'Q15' in cases:
        ref['Q15'] = read(B/'results'/edition/'positive.json')
    if 'Q16' in cases:
        check(edition=='v3','Q16 requires a movies-v3 team run')
        dates = read(A/'results/opengauss'/edition/'release_dates.json')
    raw, records, failures = [], [], []
    started = datetime.now(timezone.utc).isoformat()
    run = dict(run_id=run_id,phase=phase,started_utc=started)
    save(out/'environment.json',dict(**run,api_counts=counts,manifest_sha256=pkg['manifest_sha256'],
         timer='Per-engine query submission until last result fetched. Exclude setup, normalization and HTTP.',
         configuration=config,warmup=1,repeats=5,version=version))
    for qid,p in cases.items():
        params = catalog.validate(qid,p)
        req = dict(version=version,query_id=qid,params=params)
        defaults = catalog.validate(qid,{})
        if qid=='Q16':
            expected = dates[params['grain']] if params['year']==defaults['year'] else None
        else:
            expected = ref[qid] if params==defaults else None
        attempts, rows = group(lambda r:request(base+'/api/query',r),req,expected)
        raw.append(dict(**req,**run,attempts=attempts))
        records.extend(rows)
        if not rows:
            failures.append(req)
        save(out/'raw.json',raw)
        print(qid, 'matched' if rows else 'failed',flush=True)
    full = set(cases)==set(catalog.BASE_IDS) and all(catalog.validate(q,p)==catalog.validate(q,{})
                                                for q,p in cases.items())
    complete = full and not failures and len(records)==len(catalog.BASE_IDS)*len(ENGINES)
    summary = dict(version=version,**run,records=records,failures=failures,all_defaults_matched=complete)
    save(out/'benchmarks.json',summary)
    # The page groups by source, run_id and phase. Never fill a gap from local history.
    save(out/'exchange.json',dict(summary,records=records if complete else []))
    check(not failures,'Failed groups excluded, see raw.json')


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('edition',choices=['sample','v1','v2','v3'])
    p.add_argument('--base',default='http://127.0.0.1:8781')
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument('--config',type=Path)
    action.add_argument('--probe',choices=['Q01','outage','history'])
    p.add_argument('--cases',type=Path)
    args = p.parse_args()
    if args.probe:
        if args.cases:
            p.error('--probe does not use --cases')
        probe(args.base.rstrip('/'),args.edition,args.probe)
        raise SystemExit(0)
    cases = read(args.cases) if args.cases else {q:{} for q in catalog.BASE_IDS}
    check(isinstance(cases,dict) and cases,'Empty cases')
    execute(args.base.rstrip('/'),args.edition,read(args.config),cases,custom=args.cases is not None)
