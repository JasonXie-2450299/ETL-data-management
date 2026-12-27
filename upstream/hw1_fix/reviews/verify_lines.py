"""Stream valid JSONL positions and independently recheck all duplicate groups against the source package."""
import argparse, gzip, hashlib, json, time, itertools, sys
from pathlib import Path
from contextlib import closing
from read_review import open_db,original,require
from build_review import DEFAULT, FULL, trace, now

def verify(out,full):
    begin=time.monotonic()
    with closing(open_db(out/'reviews.sqlite')) as c:
        refs=dict(c.execute('SELECT record_number,keep_number FROM duplicate'))
        members=set(refs)|set(refs.values())
        originals={}
        count=0
        checks=0
        for rec in c.execute("SELECT * FROM shard WHERE kind='valid' ORDER BY part"):
            pos=0
            with gzip.open(full/rec['part_path'],'rb') as gz:
                idx=c.execute("""SELECT record_number,asin,batch_line+b.valid_offset FROM review_base r
                             JOIN batch b USING(batch_id) WHERE r.quarantined=0 AND record_number BETWEEN ? AND ?
                             ORDER BY record_number""",(rec['first_number'],rec['last_number']))
                for pos,(line,(n,asin,part_line)) in enumerate(zip(gz,idx,strict=True),1):
                    if pos!=part_line or not line.startswith(b'{"record_number":%d,"asin":"%s",'%(n,asin.encode())):
                        raise ValueError(f'Position mismatch in {rec["part_path"]}, line {pos}')
                    if n in members or pos in (1,rec['rows']):
                        fields,body=original(json.loads(line))
                        expected=c.execute('SELECT raw_sha FROM review_base WHERE record_number=?',(n,)).fetchone()[0]
                        require(hashlib.sha256(body).digest()==expected,f'Original content mismatch {n}')
                        checks+=1
                        if n in members:originals[n]=fields
            count+=pos
            require(pos==rec['rows'],'Unexpected row count')
            if rec['part']%5==4:trace('line check',rec['part']+1,'of 50',round(time.monotonic()-begin,1))
        require(count==7849510 and len(originals)==len(members),'missing records')
        for n,k in refs.items():
            require(originals[n]==originals[k],f'Nonidentical duplicate {n}')
        result={'checked_at':now(),'valid_file_line_asin_id_checks':count,'source_byte_sha_checks':checks,
                'duplicate_pairs_eight_raw_fields_equal':len(refs),'members_checked':len(members)}
        (out/'valid_line_checks.json').write_text(json.dumps(result,indent=2),encoding='utf8')
        trace(result)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--out',type=Path,default=DEFAULT)
    ap.add_argument('--full',type=Path,default=FULL)
    a=ap.parse_args()
    verify(a.out,a.full)
