"""Verify every logical review plus the full product/film aggregates. Preserve all HP reviews."""
from release_base import *
import datetime
def valid_row(row,editions):
    a=row['asin']
    require(editions[a][:3]==(row['work_id'],row['movie_id'],row['edition_id']),a)
    h,t=row['helpful_votes'],row['total_votes']
    require(0<=h<=t and 1<=row['score']<=5,a)
    require((row['helpfulness_ratio'] is None if t==0 else abs(row['helpfulness_ratio']-h/t)<1e-12),a)
    require(row['review_time_utc']==datetime.datetime.fromtimestamp(row['time_unix'],datetime.timezone.utc).isoformat().replace('+00:00','Z'),a)
    require(isinstance(row['text'],str) and isinstance(row['summary'],str),a)
def run():
    ed={r['asin']:(r['work_id'],r['movie_id'],r['edition_id'],int(r['dedup_valid_count']),r['dedup_avg_score']) for r in rows(V1/'product_edition.csv')}
    works={r['work_id']:(int(r['review_count']),r['avg_score']) for r in rows(V1/'movies.csv')}
    src_hash=json_data(FULL/'audit/review_source.json')['source_sha256']
    log_ids=set(); source_nos=bytearray(7911697)
    by_asin=Counter();byscore=Counter(); movies=Counter();scores=Counter()
    part_counts={};hp_total=0
    dest=SAMPLE/'reviews'/'part-000.jsonl.gz'
    with dest.with_suffix('.tmp').open('wb') as sink, gzip.GzipFile(filename='',mode='wb',fileobj=sink,compresslevel=3,mtime=0) as small:
        for part in sorted((V1/'reviews').glob('part-*.jsonl.gz')):
            count=0
            with gzip.open(part) as stream:
                for line in stream:
                    row=json.loads(line);valid_row(row,ed)
                    n=row['record_number']; logical=row['logical_review_id']
                    require(1<=n<len(source_nos) and not source_nos[n] and row['source_review_id']==f'{src_hash}:{n}',n)
                    require(logical and logical not in log_ids,n)
                    source_nos[n]=1;log_ids.add(logical)
                    a,w=row['asin'],row['work_id']
                    by_asin[a]+=1;byscore[a]+=row['score'];movies[w]+=1;scores[w]+=row['score']
                    if w in HP:small.write(line);hp_total+=1
                    count+=1
            part_counts[part.name]=count
            print(part.name,count,hp_total,flush=True)
    dest.with_suffix('.tmp').replace(dest)
    def close(n,v,score):
        return (v=='' if not n else abs(score/n-float(v))<=0.00000051)
    for a,(_,_,_,n,v) in ed.items():
        require(n==by_asin[a] and close(n,v,byscore[a]),a)
    for w,(n,v) in works.items():
        require(n==movies[w] and close(n,v,scores[w]),w)
    require(len(log_ids)==sum(movies.values())==sum(by_asin.values())==1291792,'total reviews')
    require(hp_total==sum(works[w][0] for w in HP)==8285,'sample reviews')
    with gzip.open(dest) as f:
        require(sum(1 for _ in f)==hp_total,'sample read-back')
    print('All review, UTC, vote, key and aggregate checks passed.',flush=True)
    for path in [V1,SAMPLE]:
        record=dict(review_rows=len(log_ids),unique_source_ids=sum(source_nos),unique_logical_ids=len(log_ids),by_part=part_counts,works_with_reviews=len(movies),products_with_reviews=len(by_asin))
        if path==SAMPLE:
            record=dict(review_rows=hp_total,unique_source_ids=hp_total,unique_logical_ids=hp_total,by_part={dest.name:hp_total},
                        works_with_reviews=sum(w in movies for w in HP),products_with_reviews=sum(a in by_asin for a in ed if ed[a][0] in HP))
        write_json(path/'review_checks.json',record|dict(utc='passed',helpfulness='passed',score='passed',aggregates='passed',exact_keys='passed'))
if __name__=='__main__':run()
