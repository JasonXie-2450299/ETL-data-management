"""End-to-end contract test and per-engine measurement through the team's actual API."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import time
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


def execute(base, edition, config, cases):
    version = VERSIONS[edition]
    check(all(config.get(k) for k in (*ENGINES,'hardware','cache')),'Record hardware, cache and all engine configurations')
    cat = request(base+'/api/catalog')
    check(cat['version']==version and cat['mode']=='compare','Wrong API version or no comparison')
    check({q['id'] for q in cat['queries']}>=set(cases),'Queries missing in API')
    out = B/'results/team'/edition
    ref = read(A/'results/opengauss'/edition/'reference_results.json')
    raw, records, failures = [], [], []
    save(out/'environment.json',dict(started_utc=datetime.now(timezone.utc).isoformat(),
         configuration=config,warmup=1,repeats=5,version=version))
    for qid,p in cases.items():
        params = catalog.validate(qid,p)
        req = dict(version=version,query_id=qid,params=params)
        expected = ref[qid] if params==catalog.validate(qid,{}) else None
        attempts, rows = group(lambda r:request(base+'/api/query',r),req,expected)
        raw.append(dict(**req,attempts=attempts))
        records.extend(rows)
        if not rows:
            failures.append(req)
        save(out/'raw.json',raw)
        print(qid, 'matched' if rows else 'failed',flush=True)
    save(out/'benchmarks.json',dict(version=version,records=records,failures=failures))
    # A's existing local records are loaded separately by Service.benchmarks().
    save(out/'exchange.json',dict(version=version,records=[r for r in records if r['engine']!='opengauss']))
    check(not failures,'Failed groups excluded, see raw.json')


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('edition',choices=['sample','v1'])
    p.add_argument('--base',default='http://127.0.0.1:8781')
    p.add_argument('--config',type=Path,required=True)
    p.add_argument('--cases',type=Path)
    args = p.parse_args()
    cases = read(args.cases) if args.cases else {q:{} for q in catalog.BY_ID}
    check(isinstance(cases,dict) and cases,'Empty cases')
    execute(args.base.rstrip('/'),args.edition,read(args.config),cases)
