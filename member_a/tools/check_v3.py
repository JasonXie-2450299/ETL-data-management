"""Read back v3 with v2, the original source shards and the review index. No writes."""
import argparse
import csv
import gzip
from itertools import zip_longest
import json
from pathlib import Path
from check_work_lineage import records,signature
from release_base import HOME, GROUP, require, rows, json_data, digest
from release import verify
from restore_pages import recover


def check(old, new, group):
    base = HOME.parent/'results/manifests'
    for key, path in [('v2',old),('v3',new)]:
        verify(path,edition=key,manifest_sha256=digest(base/key/'manifest.json'))
    approved={r['asin']:r['work_id'] for r in rows(new/'rematch_evidence.csv')}
    ed={r['asin']:r for r in rows(new/'product_edition.csv') if r['asin'] in approved}
    require({a:e['work_id'] for a,e in ed.items()}==approved,'inconsistent rematch links')
    affected=set(approved.values())
    index={}
    v3=records(new)
    v2_count=0
    for r in records(old):
        require(next(v3,None)==r, 'v2 representative changed')
        v2_count+=1
        if r['work_id'] in affected:
            index[signature(r)]=(str(r['record_number']),r['asin'])
    seen=set()
    added=0
    with gzip.open(old/'review_lineage.csv.gz') as before, gzip.open(new/'review_lineage.csv.gz') as after:
        head=next(before)
        require(next(after)==head,'lineage columns differ')
        for line in before:
            require(next(after,None)==line,'old lineage was changed')
        for row,line in zip_longest(recover(group,ed),after):
            require(row and line,'incomplete recovered lineage')
            k=signature(row)
            pointer=(str(row['record_number']),row['asin'])
            require(pointer[0] not in seen,'duplicate source number')
            seen.add(pointer[0])
            if k not in index:
                require(next(v3,None)==row,'new review lost or altered')
                index[k]=pointer
                added+=1
            expected=(*pointer,row['work_id'],*index[k])
            require(tuple(next(csv.reader([line.decode('ascii')])))==expected,'incorrect target')
    require(next(v3,None) is None,'unlinked facts')
    meta=json_data(new/'manifest.json')['quality']
    require(added+v2_count==meta['reviews']['review_rows'],'wrong fact total')
    require(len(seen)==meta['enrichment']['pages']['recovered_observations'],'wrong recovery count')
    return dict(previous_facts=v2_count,previous_lineage_unchanged=True,new_sources=len(seen),
                additional_reviews=added,repeated=len(seen)-added,source_products=len(ed),all_links_verified=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--v2',type=Path,default=HOME/'v2')
    p.add_argument('--v3',type=Path,default=HOME/'v3')
    p.add_argument('--group',type=Path,default=GROUP)
    args=p.parse_args()
    print(json.dumps(check(args.v2,args.v3,args.group),indent=2))
