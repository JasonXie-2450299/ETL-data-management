"""Offline verification of the paired Neo4j run. Standard library only."""
import csv
import json
import statistics
import math
from pathlib import Path

def read(folder, name):
    return json.loads((folder / (name+'.json')).read_bytes())

def require(ok, message):
    if not ok:
        raise ValueError(message)

def walk(plan):
    yield plan
    for child in plan.get("children", []):
        yield from walk(child)

def access(tree):
    return [n['operatorType'].split('@')[0]+' '+n['args'].get('Details','')
            for n in walk(tree) if 'Index' in n['operatorType'] or 'Scan' in n['operatorType']]

def summarize(folder):
    meta=read(folder, "environment")
    before=read(folder, "graph_qa")
    after=read(folder, "graph_after")
    require(before["passed"] and after["passed"] and all(before[k]==after[k] for k in
            ("nodes","relationships","release_record")), "graph QA differs")
    require(before["nodes"]["Review"]["observed"]==1291792 and before["nodes"]["Movie"]["observed"]==15578
            and len(before["relationships"])==9,"expected v1 release")
    qids=[f'Q{i:02d}' for i in range(1,15)]
    out={q:dict(query=q) for q in qids}
    ids=set()
    for phase in ("baseline","optimized"):
        prof=read(folder, phase+"_profile")
        require(sorted(prof)==qids,phase)
        require(meta[phase]["release"]["fingerprint"]==meta['fingerprint']==before["release_record"]["observed"]["fingerprint"], "fingerprint")
        idx=meta[phase]['indexes']
        require(len(idx)==(13 if phase=="baseline" else 19) and all(x['state']=='ONLINE' for x in idx),phase)
        for suffix in ('','_repeat'):
            key=phase+suffix
            run=read(folder,key)
            require(run['phase']==phase and run['pair_id']==meta['pair_id'] and run['fingerprint']==meta['fingerprint']
                    and run['version']==meta['version']=='movies-v1' and run['reference_matched'],key)
            require(run['run_id'] not in ids and sorted(run['explain'])==qids and sorted(run['attempts'])==qids,key)
            ids.add(run['run_id'])
            require([r['query_id'] for r in run['records']]==qids,key)
            require(set(run['indexes'])=={x['name'] for x in idx if x['type']!='LOOKUP' and not x['owningConstraint']},key)
            for rec in run['records']:
                q=rec["query_id"]
                row=out[q]
                times=rec['elapsed_ms']
                attempts=run['attempts'][q]
                require(len(times)==5 and len(attempts)==6 and [a['elapsed_ms'] for a in attempts[1:]]==times,q)
                require(all(math.isfinite(x) and x>0 for x in times),q)
                require(round(statistics.median(times),3)==rec['median_ms'] and
                        round(statistics.fmean(times),3)==rec['mean_ms'] and
                        min(times)==rec['min_ms'] and max(times)==rec['max_ms'],q)
                for k in ('params','rows','result_sha256'):
                    require(row.setdefault(k,rec[k])==rec[k],f'{q} inconsistent {k}')
                require(all(a['rows']==row['rows'] and a['result_sha256']==row['result_sha256'] for a in attempts),q)
                row[key+'_ms']=rec['median_ms']
                row[key+'_range']=[min(times),max(times)]
                if not suffix:
                    tree=prof[q]['plan']
                    hits=sum(t['dbHits'] for t in walk(tree))
                    require(hits==prof[q]['db_hits'] and prof[q]['rows']==row['rows']==tree['rows'],q)
                    row[phase+'_hits']=hits
                    row[phase+'_access']=access(tree)
    for q,r in out.items():
        r['speedup']=round(r['baseline_ms']/r['optimized_ms'],4)
        r['repeat_speedup']=round(r['baseline_repeat_ms']/r['optimized_repeat_ms'],4)
        r['hit_reduction_pct']=round(100*(1-r['optimized_hits']/r['baseline_hits']),3) if r['baseline_hits'] else None
    if (folder/"reference_digests.json").is_file():
        hashes=read(folder,"reference_digests")
        require(all(out[q]['result_sha256']==hashes[q] for q in qids),"openGauss reference mismatch")
    if (folder/"q06_followup.json").is_file():
        extra=read(folder,"q06_followup")
        require(extra["all_matched"] and extra["pair_id"]==meta["pair_id"] and
                extra["params"]==out["Q06"]["params"] and extra["rows"]==out["Q06"]["rows"],"Q06 parameters")
        for k in ("default","scan_genre"):
            rec=extra["results"][k]
            require(len(rec["measured_ms"])==10 and len(rec["warmup_ms"])==2 and
                    statistics.median(rec["measured_ms"])==rec["median_ms"] and
                    sum(op["dbHits"] for op in walk(rec["plan"]))==rec["hits"],"Q06 extra test")
    return list(out.values())

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path,nargs='?',default=Path(__file__).resolve().parent)
    p.add_argument('--write',action='store_true')
    args=p.parse_args()
    data=summarize(args.folder)
    if args.write:
        (args.folder/'comparison.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        fields=['query','rows','baseline_ms','optimized_ms','speedup','baseline_repeat_ms','optimized_repeat_ms',
                'repeat_speedup','baseline_hits','optimized_hits','hit_reduction_pct','result_sha256']
        with (args.folder/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore')
            writer.writeheader()
            writer.writerows(data)
    else:
        require(read(args.folder,'comparison')==data,'comparison mismatch')
    print('PASS: 14 queries, 4 runs, 336 answers, 28 PROFILEs and 56 EXPLAINs')
    for r in data:
        print(*(r[k] for k in ('query','baseline_ms','optimized_ms','speedup','repeat_speedup','baseline_hits','optimized_hits')))
