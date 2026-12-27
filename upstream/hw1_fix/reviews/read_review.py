"""Offline source and field lookup. Python 3.11+. Keep MoviesDW_Full beside MoviesDW_HW1."""
from pathlib import Path
import argparse,base64,gzip,hashlib,itertools,json,sqlite3,sys
from contextlib import closing

HERE=Path(__file__).resolve().parent
FULL=HERE.parent.parent/'MoviesDW_Full'
FIELDS=('product/productId','review/userId','review/profileName','review/helpfulness',
        'review/score','review/time','review/summary','review/text')
def require(ok,why):
    if not ok:raise ValueError(why)
def open_db(db):
    c=sqlite3.connect(db.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    c.row_factory=sqlite3.Row
    return c
def original(r):
    if 'raw_fields' in r:
        return r['raw_fields'],base64.b64decode(r['raw_record_base64'])
    values=(r['asin'],r['user_id'],r['profile_name'],r['helpfulness'],
            r.get('score_raw',str(r['score'])),r.get('time_raw',str(r['time_unix'])),r['summary'],r['text'])
    raw=dict(zip(FIELDS,values))
    return raw,''.join(f'{k}: {v}\n' for k,v in raw.items()).encode()
def locate(base,path,line,expected):
    file=(base/path).resolve()
    require(file.is_relative_to(base.resolve()),'Invalid source path')
    with file.open('rb') as f:require(hashlib.file_digest(f,'sha256').hexdigest()==expected,'File SHA-256 mismatch')
    with gzip.open(file,'rb') as f:return json.loads(next(itertools.islice(f,line-1,line)))
def get_review(identifier,db=HERE/'reviews.sqlite',full=FULL,task1=None):
    n=int(str(identifier).rsplit(':',1)[-1])
    with closing(open_db(db)) as c:
        row=c.execute('SELECT * FROM review WHERE record_number=?',(n,)).fetchone()
        if row is None:raise KeyError(n)
        data=dict(row)
        require(str(identifier) in (str(n),row['source_review_id']),'Use a record number or full source_review_id.')
        r=locate(full,row['part_path'],row['part_line'],row['part_sha256'])
        require(r['record_number']==n,'Line mismatch')
        raw,body=original(r)
        data['raw_fields']=raw
        data['raw_bytes_match']=hashlib.sha256(body).hexdigest()==row['raw_record_sha256']
        data['cleaned_fields']=dict(raw)
        data['cleaned_fields'].update(c.execute('SELECT field,cleaned_value FROM cleaning_delta WHERE record_number=?',(n,)).fetchall())
        data['quality_issues']=[a[0] for a in c.execute('SELECT code FROM quality_issue WHERE record_number=?',(n,))]
        data['lineage']=[dict(v) for v in c.execute('SELECT target,source_key,rule FROM review_field_lineage WHERE record_number=?',(n,))]
        if 'raw_record_base64' in r:data['raw_record_base64']=r['raw_record_base64']
        if task1:
            require(row["task1_path"], "Direct replay uses Full locators only")
            r=locate(task1,row['task1_path'],row['task1_line'],row['task1_sha256'])
            require(r['raw_record_sha256']==row['raw_record_sha256'] and r['raw_fields']==raw,'task1 fields mismatch')
        data['original_location']={k:r[k] for k in ('start_line','end_line','uncompressed_byte_start','uncompressed_byte_end') if k in r}
        paired=c.execute('SELECT * FROM split_candidate WHERE head_number=? OR tail_number=?',(n,n)).fetchone()
        if paired:
            a,b=paired['head_number'],paired['tail_number']
            parts=[]
            for number in (a,b):
                pos=c.execute('SELECT * FROM review WHERE record_number=?',(number,)).fetchone()
                x=locate(full,pos['part_path'],pos['part_line'],pos['part_sha256'])
                require(x['record_number']==number,'Pair location mismatch')
                parts.append(x)
            left,right=parts
            head,tail=(base64.b64decode(z['raw_record_base64']) for z in parts)
            candidate=dict(left['raw_fields'])
            candidate['review/profileName']=candidate['review/profileName']+'\n\n'+tail.splitlines()[0].decode('utf8')
            candidate.update(right['raw_fields'])
            data['boundary_repair_candidate']={**dict(paired),'fields':candidate,
              'note':'换行按展示规则处理。两片段间的单字节分隔符没有保存在原分批文件里，未声称按字节复原。'}
        return data

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('source_id')
    p.add_argument('--full',type=Path,default=FULL)
    p.add_argument('--db',type=Path,default=HERE/'reviews.sqlite')
    p.add_argument('--task1',type=Path,help='Optional directory of original task1 batches')
    a=p.parse_args()
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf8')
    print(json.dumps(get_review(a.source_id,a.db,a.full,a.task1),ensure_ascii=False,indent=2))
