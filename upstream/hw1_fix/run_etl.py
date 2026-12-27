"""Versioned CLI job. Default is offline validation. Rebuild targets use previously acquired sources."""
from pathlib import Path
import sys,subprocess,argparse,json,datetime,hashlib,time,os
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
D=ROOT/'数据仓库小组数据包'/'MoviesDW_HW1'
F=D.with_name('MoviesDW_Full')
JOBS={
    'source':((),['check_batch.py --mode source']),
    'reviews':(('source',),['hw1_fix/reviews/run.py']),
    'films':(('source',),['hw1_fix/films/build_films.py','hw1_fix/films/audit_films.py']),
    'people':(('films',),['hw1_fix/people/people.py extract','hw1_fix/people/people.py link','hw1_fix/people/check_people.py']),
    'titles':(('films',),['hw1_fix/index_titles.py']),
    'warehouse':(('titles','reviews'),['hw1_fix/warehouse.py']),
    'ratings':(('reviews','films'),['hw1_fix/ratings/run.py']),
    'detail':(('ratings','warehouse'),['hw1_fix/strict_reviews/export.py','hw1_fix/strict_reviews/reconcile.py']),
    'views':(('people','warehouse','detail'),['hw1_fix/finalize.py']),
    'governance':(('views',),['hw1_fix/governance.py']),
    'audit':(('governance',),['hw1_fix/check_ready.py']),
}
def stamp():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--rebuild',action='store_true',help='Execute the transformation graph using local source files.')
    p.add_argument('--from-stage',choices=list(JOBS))
    p.add_argument('--plan',action='store_true')
    p.add_argument('--archive',action='store_true',help='Require the original Task 1/6/8 archives.')
    args=p.parse_args()
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):
        p.error('Assertions must be enabled')
    os.environ['MOVIESDW_ARCHIVE']='1' if args.archive else '0'
    if args.archive:
        JOBS['source']=((),['check_batch.py --mode archive'])
    if args.plan:
        print(json.dumps(JOBS,indent=2,ensure_ascii=False));return
    if args.from_stage and not args.rebuild: p.error('--from-stage requires --rebuild')
    if not args.rebuild:
        subprocess.run([sys.executable,'-B',*JOBS['source'][1][0].split()],check=True,cwd=ROOT)
        return
    todo=list(JOBS)[list(JOBS).index(args.from_stage or 'source'):]
    if args.from_stage in (None,'source') and D.exists() and any(D.iterdir()):
        p.error("Nonempty MoviesDW_HW1. Use an independent workspace for a new run.")
    if 'source' not in todo:todo.insert(0,'source')
    log=HERE/'runs'
    log.mkdir(exist_ok=True)
    run=str(time.time_ns())
    with (log/(run+'.jsonl')).open('x',encoding='utf8') as f:
        def emit(status,stage,**kw):
            row=dict(at=stamp(),run_id=run,stage=stage,status=status,**kw)
            print(json.dumps(row,ensure_ascii=False),file=f,flush=True)
        for stage in todo:
            dependencies,commands=JOBS[stage]
            emit('started',stage,requires=dependencies)
            for cmd in commands:
                t=time.monotonic()
                try:
                    subprocess.run([sys.executable,'-B',*cmd.split()],check=True,cwd=ROOT,
                                   env={**os.environ,'PYTHONIOENCODING':'utf-8'})
                except Exception as err:
                    emit('failed',stage,command=cmd,error=str(err),resume=stage)
                    raise
                emit('ok',stage,command=cmd,elapsed_sec=round(time.monotonic()-t,2))
            emit('complete',stage)
if __name__=='__main__':main()
