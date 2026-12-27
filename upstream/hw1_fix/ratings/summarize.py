"""Build ratings only from reread, unique, eligible records. Reconcile with independent ASIN counts."""
from export import DEFAULT,HERE,connect,sha,read,trace,require,utc,dump,source,VERSION
from contextlib import closing
from collections import Counter
from pathlib import Path
import csv,datetime,time,argparse,json,gzip

def check(base=DEFAULT):
    base=base.resolve()
    out=base/'analysis'
    evidence=read(out/'checks/source.json')
    require(evidence['inputs']['films']==sha(base/'film_layer/films.sqlite'),'film version mismatch')
    require(evidence['inputs']['reviews']==sha(base/'review_layer/reviews.sqlite'),'review version mismatch')
    with closing(connect(base)) as db:
        movie_ids=[x[0] for x in db.execute('SELECT movie_id FROM film.movie ORDER BY movie_id')]
        source_sha=source(db)
        target={r[0]:r[1:] for r in db.execute('''SELECT t.asin,t.edition_id,t.movie_id,s.dedup_valid_count,
                    s.dedup_avg_score,s.valid_count,s.quarantine_count FROM target t JOIN asin_stats s USING(asin)''')}
        drops={r[0] for r in db.execute('SELECT record_number FROM duplicate')}
        outside=db.execute('SELECT sum(dedup_valid_count) FROM asin_stats').fetchone()[0]
        require(len(movie_ids)==32722 and len(target)==38179,'universe')
    ratings={mid:[0,0.0,None,None] for mid in movie_ids}
    by_asin={a:[0,0.0] for a in target}
    logical=set()
    prev=0
    valid_count=0
    zero_votes=0
    started=time.monotonic()
    require(len(evidence['parts'])==10,'Missing files')
    require({p.name for p in (out/'movie_reviews').glob('*.jsonl.gz')}=={Path(m['file']).name for m in evidence['parts']},'Unexpected files')
    for i,m in enumerate(evidence['parts']):
        path=out/m['file']
        require(m['part']==i and m['input_id']==evidence['input_id'] and sha(path)==m['sha256'],m['file'])
        rows=0
        with gzip.open(path,'rb') as f:
            for line in f:
                r=json.loads(line)
                n=r['record_number']
                a=r['asin']
                mid=r['movie_id']
                ed,mapped=target[a][:2]
                require(mid==mapped and r['edition_id']==ed and n>prev and n not in drops,('eligibility',n))
                prev=n
                require(r['source_review_id']==source_sha+':'+str(n),'source ID')
                lid=r['logical_review_id']
                require(lid.startswith('L:'),'logical key')
                key=bytes.fromhex(lid[2:]) if len(lid)==66 else lid
                require(key not in logical,('duplicate fact',n))
                logical.add(key)
                ts=r['time_unix']
                require(r['review_time_utc']==datetime.datetime.fromtimestamp(ts,datetime.timezone.utc).isoformat().replace('+00:00','Z'),('timestamp',n))
                h,t=r['helpful_votes'],r['total_votes']
                require(0<=h<=t and r['helpfulness_ratio']==(h/t if t else None),('helpfulness',n))
                score=r['score']
                require(1<=score<=5 and isinstance(r['text'],str) and isinstance(r['summary'],str),n)
                require(i*5<=r['source_part']<i*5+5 and r['source_line']>=1,('source part',n))
                by_asin[a][0]+=1
                by_asin[a][1]+=score
                v=ratings[mid]
                v[0]+=1
                v[1]+=score
                if v[2] is None or (ts,n)<(v[2],v[3]):v[2:]=[ts,n]
                rows+=1
                zero_votes+=t==0
        require(rows==m['rows'],path.name)
        valid_count+=rows
        trace('rechecked',path.name,rows,round(time.monotonic()-started,1),'s')
    for a,(_ed,_mid,expected,av,raw_count,iso) in target.items():
        nr,sc=by_asin[a]
        require(nr==expected and ((nr==0 and av is None) or (nr and abs(av-sc/nr)<1e-10)),('ASIN count/average',a))
    require(len(logical)==valid_count==1809061,'fact count')
    del logical
    tmp=out/'movie_ratings.writing'
    with tmp.open('w',encoding='utf8',newline='') as f:
        w=csv.writer(f)
        w.writerow(['movie_id','review_count','avg_score','earliest_review_time','earliest_record_number'])
        for mid,(n,score,ts,ref) in ratings.items():
            w.writerow([mid,n,score/n if n else None,time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime(ts)) if ts is not None else None,ref])
    with tmp.open(encoding='utf8',newline='') as f:
        for row,mid in zip(csv.DictReader(f),movie_ids,strict=True):
            n,score,ts,ref=ratings[mid]
            require(row['movie_id']==mid and int(row['review_count'])==n,mid)
            if not n:require(not any(list(row.values())[2:]),mid)
            else:
                require(float(row['avg_score'])==score/n and int(row['earliest_record_number'])==ref,mid)
                require(int(datetime.datetime.fromisoformat(row['earliest_review_time']).timestamp())==ts,mid)
    csvpath=out/'movie_ratings.csv'
    tmp.replace(csvpath)
    report=dict(checked_at=utc(),version=VERSION,applied_inputs=evidence['inputs'],
      single_movie_asins=len(target),all_movie_clusters=len(movie_ids),
      clusters_with_reviews=sum(v[0]>0 for v in ratings.values()),
      clusters_without_reviews=sum(v[0]==0 for v in ratings.values()),
      asins_without_reviews=sum(v[0]==0 for v in by_asin.values()),
      valid_before_dedupe=sum(t[4] for t in target.values()),
      excluded_exact_duplicates=sum(t[4]-t[2] for t in target.values()),
      excluded_quarantined_source_fragments=sum(t[5] for t in target.values()),
      excluded_unmapped_or_non_single_strict_records=outside-valid_count,
      final_unique_facts=valid_count,zero_vote_ratio_null=zero_votes,
      final_score_total=sum(v[1] for v in ratings.values()),
      film_rating_denominator_total=sum(v[0] for v in ratings.values()),
      part_rows=[m['rows'] for m in evidence['parts']],
      total_fact_bytes=sum(m['bytes'] for m in evidence['parts']),
      movie_ratings_sha256=sha(csvpath),tests=['strict_record_number_order','no_duplicate_logical_review_ids',
          'all_eligible_single_edition_links','no_duplicate_record_numbers_from_task8',
          'all_asin_score_and_count_reconciled','full_timestamp_and_vote_checks',
          'all_movie_ids_in_csv','rating_earliest_time_and_source','null_statistics_for_empty_clusters'])
    dump(out/'analysis_audit.json',report)
    trace(report)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--base',type=Path,default=DEFAULT)
    check(p.parse_args().base)
