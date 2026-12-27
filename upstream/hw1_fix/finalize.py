"""Create the normalized import tables; separate local clusters from cross-verified film identities."""
from query import OUT,connect,SQL,params
from index_titles import key,sha,js
from pathlib import Path
import csv,json,shutil,sys,time
from collections import Counter
DEST=OUT/'integration'
READY=OUT/'warehouse_ready'
TEMP_SQL="""
CREATE TEMP TABLE scope AS SELECT 'imdb:'||imdb_id work_id,* FROM main.movie m
 WHERE m.match_status='matched' AND m.imdb_id IS NOT NULL
 AND (m.earliest_review_time IS NULL OR m.release_year<=cast(substr(m.earliest_review_time,1,4) as int)+1);
CREATE UNIQUE INDEX scope_pk ON scope(movie_id);
CREATE INDEX scope_works ON scope(work_id);
CREATE TEMP TABLE edition AS SELECT s.work_id,s.movie_id,x.asin,p.edition_id,p.title,p.medium,p.format,
 p.language,p.subtitles,p.region_code,p.cut,p.publisher,p.product_release_date,p.source_line,p.url,p.fetched_at,
 p.source_sha256,a.dedup_valid_count,a.dedup_avg_score
 FROM scope s JOIN main.mapping x USING(movie_id) JOIN f.product p USING(asin) JOIN r.asin_stats a USING(asin);
CREATE UNIQUE INDEX edition_pk ON edition(asin);
CREATE INDEX edition_by_work ON edition(work_id);
CREATE TEMP TABLE contributors AS SELECT s.work_id,m.movie_id,m.person_id,m.role,m.asin,m.credit_order,
 m.mention_id,m.source_count FROM scope s JOIN p.movie_person m USING(movie_id);
CREATE INDEX contributors_by_person ON contributors(person_id);
CREATE TEMP TABLE names AS SELECT a.person_id, a.canonical_name,a.status
 FROM p.person a JOIN (SELECT DISTINCT person_id FROM contributors) b ON a.person_id=b.person_id;
CREATE UNIQUE INDEX names_pk ON names(person_id);
CREATE TEMP TABLE dir_links AS SELECT DISTINCT c.person_id, d.nconst,d.name,d.name_line,d.movie_id,d.imdb_id,
 d.source_asin,a.mention_id FROM main.director_evidence d JOIN scope s ON s.movie_id=d.movie_id AND s.imdb_id=d.imdb_id
 JOIN p.credit a ON a.asin=d.source_asin AND a.role='director'
 JOIN contributors c ON c.movie_id=d.movie_id AND c.role='director' AND a.person_id=c.person_id
 WHERE normal(a.raw_name)=normal(d.name);
CREATE INDEX by_dir ON dir_links(person_id);
CREATE TEMP TABLE person_keys AS SELECT n.*,
 CASE WHEN count(distinct d.nconst)=1 THEN min(d.nconst) END external_director_id,
 CASE WHEN count(distinct d.nconst)=1 THEN 'unambiguous_title_director_link'
 WHEN count(distinct d.nconst)>1 THEN 'external_id_conflict' ELSE 'no_external_id' END link_status
 FROM names n LEFT JOIN dir_links d USING(person_id) GROUP BY n.person_id;
CREATE UNIQUE INDEX pk_pp ON person_keys(person_id);
"""
EXPORTS={
'movies':"""WITH base AS (SELECT s.work_id,s.imdb_id,min(t.raw_title) title,min(s.original_title) original_title,
 min(s.release_year) release_year, count(distinct s.movie_id) cluster_count
 FROM scope s JOIN main.title_candidate t ON t.movie_id=s.movie_id AND t.imdb_id=s.imdb_id GROUP BY s.work_id)
 SELECT b.work_id,b.imdb_id,b.title,b.original_title,b.release_year,NULL release_date,'year' AS precision,
 NULL region,'IMDb startYear' release_type,b.cluster_count,count(*) product_count,
 sum(e.dedup_valid_count) review_count,
 round(sum(coalesce(e.dedup_avg_score,0)*e.dedup_valid_count)/nullif(sum(e.dedup_valid_count),0),6) avg_score
 FROM base b JOIN edition e USING(work_id) GROUP BY b.work_id ORDER BY b.work_id""",
'product_edition':'SELECT * FROM edition ORDER BY asin',
'movie_genre':'SELECT DISTINCT s.work_id,g.genre FROM scope s JOIN genre g USING(movie_id) ORDER BY 1,2',
'movie_person':'''SELECT work_id,person_id,role,count(*) source_clusters FROM contributors GROUP BY work_id,person_id,role ORDER BY 1,2,3''',
'person':'SELECT * FROM person_keys ORDER BY person_id',
'person_alias':'''SELECT s.work_id,a.person_id,a.raw_name,a.normalized_name,a.asin,a.mention_id,a.field_path,a.parse_rule
 FROM p.person_alias a JOIN edition s ON a.asin=s.asin JOIN person_keys k USING(person_id) ORDER BY a.person_id,a.asin,a.mention_id''',
'credit_evidence':'''SELECT e.work_id,e.movie_id,a.person_id,a.role,a.asin,a.credit_order,a.raw_name,a.mention_id,
 a.assertion_id,b.field_path,b.source_kind,b.order_basis FROM edition e JOIN p.credit a USING(asin)
 JOIN p.assertion b USING(assertion_id) ORDER BY e.work_id,a.person_id,a.role,a.asin,a.mention_id''',
'director_evidence':'SELECT * FROM dir_links ORDER BY 1,2,5,7,8',
'work_mapping':'''SELECT work_id,movie_id,imdb_id,match_reason,earliest_review_time,earliest_record_number,
 release_status FROM scope ORDER BY 1,2'''
}
def export(c,sql,path):
    cmd=c.execute(sql)
    columns=[r[0] for r in cmd.description]
    temp=path.with_suffix('.writing')
    n=0
    with temp.open('w',encoding='utf8',newline='') as dst:
        w=csv.writer(dst)
        w.writerow(columns)
        for row in cmd:
            w.writerow(row)
            n+=1
    temp.replace(path)
    return dict(rows=n,columns=columns,sha256=sha(path))
