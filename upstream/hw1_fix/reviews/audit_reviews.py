"""Publish views, verify all quarantined source records and identify split profiles."""
from pathlib import Path
from build_review import ARCHIVE,ROOT,HERE,DEFAULT,FULL,read,sha,now,ensure,trace
from read_review import original,FIELDS,get_review
import sqlite3,json,argparse,hashlib,gzip

def audit(out):
    dbfile=out/'reviews.sqlite'
    db=sqlite3.connect(dbfile)
    db.row_factory=sqlite3.Row
    meta=dict(db.execute('SELECT * FROM metadata'))
    ensure(meta.get('verified')=='253059','Unverified build')
    db.executescript((HERE/'review_views.sql').read_text(encoding='utf8'))
    samples=[]
    fragments={}
    count=0
    info=read(FULL/'audit/review_source.json')
    for part in read(FULL/'audit/review_parts.json'):
        rows=db.execute('''SELECT record_number,raw_sha,batch_line+b.quarantine_offset AS part_line,asin
            FROM review_base JOIN batch b USING(batch_id) WHERE quarantined=1 AND record_number BETWEEN ? AND ? ORDER BY record_number''',(part['first'],part['last']))
        f=FULL/f"reviews/quarantine/part-{part['part']:03}.jsonl.gz"
        with gzip.open(f,'rb') as data:
            last=None
            for line,(raw,row) in enumerate(zip(data,rows,strict=True),1):
                x=json.loads(raw)
                count+=1
                n=x['record_number']
                fields,body=original(x)
                ensure(n==row['record_number'] and line==row['part_line'] and row['asin']==fields.get('product/productId'),'quarantine pointer')
                ensure(hashlib.sha256(body).digest()==row['raw_sha'],'quarantine sha')
                if not row['asin']:
                    ensure(n-1==last['record_number'] and tuple(last['raw_fields'])==FIELDS[:3] and tuple(fields)==FIELDS[3:],'field complement')
                    gap=x['uncompressed_byte_start']-last['uncompressed_byte_end']
                    ensure(gap==1 and x['start_line']==last['end_line']+2,'fragment gap')
                    samples.append((n-1,n,last['start_line'],x['end_line'],last['uncompressed_byte_start'],x['uncompressed_byte_end'],gap,
                          '前片段止于显示名，后片段首行无字段标签且恰含剩余五项。原分隔字节缺失，仅重组逻辑视图。','quarantine_candidate'))
                last=x
    ensure(len(samples)==12 and count==62186,'split accounting')
    with db:
        db.executemany('INSERT OR REPLACE INTO split_candidate VALUES(?,?,?,?,?,?,?,?,?)',samples)
    stats=dict(db.execute('''SELECT count(*) AS source_rows,sum(quarantined) AS quarantined_rows,
         sum(1-quarantined) AS valid_rows,count(asin) AS rows_with_asin,
         sum(asin IS NULL) AS no_asin,sum(reviewer_id IS NULL) AS no_user,
         sum(helpful_votes>total_votes) AS invalid_votes,
         sum(total_votes=0 AND helpful_votes=0) AS zero_zero_votes,
         sum(quarantined=0 AND (total_votes<0 OR helpful_votes>total_votes OR helpful_votes<0)) AS valid_illegal_votes,
         sum(quarantined=0 AND (score<1 OR score>5 OR score IS NULL)) AS valid_illegal_scores,
         sum(quarantined=0 AND review_time_unix IS NULL) AS valid_missing_time,
         datetime(min(review_time_unix),'unixepoch') AS first_utc,datetime(max(review_time_unix),'unixepoch') AS last_utc
         FROM review_base''').fetchone())
    stats.update(dict(db.execute('''SELECT count(*) AS asin_count,sum(exact_duplicates) AS duplicates,
            sum(dedup_valid_count) AS dedup_valid_reviews FROM asin_stats''').fetchone()))
    stats.update(dict(db.execute('''SELECT count(DISTINCT keep_number) AS duplicate_groups FROM duplicate''').fetchone()))
    stats.update(users=int(meta['users']),valid_users=int(meta['valid_users']),split_pairs=len(samples),
                 reconstructed_reviews=stats['source_rows']-len(samples),quarantine_after_reassembly=count-len(samples))
    ensure(stats['valid_illegal_scores']==stats['valid_missing_time']==stats['valid_illegal_votes']==0,'quality')
    ensure(stats['source_rows']==stats['valid_rows']+count and stats['valid_rows']-stats['duplicates']==stats['dedup_valid_reviews'],'counts')
    ensure(stats['reconstructed_reviews']==info['reference_comparison']['records']['expected'],'reference check')
    ensure(stats['users']==info['reference_comparison']['users']['expected'],'users')
    ensure(db.execute("SELECT count(*) FROM review_reassembled WHERE record_number IN (%s) AND status='quarantine_candidate'"%
           ','.join(str(x[0]) for x in samples)).fetchone()[0]==12,'reassembly')
    dupe=db.execute('SELECT record_number,keep_number FROM duplicate ORDER BY record_number LIMIT 1').fetchone()
    ids=[1,415,samples[0][0],samples[0][1],dupe[0],dupe[1]]
    runs=[dict(r) for r in db.execute('SELECT * FROM etl_run ORDER BY run_id')]
    db.close()
    checks=[]
    for n in ids:
        item=get_review(n,dbfile,FULL,ROOT/'task1' if ARCHIVE else None)
        ensure(item['raw_bytes_match'],f'raw hash failed {n}')
        if n in samples[0][:2]:ensure(len(item['boundary_repair_candidate']['fields'])==8,'partial repair')
        checks.append({'record_number':n,'status':item['status'],'original_location':item['original_location'],
                       'raw_sha256':item['raw_record_sha256'],'lineage_rules':len(item['lineage'])})
    summary=dict(audited_utc=now(),statistics=stats,metadata=meta,etl_runs=runs,
       quarantine_hash_and_locator_checks=count,source_probes=checks,task1_probes=ARCHIVE,split_pairs=[{'head':s[0],'tail':s[1]} for s in samples])
    (out/'review_audit.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    trace(stats)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,default=DEFAULT)
    audit(p.parse_args().out)
