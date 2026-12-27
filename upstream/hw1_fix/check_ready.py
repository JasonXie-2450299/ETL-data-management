"""Independent read-back of strict output. Validate keys, attribution, ticket counts and every work's denominator."""
from pathlib import Path
from collections import Counter,defaultdict
import json,csv,hashlib,gzip,concurrent.futures,sys
HERE=Path(__file__).resolve().parent
D=HERE.parent/'数据仓库小组数据包'/'MoviesDW_HW1'
A=D/'warehouse_ready'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def rows(k):
    with (A/(k+'.csv')).open(encoding='utf8',newline='') as f:yield from csv.DictReader(f)
def shard(entry):
    p=A/'reviews'/entry['name']
    assert sha(p)==entry['sha256']
    counts=Counter();sums=Counter();a_counts=Counter()
    with gzip.open(p,'rb') as f:
        for raw in f:
            o=json.loads(raw)
            w=o['work_id']
            a=o['asin']
            assert ED[a]==(w,o['movie_id'],o['edition_id'])
            assert 1<=o['score']<=5 and 0<=o['helpful_votes']<=o['total_votes']
            assert o['total_votes'] or o['helpfulness_ratio'] is None
            assert o['review_time_utc'].endswith('Z') and isinstance(o['text'],str) and isinstance(o['summary'],str)
            a_counts[a]+=1;counts[w]+=1;sums[w]+=o['score']
    assert sum(counts.values())==entry['rows']
    return counts,sums,a_counts
def main():
    if not __debug__:raise RuntimeError('Asserts required')
    metadata=json.loads((D/'integration/checks.json').read_bytes())
    details=json.loads((HERE/'strict_reviews/check.json').read_bytes())
    for name,entry in metadata['exports'].items():
        assert sha(A/(name+'.csv'))==entry['sha256'],name
    movies={r['work_id']:r for r in rows('movies')}
    assert len(movies)==metadata['strict']['works']==details['eligible_work_ids']
    assert all(r['precision']=='year' and not r['release_date'] and r['release_year'].isdigit() and
               r['work_id']=='imdb:'+r['imdb_id'] for r in movies.values())
    assert len(ED)==details['eligible_asins']==metadata['strict']['asins']
    cluster={r['movie_id']:r['work_id'] for r in rows('work_mapping')}
    assert len(cluster)==metadata['strict']['local_clusters']
    for a,(w,m,e) in ED.items():assert w==cluster[m] and w in movies and e=='ed_'+a
    people={r['person_id'] for r in rows('person')}
    assert len(people)==metadata['exports']['person']['rows']
    credits={(r['work_id'],r['person_id'],r['role']) for r in rows('movie_person')}
    assert len(credits)==metadata['exports']['movie_person']['rows']
    assert all(w in movies and p in people and role in ['director','actor','starring'] for w,p,role in credits)
    evidence=set()
    for r in rows('credit_evidence'):
        assert ED[r['asin']][:2]==(r['work_id'],r['movie_id'])
        evidence.add((r['work_id'],r['person_id'],r['role']))
    assert credits==evidence
    genres={(r['work_id'],r['genre']) for r in rows('movie_genre')}
    assert len(genres)==metadata['exports']['movie_genre']['rows'] and all(w in movies and g for w,g in genres)
    cnt=Counter();scores=Counter();ac=Counter()
    with concurrent.futures.ProcessPoolExecutor(max_workers=3) as pool:
        for n,(cs,ss,aa) in enumerate(pool.map(shard,details['parts']),1):
            cnt.update(cs);scores.update(ss);ac.update(aa)
            print('Read back',n,'of',len(details['parts']),flush=True)
    for row in rows('product_edition'):
        assert ac[row['asin']]==int(row['dedup_valid_count'])
    for work,row in movies.items():
        assert cnt[work]==int(row['review_count'])
        if cnt[work]:
            assert abs(scores[work]/cnt[work]-float(row['avg_score']))<=0.00000051,(work,row['avg_score'],scores[work]/cnt[work])
        else:assert not row['avg_score']
    assert sum(cnt.values())==details['unique_logical_ids']==details['unique_source_ids']==metadata['strict']['reviews']
    result=dict(works=len(movies),asins=len(ED),works_with_reviews=len(cnt),products_with_reviews=len(ac),
        verified_review_rows=sum(cnt.values()),distinct_roles=len(credits),people=len(people),genre_links=len(genres),
        no_unlinked_credits=True,all_edition_counts_match=True,all_work_ratings_within_rounding=True,
        unique_logical_ids=details['unique_logical_ids'],checks='passed')
    result['files']={str(p.relative_to(A).as_posix()):sha(p) for p in sorted(A.rglob('*')) if p.is_file() and p.suffix in ('.csv','.gz')}
    (A/'validation.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print('Verified totals',sum(cnt.values()),len(cnt),flush=True)
def read_editions():
    return {r['asin']:(r['work_id'],r['movie_id'],r['edition_id']) for r in rows('product_edition')}
ED=read_editions()
if __name__=='__main__':main()
