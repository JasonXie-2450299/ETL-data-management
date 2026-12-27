"""Replay warm, verified inputs without writing to the published database."""
from build_films import *
from audit_films import emit
import tempfile,time

def signature(db,table):
    h=hashlib.sha256()
    count=0
    for r in db.execute('select * from '+table+' order by rowid'):
        count+=1
        h.update(dumps(tuple(r)).encode())
        h.update(b'\n')
    return {'rows':count,'sha256':h.hexdigest()}

def check():
    start=time.monotonic()
    live=sqlite3.connect(DB.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    meta=dict(live.execute('select key,value from metadata'))
    stage_file=stage()
    verify(meta['input_sha256']==sha(PACK/FULL),'source digest changed')
    raw=sqlite3.connect(stage_file.as_uri()+'?mode=ro&immutable=1',uri=True)
    raw.row_factory=sqlite3.Row
    stop_at=333
    with tempfile.TemporaryDirectory(dir=HERE,prefix='replay_') as temp:
        crash=Path(temp)/'interrupted.sqlite'
        db=sqlite3.connect(crash)
        db.executescript(DDL)
        db.execute('begin immediate')
        for r in raw.execute('select * from candidates order by rowid limit ?',(stop_at,)):
            vals=mkrow(r)
            db.execute('insert into product values ('+','.join('?'*len(vals))+')',vals)
        raw.close()
        verify(db.execute('select count(*) from product').fetchone()[0]==stop_at,'test prefix not inserted')
        db.close() # Simulate loss of a writer with an uncommitted prefix.
        db=sqlite3.connect(crash)
        left=db.execute('select count(*) from product').fetchone()[0]
        verify(left==0,'partial transaction became visible')
        db.close()
        recovered=Path(temp)/'recovered.sqlite'
        db=sqlite3.connect(recovered)
        db.execute('pragma cache_size=-100000')
        db.execute('pragma synchronous=off')
        db.execute('pragma journal_mode=memory')
        write_products(db)
        refine(db)
        integrate(db,meta['run_id'])
        verify(not db.execute('pragma foreign_key_check').fetchone(),'replay orphan')
        result={}
        for table in ('product','movie','product_movie','merge_decision','mapping_history'):
            first=signature(live,table)
            second=signature(db,table)
            verify(first==second,'replay drift '+table)
            result[table]={'published':first,'replayed':second}
            print(table,first['rows'],'same',flush=True)
        db.close()
    live.close()
    emit('replay.json',dict(run_id=meta['run_id'],start_point='verified stage of products_with_candidates + asin_counts',
        interrupted_after_uncommitted_rows=stop_at,visible_after_writer_closed=left,
        recovery_mode='new scratch database from validated stage; no edits to the published database',
        digest='SHA-256 over columns in declared order, rows ordered by rowid, JSON UTF-8 + LF',
        elapsed_seconds=round(time.monotonic()-start,2),tables=result))
if __name__=='__main__':check()
