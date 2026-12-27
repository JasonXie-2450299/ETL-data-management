"""Trace the strict projection, retain raw identities and supply explicit missing reasons."""
import sys,sqlite3,json,csv,hashlib,collections,shutil
from pathlib import Path
from query import connect,OUT,SQL,params
from index_titles import sha
READY=OUT/'warehouse_ready'
CAT=OUT/'integration'
SOURCE=OUT.with_name('MoviesDW_Full')
def read(p):
    with p.open(encoding='utf8',newline='') as f:yield from csv.DictReader(f)
def save(dest,cols,rows):
    with dest.open('w',encoding='utf8',newline='') as f:
        w=csv.writer(f)
        w.writerow(cols)
        w.writerows(rows)
def main():
    c=connect()
    holders={}
    for r in read(READY/'person.csv'):
        holders[r['person_id']]='imdb:'+r['external_director_id'] if r['external_director_id'] else r['person_id']
    save(READY/'identity_map.csv',['person_id','identity_key','rule'],
         ((p,q,'single_supported_director_id' if p!=q else 'retain_local_identity') for p,q in holders.items()))
    roles=collections.Counter((r['work_id'],holders[r['person_id']],r['role']) for r in read(READY/'movie_person.csv'))
    save(READY/'work_credit.csv',['work_id','identity_key','role','local_person_count'],[(*v,w) for v,w in sorted(roles.items())])
    assert set(holders.values())==set(r[1] for r in roles)
    fields=['title','release_year','original_title','release_date','region','original_language','genre','director','actor','starring']
    def missing():
        genres={r[0] for r in c.execute('select distinct movie_id from main.genre')}
        known=collections.defaultdict(set)
        for mid,role in c.execute('select movie_id,role from p.movie_person'):known[mid].add(role)
        for r in c.execute('select * from movie order by movie_id'):
            m=r['movie_id']
            for k in fields:
                if k in ('actor','director','starring'):
                    if k in known[m]:continue
                    reason='no_explicit_starring_label' if k=='starring' else 'missing_or_ambiguous_credit'
                elif k=='genre':
                    if m in genres:continue
                    reason='no_supported_genre_in_vocabulary'
                elif k in ('region','original_language','release_date'):
                    reason={'region':'no_theatrical_region_evidence','original_language':'edition_language_is_not_work_language',
                            'release_date':'year_only' if r['release_year'] else 'no_verified_day'}[k]
                elif r[k] is not None:continue
                else:reason=r['missing_reason'] or 'not_in_source'
                yield m,k,reason
    save(CAT/'missing_fields.csv',('movie_id','field','reason'),missing())
    defs=[
        ('medium','title|format','carrier_not_explicit'),('format','format','missing_detail'),
        ('language','language','no_edition_language'),('subtitles','title|format','no_explicit_subtitle_marker'),
        ('publisher','publisher','not_extracted_from_page'),('region_code','title|format','no_region_code_marker'),
        ('cut','title|format','no_cut_label'),('product_release_date','product_release_date','no_product_date')]
    save(CAT/'edition_rules.csv',['field','evidence','null_reason_if_collected'],defs)
    attributes=[('work_id','unique_external_film','work_mapping.csv + title_candidate','title, director, year or runtime'),
                ('title','IMDb primaryTitle','title_candidate.raw_title','selected IMDb title'),
                ('original_title','IMDb originalTitle','title_candidate.original_title','selected IMDb title'),
                ('release_year','IMDb startYear','title_candidate.start_year','matched only'),
                ('genre','movie_genre.csv','field_assertion[field=genre]','controlled member union'),
                ('person','person.csv','people.sqlite:credit_lineage','source mentions and aliases'),
                ('identity_key','identity_map.csv','director_evidence.csv','unambiguous nconst else local person'),
                ('credit','work_credit.csv','credit_evidence.csv','one role per work and identity'),
                ('edition','product_edition.csv','film_layer/films.sqlite:product','see edition_rules.csv'),
                ('review','reviews/part-*.jsonl.gz','review_layer/reviews.sqlite:review','valid, exact dedup only'),
                ('avg_score','movies.csv','reviews/part-*.jsonl.gz','sum score over valid unique rows for work_id')]
    save(CAT/'strict_lineage.csv',['field','output_or_semantic','parent','decision'],attributes)
    tally={'person_ids':len(holders),'identity_keys':len(set(holders.values())),
           'director_nconst':len(set(q for q in holders.values() if q.startswith('imdb:'))),
           'distinct_work_person_roles':len(roles)}
    with (CAT/'identity_check.json').open('w',encoding='utf8') as f:json.dump(tally,f,indent=2)
    print(tally,flush=True)
    info=json.loads((CAT/'checks.json').read_bytes())
    for name in ['work_credit','identity_map']:
        p=READY/(name+'.csv')
        data=list(read(p))
        info['exports'][name]=dict(rows=len(data),columns=list(data[0]),sha256=sha(p))
    (CAT/'checks.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8')
    shutil.copyfile(Path(__file__).parent/'strict_reviews/check.json',CAT/'review_subset.json')
    shutil.copyfile(Path(__file__).parent/'query.py',CAT/'query.py')
    q=json.loads((CAT/'query_examples.json').read_bytes())
    args=params('imdb:tt0241527','all')
    examples=[dict(r) for r in c.execute(SQL['work'],args)]
    assert len(examples)==2
    q['work']=dict(parameters=args,sample=examples)
    (CAT/'query_examples.json').write_text(json.dumps(q,indent=2,ensure_ascii=False),encoding='utf8')
    (CAT/'queries.sql').write_text('-- Open warehouse.sqlite; attach f=films.sqlite, p=people.sqlite, r=reviews.sqlite. Use query.py to bind :id, :field and :record.\n'+'\n\n'.join('-- '+k+'\n'+v+';' for k,v in SQL.items()),encoding='utf8')
    with (CAT/'ddl.sql').open('w',encoding='utf8') as out:
        for alias in ('main','p','r','f'):
            out.write('\n-- independent database: '+alias+'\n')
            for r in c.execute(f"select sql from {alias}.sqlite_master where sql is not null and name not like 'sqlite_%' order by case type when 'table' then 0 when 'index' then 1 else 2 end,name"):
                out.write(r[0]+';\n')
    print('Exported field coverage and provenance',flush=True)
if __name__=='__main__':main()
