"""Independent count check using the original per-ASIN review inventory."""
from export import HERE,HW,DEST,lookup,verify,digest
import csv,json

def check():
    current=json.loads((HERE/'check.json').read_bytes())
    known=lookup()
    counts=HW.parent/'MoviesDW_Full'/'audit/asin_counts.csv'
    with counts.open(encoding='utf-8-sig',newline='') as f:
        expected={r['asin']:int(r['dedup_valid_count']) for r in csv.DictReader(f) if r['asin'] in known}
    verify(expected.keys()==known.keys(),'ASIN inventory drift')
    verify(sorted(k for k,v in expected.items() if v==0)==current['missing_eligible_asins'],'Zero-count set mismatch')
    num=sum(expected.values())
    films=len({known[k][1] for k,n in expected.items() if n})
    verify(num==current['rows'] and films==current['work_ids_with_reviews'],'deduplicated total or film coverage mismatch')
    verify({x.name for x in DEST.iterdir()}=={r['name'] for r in current['parts']},'Extra or missing shard')
    for part in current['parts']:
        verify(digest(DEST/part['name'])==part['sha256'],part['name'])
    current['independent_check']={'source':'MoviesDW_Full/audit/asin_counts.csv','sha256':digest(counts),
        'aggregated_dedup_valid_count':num,'asins_with_no_eligible_reviews':sum(n==0 for n in expected.values()),
        'matching_work_ids_with_reviews':films,'published_shards_verified':len(current['parts'])}
    (HERE/'check.json').write_text(json.dumps(current,indent=2,ensure_ascii=False),encoding='utf-8')
    print(current['independent_check'])
if __name__=='__main__':check()
