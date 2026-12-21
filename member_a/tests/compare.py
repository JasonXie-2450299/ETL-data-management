"""Compare the ordered results, keys and types from the control load with the optimized warehouse."""
import hashlib,json,math
from pathlib import Path
from itertools import zip_longest

ROOT=Path(__file__).resolve().parents[1]
out=ROOT/'results'
def read(path):
    return json.loads(path.read_bytes())
def fingerprint(rows):
    return hashlib.sha256(json.dumps(rows,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def match(a,b):
    if not isinstance(a,dict) or not isinstance(b,dict) or a.keys()!=b.keys():return False
    for k,v in a.items():
        w=b[k]
        if type(v)!=type(w):return False
        if isinstance(v,float):
            if not math.isclose(v,w,abs_tol=1e-6,rel_tol=1e-9):return False
        elif v!=w:return False
    return True
def compare(edition):
    og,local=[out/e/edition for e in ['opengauss','sqlite']]
    qa,control=[read(p/'qa.json') for p in [og,local]]
    a,b=[read(p/'reference_results.json') for p in [og,local]]
    assert qa['status']==control['status']=='passed'
    assert qa['release']['source_hash']==control['release']['source_hash']
    assert qa['release']['version_id']==control['release']['version_id']
    assert qa['counts']==control['counts'] and qa['tests']==control['tests']
    bench={q['query_id']:q for q in read(og/'benchmarks.json')['records']}
    assert a.keys()==b.keys()==bench.keys() and len(a)==14
    evidence={}
    for qid,rows in a.items():
        assert qa['queries'][qid]['params']==control['queries'][qid]['params']==bench[qid]['params']
        assert fingerprint(rows)==bench[qid]['result_sha256'],qid
        mismatch=next((i for i,(left,right) in enumerate(zip_longest(rows,b[qid]),1) if not match(left,right)),None)
        evidence[qid]={'rows':len(rows),'reference_rows':len(b[qid]),'matched':mismatch is None,
                       'first_different_row':mismatch,'opengauss_sha256':fingerprint(rows),'sqlite_sha256':fingerprint(b[qid])}
        if mismatch:print(edition,qid,mismatch,rows[mismatch-1:mismatch],b[qid][mismatch-1:mismatch])
    return dict(version=qa['release']['version_id'],load_sha256=qa['release']['source_hash'],
                matched=sum(e['matched'] for e in evidence.values()),queries=evidence)
report={e:compare(e) for e in ('sample','v1')}
(out/'comparison_reference.json').write_text(json.dumps(report,indent=2),encoding='utf8')
print({k:v['matched'] for k,v in report.items()})
assert all(r['matched']==14 for r in report.values())
