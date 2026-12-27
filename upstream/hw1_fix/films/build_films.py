"""Portable, conservative product clustering. Run: python -B hw1_fix/films/build_films.py"""
from classify import *
import shutil
def refine(db):
    # Some Amazon inventory labels conflict with explicit carrier titles. An included
    # CD or a film whose title starts with "Paperback" is not evidence of a book.
    db.create_function('screening_conflict',1,lambda t:int(bool(re.search(
        r"\b(?:live (?:in|at|from) [A-Za-z]+|Ballet|Orchestra|Broadway Theatre Archive|Masterpiece Theatre|Metropolitan Opera|Opera House|Philharmonic|Symphon(?:y|ies)|recital|presents? the|Gathering: The Band|Public Television|Television Production|British Broadcasting Corporation|BBC Video|PBS Kids|Sesame Street|Saturday Night Live|National Geographic|Wrestlemania)\b",t or '',re.I))))
    db.execute("""UPDATE product SET category='pending',reason='possible_stage_performance_or_tv',
          classification_evidence=json_set(classification_evidence,'$.rule','possible_stage_performance_or_tv',
          '$.prior_rule',reason,'$.postscreen','title_production_or_performance_marker')
          WHERE category='movie' AND screening_conflict(title)=1""")
    db.execute("""UPDATE product SET category='pending',reason='mixed_media_or_unverified_nonmovie',
          classification_evidence=json_set(classification_evidence,'$.rule','mixed_media_or_unverified_nonmovie',
          '$.prior_rule',reason,'$.postscreen','bonus_media_or_ambiguous_topic')
          WHERE category='non_movie' AND NOT ((raw_genres='["Software Games"]' AND format='["DVD-ROM"]'
          AND title NOT LIKE '%VHS%') OR ((title like '%simulator%' OR title like '%QuickBooks%') AND title like '%CD ROM%')
          OR title LIKE '%Subliminal Audio CD') IS TRUE""")
    def bundled(t):
        if not t:return None
        if re.search(r"\b(?:interactive DVD game|DVD interactive game|DVD game show simulator)\b",t,re.I):return 'non_movie'
        if re.search(r"\b(?:years\s+\d+\s*[-–]\s*\d+|(?:movies?|films?)\s+\d+[- ]pack|short films from the|duo pack)\b",t,re.I):return 'collection'
        if re.search(r"\b(?:parts?\s*\d+\s*[-–&]\s*\d+|(?:\d+|two|three|four)[- ]pack|also featuring|also includes|pack\s*\(|coaching|featuring coach|complete story|training manual|sports clinics?|training aid|sports drills?|safety and survival)\b|/ [A-Z].{3,} Pack\b|\b(?:Triple|Attack Pack|Action Pack|Double Bill|Duo Pack)\s*(?:\[DVD\])?$",t,re.I):
            return 'pending'
        return None
    db.create_function('bundle_marker',1,bundled,deterministic=True)
    db.execute("""UPDATE product SET category=bundle_marker(title),reason='explicit_game_bundle_or_pack_caution',
        classification_evidence=json_set(classification_evidence,'$.rule','explicit_game_bundle_or_pack_caution',
          '$.prior_rule',reason,'$.postscreen','game_bundle_pack_or_training_marker')
        WHERE category='movie' AND bundle_marker(title) is not null""")
    db.commit()
def extract(x):
    return set(json.loads(x)) if x else set()
def unpack(row):
    data=dict(row)
    for k in ('director_keys','actor_keys','title_year_hints'):data[k]=extract(data[k])
    return data
def pair(x,y):
    same_directors=(bool(x['director_keys']) and x['director_keys']==y['director_keys'])
    cast=sorted(x['actor_keys'] & y['actor_keys'])
    ys=x['title_year_hints'];yt=y['title_year_hints']
    same_year=bool(ys) and ys==yt and len(ys)==1
    delta=None
    if x['runtime_minutes'] and y['runtime_minutes']:delta=abs(x['runtime_minutes']-y['runtime_minutes'])
    ev=dumps({'title_key':x['normalized_title'],'director_names_equal':same_directors,
        'common_actors':cast,'title_year_hints_equal':same_year,'runtime_difference':delta,
        'source_lines':[x['source_line'],y['source_line']]})
    if x['category']!='movie' or y['category']!='movie':
        return 'do_not_merge','non_single_product',1.0,ev
    if x['normalized_title']!=y['normalized_title']:
        return 'review','different_title_key',None,ev
    if ys and yt and ys.isdisjoint(yt):
        return 'review','different_title_year_hints',None,ev
    if x['director_keys'] and y['director_keys'] and x['director_keys'].isdisjoint(y['director_keys']):
        return 'do_not_merge','disjoint_directors',0.94,ev
    if not same_directors or not cast:return 'review','insufficient_shared_credits',None,ev
    if delta is not None and delta>3:return 'review','different_runtime_or_cut',None,ev
    if len(ys)>1 or len(yt)>1:return 'review','multiple_year_hints',None,ev
    if delta is not None and len(cast)>=2:return 'auto_merge','same_director_two_actors_runtime',0.97,ev
    if same_year and len(cast)>=2:return 'auto_merge','same_director_two_actors_title_year',0.94,ev
    if same_year and delta is not None:return 'auto_merge','same_director_actor_runtime_title_year',0.93,ev
    return 'review','insufficient_independent_evidence',None,ev
def write_decision(db,a,b,choice):
    key=code('md',a+'|'+b)
    db.execute('insert into merge_decision values(?,?,?,?,?,?,?,?)',(key,a,b,*choice[:3],V,choice[3]))