def scalar(c,sql):return c.execute(sql).fetchone()[0]
def write(path,x):
    path.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def main():
    c=connect()
    READY.mkdir(exist_ok=True)
    c.create_function('normal',1,key)
    c.execute('pragma cache_size=-110000')
    c.executescript(TEMP_SQL)
    print('Verified scope',scalar(c,'select count(distinct work_id) from scope'),flush=True)
    checks=[
        'SELECT count(*) FROM (SELECT work_id FROM scope GROUP BY 1 HAVING count(distinct release_year)!=1)',
        "select count(*) from main.movie m left join field_assertion a on m.movie_id=a.movie_id and a.field='title' and a.status='selected' where a.movie_id is null",
        "select count(*) from main.movie m left join field_assertion a on m.movie_id=a.movie_id and a.field='release_year' and a.status='selected' where m.release_year is not null and (a.movie_id is null or m.release_year!=cast(a.normalized_value as int))",
        """SELECT count(*) FROM genre g WHERE NOT EXISTS (SELECT 1 FROM field_assertion a WHERE a.movie_id=g.movie_id AND a.field='genre' AND a.normalized_value=g.genre AND a.status='selected')""",
        "select count(*) from mapping x left join f.product_movie p on p.movie_id=x.movie_id and p.asin=x.asin where p.asin is null",
        "select count(*) from p.movie_person q left join mapping x on q.asin=x.asin and q.movie_id=x.movie_id where x.asin is null",
        'select count(*) from contributors x left join person_keys q using(person_id) where q.person_id is null',
        'select count(*) from edition e left join scope s on s.work_id=e.work_id and s.movie_id=e.movie_id where s.movie_id is null',
        'select count(*) from page p left join r.asin_stats a using(asin) where a.asin is null',
        'select count(*) from page p where p.status="success" and (p.raw_title is null or p.record_sha256 is null)',
        'select count(*) from page p join p.source s using(asin) where p.record_sha256 is not s.content_sha256',
        'select count(*) from main.movie m join r.review_base b on m.earliest_record_number=b.record_number where b.quarantined or m.earliest_review_time!=strftime("%Y-%m-%dT%H:%M:%S+00:00",b.review_time_unix,"unixepoch")',
        "select count(*) from main.movie m where m.release_date is not null or m.inferred_release_bound is not null",
    ]
    results={sql:scalar(c,sql) for sql in checks}
    if any(results.values()): raise ValueError({k:v for k,v in results.items() if v})
    stats={'checks':results}
    stats['category']=dict(c.execute('select category,count(*) from page group by category'))
    stats['match']=dict(c.execute('select match_status,count(*) from movie group by match_status'))
    stats['type_conflict']=dict(c.execute("select match_reason,count(*) from movie where match_status='type_conflict' group by 1"))
    stats['strict']={'works':scalar(c,'select count(distinct work_id) from scope'),
        'asins':scalar(c,'select count(*) from edition'),'reviews':scalar(c,'select sum(dedup_valid_count) from edition'),
        'local_clusters':scalar(c,'select count(*) from scope'),'supported_director_links':scalar(c,'select count(*) from person_keys where external_director_id is not null'),
        'work_genre_coverage':scalar(c,'select count(distinct work_id) from scope join genre using(movie_id)'),
        'imdb_id_deduplications':scalar(c,'select count(*)-count(distinct work_id) from scope'),
        'temporal_holds':scalar(c,"select count(*) from movie where match_status='matched' and movie_id not in (select movie_id from scope)")}
    stats['strict']['roles']=dict(c.execute('select role,count(distinct work_id) from contributors group by 1'))
    stats['all_clusters']={k:scalar(c,v) for k,v in {
        'works':'select count(*) from movie','genre':'select count(distinct movie_id) from genre','field_assertions':'select count(*) from field_assertion',
        'director':"select count(distinct movie_id) from p.movie_person where role='director'",
        'actor':"select count(distinct movie_id) from p.movie_person where role='actor'",
        'starring':"select count(distinct movie_id) from p.movie_person where role='starring'",
        'title':'select count(title) from movie','original_title':'select count(original_title) from movie',
        'release_year':'select count(release_year) from movie','release_date':'select count(release_date) from movie',
        'earliest_review':'select count(earliest_review_time) from movie'}.items()}
    print('Data checks passed',stats['strict'],flush=True)
    stats['exports']={}
    for name,sql in EXPORTS.items():
        stats['exports'][name]=export(c,sql,READY/(name+'.csv'))
        print(name,stats['exports'][name]['rows'],flush=True)
    export(c,"""SELECT m.*,s.work_id,CASE WHEN s.work_id IS NOT NULL THEN 'eligible' WHEN m.imdb_id IS NOT NULL
       THEN 'earliest_review_year_conflict' ELSE m.match_status END warehouse_decision
       FROM movie m LEFT JOIN scope s USING(movie_id) ORDER BY m.movie_id""",DEST/'coverage.csv')
    export(c,"""SELECT p.asin,p.edition_id,p.status,p.category,p.reason,x.movie_id,m.match_status,s.work_id,p.source_line
       FROM f.product p LEFT JOIN mapping x USING(asin) LEFT JOIN movie m USING(movie_id) LEFT JOIN scope s USING(movie_id)
       ORDER BY p.asin""",DEST/'asin_mapping.csv')
    export(c,"""SELECT p.asin,p.title,p.category,p.status,x.movie_id,s.work_id,p.source_line,p.url,p.source_sha256
       FROM f.product p LEFT JOIN mapping x USING(asin) LEFT JOIN scope s USING(movie_id)
       WHERE lower(p.title) LIKE '%harry potter%' ORDER BY p.asin""",DEST/'harry_potter_candidates.csv')
    stats['harry_potter_title_hits']=dict(c.execute("""SELECT p.category,count(*) FROM f.product p WHERE lower(p.title) LIKE '%harry potter%' group by 1"""))
    write(DEST/'checks.json',stats)
    shutil.copy2(Path(__file__).with_name('query.py'),DEST/'query.py')
    (DEST/'queries.sql').write_text('-- Open warehouse.sqlite with f=films.sqlite, p=people.sqlite and r=reviews.sqlite attached.\n-- Use query.py to bind :id, :field and :record.\n'+'\n\n'.join('-- '+k+'\n'+v+';' for k,v in SQL.items()),encoding='utf8')
    r=c.execute("""SELECT m.movie_id,e.asin,b.person_id,b.canonical_name,m.earliest_record_number
      FROM scope m JOIN edition e USING(movie_id) JOIN p.movie_person a ON a.movie_id=m.movie_id
      JOIN p.person b ON a.person_id=b.person_id WHERE a.role='director' and m.local_products>1 AND
      m.earliest_record_number is not null AND m.title LIKE 'Harry Potter%' ORDER BY m.release_year,e.asin limit 1""").fetchone()
    mid,a,pid,name,rid=r
    trials={'work':'imdb:tt0241527','field':mid,'review':str(rid),'credits':mid,'versions':mid,'director':pid,'person':pid,'asin':a,'impact':a,'ratings':mid}
    samples={}
    for name,sql in SQL.items():
        ident=trials.get(name)
        args=params(ident,'release_year' if name=='field' else 'all')
        answer=[dict(x) for x in c.execute(sql+' LIMIT 2',args)]
        assert answer,name
        samples[name]=dict(parameters=args,sample=answer)
    write(DEST/'query_examples.json',samples)
    print('Queries tested',len(samples),flush=True)
if __name__=='__main__':main()
