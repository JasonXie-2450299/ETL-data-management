"""Check class, cluster and field coverage; export examples and a blinded evaluation pool."""
from classify import *
import argparse, math
from collections import Counter
DEMO=[('0764006797','B0001OGUR2'),('0780620496','B00096S49E'),('0780622375','B00005JN7T'),
 ('0783233299','B00009MEJC'),('0790715112','B0067YF02Q'),
 ('0767020294','B0053Q9DHW'),('0767810880','B000NVIGMA'),('0767811356','B000A6T244'),
 ('0767833600','B001E18222'),('0782009980','6304509146')]
FIELDS=['decision_id','asin_a','asin_b','title_a','title_b','directors_a','directors_b','cast_a','cast_b',
        'length_a','length_b','format_a','format_b','row_a','row_b','url_a','url_b']
def safe_cell(x):
    if isinstance(x,str) and x[:1] in ('=','+','-','@','\t','\r'):
        return "'"+x
    return x
def output(path,fields,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(fields)
        for row in rows:
            w.writerow([safe_cell(row.get(k,'')) for k in fields])
def emit(name,obj):
    (OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def evaluate(db,file):
    tp=fp=fn=tn=0
    mistakes=[]
    seen=set()
    with (OUT/'evaluation_pool.csv').open(encoding='utf-8-sig',newline='') as f:
        allowed={r['decision_id']:(r['asin_a'],r['asin_b']) for r in csv.DictReader(f)}
    with file.open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            key=row['decision_id']
            if not row['gold'].strip():continue
            verify(key not in seen and key in allowed and (row['asin_a'],row['asin_b'])==allowed[key],key)
            verify(row['gold'].strip() in ('same','different') and row['annotator'].strip() and row['evidence'].strip(),
                   'Use same/different and document the annotator and evidence.')
            seen.add(key)
            truth=row['gold'].strip()=='same'
            info=dict(db.execute('select * from movie_pair_evidence where decision_id=?',(key,)).fetchone())
            predicted=info['decision']=='auto_merge'
            if truth and predicted:tp+=1
            elif not truth and predicted:fp+=1
            elif truth and not predicted:fn+=1
            else:tn+=1
            if truth!=predicted:
                mistakes.append({'decision_id':key,'misclassification':'FP' if predicted else 'FN',
                    'gold':row['gold'],'manual_evidence':row['evidence'],
                    **{k:info[k] for k in ['asin_a','asin_b','title_a','title_b','row_a','row_b',
                      'decision','reason','confidence','evidence_json']}})
    result={'reviewed':len(seen),'pool':len(allowed),'coverage':len(seen)/len(allowed),
            'ready':False,'positive_labels':tp+fn,'negative_labels':fp+tn,
            'precision':None,'recall':None,'f1':None,
            'status':'not evaluable: requires at least 100 manual labels, with both same and different classes'}
    if len(seen)>=100 and tp+fn and fp+tn:
        p=tp/(tp+fp) if tp+fp else None
        r=tp/(tp+fn) if tp+fn else None
        f1=2*p*r/(p+r) if p is not None and r is not None and p+r else None
        result.update(ready=True,status='evaluation for the labeled sample only',tp=tp,fp=fp,tn=tn,fn=fn,precision=p,recall=r,f1=f1,errors=mistakes)
    return result
def sample(db):
    examples=[dict(db.execute('select * from movie_pair_evidence where asin_a=? and asin_b=?',pair).fetchone()) for pair in DEMO]
    verify([e['decision'] for e in examples]==['auto_merge']*5+['do_not_merge']*5,'examples changed')
    output(OUT/'film_examples.csv',FIELDS+['decision','reason','confidence','rule_version','evidence_json'],examples)
    # Keep demonstration keys and prior inspection topics out of the evaluation queue.
    excluded={r[0] for pair in DEMO for asin in pair for r in db.execute('select normalized_title from product where asin=?',(asin,))}
    candidates=defaultdict(list)
    for r in db.execute("""select d.decision_id,d.decision,d.reason,a.normalized_title from merge_decision d
                  join product a on a.asin=d.asin_a order by d.decision_id"""):
        id,decision,reason,key=r
        if key in excluded or 'harry potter' in key:continue
        group=reason if reason in ('disjoint_directors','collection_not_single_work','different_runtime_or_cut') else decision
        candidates[group].append((id,key))
    picked=[]
    for group,n in [('collection_not_single_work',20),('different_runtime_or_cut',15),('review',15),
                    ('auto_merge',40),('disjoint_directors',30)]:
        taken=0
        for id,key in candidates[group]:
            if key in excluded:continue
            r=dict(db.execute('select * from movie_pair_evidence where decision_id=?',(id,)).fetchone())
            picked.append(r)
            excluded.add(key)
            taken+=1
            if taken==n:break
        verify(taken==n,group)
    poolfile=OUT/'evaluation_pool.csv'
    if poolfile.is_file():
        with poolfile.open(encoding='utf-8-sig',newline='') as f:
            if any(any(row.get(field,'').strip() for field in ('gold','annotator','evidence','adjudication')) for row in csv.DictReader(f)):
                raise RuntimeError('The template contains manual annotations. Preserve your annotations in a separate copy before rebuilding the pool.')
    output(poolfile,FIELDS+['gold','annotator','evidence','adjudication'],
           sorted(picked,key=lambda x:code('pool',x['decision_id'])))
def audit(db):
    metadata=dict(db.execute('select key,value from metadata'))
    verify(metadata['input_sha256']==sha(PACK/FULL),'unexpected source digest')
    verify(not db.execute('pragma foreign_key_check').fetchone(),'foreign key check')
    verify(db.execute("pragma integrity_check").fetchone()[0]=='ok','integrity')
    verify(db.execute("""select count(*) from product p left join product_movie m using(asin)
      where (p.category='movie' and m.movie_id is null) or (p.category!='movie' and m.movie_id is not null)""").fetchone()[0]==0,'non-movie association')
    verify(not db.execute("""select movie_id from product_movie join movie using(movie_id)
      group by movie_id having count(*)!=max(member_count) limit 1""").fetchone(),'cluster membership')
    verify(db.execute("""select count(*) from merge_decision d join product_movie a on a.asin=d.asin_a
        join product_movie b on b.asin=d.asin_b where d.decision='auto_merge' and a.movie_id!=b.movie_id""").fetchone()[0]==0,'bad positive')
    verify(not db.execute("""select a.movie_id from product_movie a join product_movie b on b.movie_id=a.movie_id and a.asin<b.asin
          left join merge_decision d on d.asin_a=a.asin and d.asin_b=b.asin
          where d.decision is null or d.decision!='auto_merge' limit 1""").fetchone(),'transitive violation')
    stats=[dict(r) for r in db.execute("""select category,count(*) as products,sum(status='success') as fetched,
        sum(review_count) as raw_linked,sum(valid_count) as valid_linked from product group by category""")]
    verify(sum(r['products'] for r in stats)==253059 and sum(r['raw_linked'] for r in stats)==7911684 and sum(r['valid_linked'] for r in stats)==7849510,'counts')
    fields='title medium format language subtitles region_code cut publisher product_release_date raw_genres director_keys actor_keys runtime_minutes title_year_hints'.split()
    cov={}
    for label,where in [('all','1'),('success',"status='success'"),('movie',"category='movie'")]:
        row=db.execute('select count(*),'+','.join('count('+k+')' for k in fields)+' from product where '+where).fetchone()
        cov[label]={key:ratio(row[n+1],row[0]) for n,key in enumerate(fields)}
    count=lambda s:db.execute(s).fetchone()[0]
    statuses=dict(db.execute('select status,count(*) from product group by 1'))
    by_round=[dict(r) for r in db.execute('select source_round,status,count(*) as n from product group by 1,2')]
    pairs=dict(db.execute('select decision,count(*) from merge_decision group by 1'))
    pending=sum(r['products'] for r in stats if r['category']=='pending')
    merged=count('select count(*) from movie')
    films=count('select count(*) from product_movie')
    hp_count=count("select count(*) from product where category='movie' and title like '%harry potter%'")
    report=dict(metadata=metadata,integrity='ok',categories=stats,statuses=statuses,selected_by_round=by_round,
        acquisition_success=ratio(statuses['success'],253059),
        offline_inputs={'records_in_previously_merged_bundle':253059,'new_live_requests':0,'new_third_party_records_in_this_layer':0,
                        'new_html_replay_in_this_layer':0,'source_identity':'success rows checked against bundled target and extracted ASIN, SHA, HTTP and reference'},
        field_coverage=cov,classification_rules=dict(db.execute('select reason,count(*) from product group by 1')),
        pending_products=ratio(pending,253059),single_movie_products=films,
        work_clusters=merged,single_to_cluster_reduction=films-merged,
        multi_product_clusters=count('select count(*) from movie where member_count>1'),
        multi_product_members=count('select sum(member_count) from movie where member_count>1'),
        largest_cluster=count('select max(member_count) from movie'),
        same_cluster_pairs_checked=count('select sum(member_count*(member_count-1)/2) from movie'),
        pairs=pairs,pair_reasons=dict(db.execute('select reason,count(*) from merge_decision group by 1')),
        pending_pairs=ratio(pairs['review'],sum(pairs.values())),human_annotated_evaluation=ratio(0,120),
        precision=None,recall=None,f1=None,title_contains_harry_potter_movie_asins=hp_count,
        review_reconciliation='7911684 linked + 12 quarantined without ASIN = 7911696. No review deleted or fanned out.')
    verify(report['same_cluster_pairs_checked']==pairs['auto_merge'],'complete link pair totals')
    sample(db)
    emit('quality.json',report)
    print('Passed all checks',report['same_cluster_pairs_checked'],report['work_clusters'],len(stats))
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--labels',type=Path)
    parser.add_argument('--result',type=Path,help='New output file for manual evaluation; never overwrite existing data')
    args=parser.parse_args()
    db=sqlite3.connect(DB.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    db.row_factory=sqlite3.Row
    if args.labels:
        report=evaluate(db,args.labels)
        if args.result:
            with args.result.open('x',encoding='utf-8') as out:
                json.dump(report,out,ensure_ascii=False,indent=2)
        print(json.dumps(report,ensure_ascii=True,indent=2))
    elif args.result:parser.error('--result requires --labels')
    else:audit(db)
    db.close()