def integrate(db,run_id):
    db.row_factory=sqlite3.Row
    rows=db.execute("""select asin,title,clean_title,normalized_title,category,director_keys,actor_keys,
       title_year_hints,runtime_minutes,source_line from product
       where category='movie' order by normalized_title,asin""")
    import itertools
    for key,group in itertools.groupby(rows,lambda r:r['normalized_title']):
        members={r['asin']:unpack(r) for r in group}
        if not key:raise ValueError('blank film key')
        candidates={(a,b):pair(members[a],members[b]) for a,b in combinations(members,2)}
        clusters=[]
        for a in members:
            pool=next((pool for pool in clusters if all(candidates[b,a][0]=='auto_merge' for b in pool)),None)
            if pool is None:clusters.append([a])
            else:pool.append(a)
        membership={}
        for pool in clusters:
            anchor=pool[0]
            mid=code('mv',anchor)
            leader=members[anchor]
            status='complete_link' if len(pool)>1 else ('separate_candidate' if len(members)>1 else 'singleton')
            aliases=list(dict.fromkeys(members[a]['clean_title'] for a in pool[1:] if members[a]['clean_title']!=leader['clean_title']))
            db.execute('insert into movie values(?,?,?,?,?,?,?,?,?,?)',(mid,leader['clean_title'],key,anchor,len(pool),
                       status,None,None,'no_verified_original_title_or_original_language',arr(aliases)))
            for a in pool:
                membership[a]=mid
                relation=dumps({'classification_row':members[a]['source_line'],'cluster_check':status,
                 'anchor':anchor,'rule_version':V,'decisions':[code('md','|'.join(sorted([a,b]))) for b in pool if b!=a]})
                db.execute("insert into product_movie values(?,?,'single',?)",(a,mid,relation))
                db.execute('insert into mapping_history values(?,?,?,?)',(run_id,a,mid,status))
        for (a,b),choice in candidates.items():
            if membership[a]!=membership[b] and choice[0]=='auto_merge':
                choice=('review','complete_link_conflict',None,choice[3])
            verify((membership[a]==membership[b])==(choice[0]=='auto_merge'),'complete-link invariant failed')
            write_decision(db,a,b,choice)
    # Record the hard negative boundary where an explicitly identified box and a film share a title prefix.
    prefixes={}
    for item in db.execute("""select asin,normalized_title,source_line from product
                              where category='movie' and length(normalized_title)>=10 order by asin"""):
        prefixes.setdefault(item['normalized_title'],item)
    for item in db.execute("""select asin,normalized_title,source_line from product where category='collection' order by asin"""):
        terms=item['normalized_title'].split()
        for n in range(len(terms)-1,1,-1):
            candidate=prefixes.get(' '.join(terms[:n]))
            if candidate:
                a,b=sorted((item['asin'],candidate['asin']))
                write_decision(db,a,b,('do_not_merge','collection_not_single_work',1.0,
                                 dumps({'shared_prefix':candidate['normalized_title'],'collection_asin':item['asin'],
                                    'collection_source_line':item['source_line'],'film_source_line':candidate['source_line']})))
                break
    db.executescript("""create index pm_movie on product_movie(movie_id);
    create index decision_a on merge_decision(asin_a);
    create index decision_b on merge_decision(asin_b);
    create index movie_key on movie(normalized_title);
    create view movie_pair_evidence as
    select d.*,a.title as title_a,b.title as title_b,a.director_keys as directors_a,b.director_keys as directors_b,
    a.actor_keys as cast_a,b.actor_keys as cast_b,a.runtime_minutes as length_a,b.runtime_minutes as length_b,
    a.format as format_a,b.format as format_b,a.source_line as row_a,b.source_line as row_b,
    a.url as url_a,b.url as url_b from merge_decision d join product a on a.asin=d.asin_a join product b on b.asin=d.asin_b;
    """)
    db.commit()
def main():
    OUT.mkdir(exist_ok=True,parents=True)
    temp=HERE/'building.sqlite'
    start=datetime.now(timezone.utc).isoformat()
    input_hash=sha(PACK/FULL)
    rules={p.name:sha(p) for p in [TASK3,TASK4,HERE/'stage.py',HERE/'classify.py',Path(__file__)]}
    run=code('filmrun',V+input_hash+sha(PACK/COUNTS)+dumps(rules))
    src=stage()
    cached=partial()
    shutil.copyfile(cached,temp)
    db=sqlite3.connect(temp)
    db.execute('pragma foreign_keys=on')
    db.execute('pragma synchronous=off')
    db.execute('pragma journal_mode=memory')
    db.execute('pragma cache_size=-128000')
    refine(db)
    integrate(db,run)
    for k,v in [('rule_version',V),('run_id',run),('input_sha256',input_hash),('source',FULL),
                  ('code_hashes',dumps(rules)),('started_utc',start),('completed_utc',datetime.now(timezone.utc).isoformat())]:
        db.execute('insert into metadata values(?,?)',(k,v))
    db.commit()
    verify(db.execute('pragma integrity_check').fetchone()[0]=='ok','DB integrity check failed')
    verify(not db.execute('pragma foreign_key_check').fetchone(),'orphaned keys')
    verify(db.execute("select count(*) from product where category='movie'").fetchone()[0]
           ==db.execute("select count(*) from product_movie").fetchone()[0],'coverage mismatch')
    print('Classifications',dict(db.execute('select category,count(*) from product group by 1')))
    print('Pair results',dict(db.execute('select reason,count(*) from merge_decision group by 1')))
    print('Films:',db.execute('select count(*) from movie').fetchone()[0])
    db.close()
    os.replace(temp,DB)
    print('Published',DB.name,flush=True)
if __name__=='__main__':main()
