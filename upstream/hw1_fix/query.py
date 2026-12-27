"""Standalone, offline queries. Run in integration/ with sibling databases present."""
from pathlib import Path
import json,sqlite3,argparse,sys
OUT=Path(__file__).resolve().parent.parent
if OUT.name!='MoviesDW_HW1': OUT/=Path('数据仓库小组数据包')/'MoviesDW_HW1'
def connect():
    def uri(p):return (OUT/p).resolve().as_uri()+'?mode=ro&immutable=1'
    c=sqlite3.connect(uri('integration/warehouse.sqlite'),uri=True)
    c.row_factory=sqlite3.Row
    for s,p in [('f','film_layer/films.sqlite'),('p','people_layer/people.sqlite'),('r','review_layer/reviews.sqlite')]:
        c.execute('attach database ? as '+s,(uri(p),))
    return c
SQL={
'work':'''SELECT 'imdb:'||m.imdb_id work_id,m.movie_id,m.title AS local_title,t.raw_title,t.original_title,t.start_year,
 p.asin,p.edition_id,p.raw_title AS product_title,p.url,p.fetched_at,p.record_sha256,t.source_row,t.crew_row,t.evidence
 FROM movie m JOIN title_candidate t ON m.movie_id=t.movie_id AND t.status='selected'
 JOIN mapping x ON x.movie_id=m.movie_id JOIN page p ON p.asin=x.asin
 WHERE (:id='imdb:'||m.imdb_id OR :id=m.imdb_id) AND (m.earliest_review_time IS NULL OR
 m.release_year<=cast(substr(m.earliest_review_time,1,4) as int)+1) ORDER BY m.movie_id,p.asin''',
'versions':'''SELECT m.movie_id,m.title,m.imdb_id,p.asin,p.edition_id,p.title product_title,p.format,p.language,
 p.region_code,p.subtitles,p.cut,p.product_release_date,x.evidence
 FROM movie m JOIN mapping x USING(movie_id) JOIN f.product p USING(asin) WHERE m.movie_id=:id ORDER BY p.asin''',
'director':'''SELECT DISTINCT l.movie_id,m.title,l.canonical_name,l.person_id,l.raw_name,l.asin,l.url,l.field_path,l.content_sha256
 FROM p.credit_lineage l JOIN movie m USING(movie_id)
 WHERE l.role='director' AND (:id=l.person_id OR l.canonical_name=:id COLLATE NOCASE) ORDER BY l.movie_id,l.asin''',
'missing':'''SELECT movie_id,title,release_status,missing_reason,earliest_review_time,inferred_release_bound
 FROM movie WHERE release_year IS NULL OR inferred_release_bound IS NOT NULL ORDER BY movie_id''',
'conflicts':'''SELECT movie_id,title,match_status,match_reason,c.imdb_id,c.imdb_type,c.start_year,c.status,c.reason,c.evidence
 FROM movie m JOIN title_candidate c USING(movie_id)
 WHERE m.match_status IN ('conflict','type_conflict') OR c.reason IN ('year_disagreement','runtime_disagreement')''',
'ratings':'''SELECT x.movie_id,m.title,count(*) AS products,sum(a.dedup_valid_count) AS reviews,
 CASE WHEN sum(a.dedup_valid_count)>0 THEN round(sum(coalesce(a.dedup_avg_score,0)*a.dedup_valid_count)/sum(a.dedup_valid_count),6) END AS avg_score
 FROM mapping x JOIN movie m USING(movie_id) JOIN r.asin_stats a USING(asin)
 WHERE x.relation_type='single' AND (:id IS NULL OR x.movie_id=:id) GROUP BY x.movie_id ORDER BY reviews DESC''',
'field':'''SELECT l.movie_id,l.field,l.raw_value,l.normalized_value,l.status,l.reason,l.source_record_id,l.locator,l.url,
 l.record_sha256,l.fetched_at,l.rule_version,l.run_id,l.completed_at,l.assertion_id,
 t.evidence AS match_evidence,t.source_row AS imdb_row,t.crew_row,ss.fetched_at AS imdb_time,ss.sha256 AS imdb_file_hash
 FROM lineage l LEFT JOIN title_candidate t ON l.movie_id=t.movie_id AND l.source_record_id=t.imdb_id
 LEFT JOIN source_file ss ON ss.filename='title.basics' AND t.imdb_id IS NOT NULL
 WHERE l.movie_id=:id AND l.field=:field ORDER BY l.status='selected' DESC,l.assertion_id''',
'asin':'''SELECT p.asin,p.edition_id,p.title,p.status,p.category,p.reason,x.movie_id,x.relation_type,x.evidence,m.match_status,m.imdb_id
 FROM f.product p LEFT JOIN mapping x USING(asin) LEFT JOIN movie m USING(movie_id) WHERE p.asin=:id''',
'review':'''SELECT r.source_review_id,r.logical_review_id,r.status,r.asin,r.part_path,r.part_line,r.review_time_utc,
 p.edition_id,p.category,p.reason,x.movie_id,m.match_status,m.imdb_id FROM r.review r
 LEFT JOIN f.product p USING(asin) LEFT JOIN mapping x USING(asin) LEFT JOIN movie m USING(movie_id)
 WHERE r.record_number=cast(:record AS integer) AND (:id=r.source_review_id OR :id=cast(r.record_number AS text))''',
'impact':'''SELECT movie_id,field,status,reason,assertion_id FROM field_assertion WHERE source_record_id=:id
 UNION ALL SELECT movie_id,role,'credit',raw_name,mention_id FROM p.credit_lineage WHERE asin=:id
 UNION ALL SELECT x.movie_id,'edition','source',p.edition_id,p.asin FROM f.product p LEFT JOIN mapping x USING(asin) WHERE p.asin=:id
 UNION ALL SELECT movie_id,'director_id','match_evidence',name,imdb_id FROM director_evidence WHERE nconst=:id''',
'person':'''SELECT l.person_id,l.canonical_name,l.raw_name,l.normalized_name,l.decision,l.reason,l.movie_id,m.title,
 l.role,l.credit_order,l.asin,l.field_path,l.source_line,l.content_sha256,l.url FROM p.credit_lineage l
 LEFT JOIN movie m USING(movie_id) WHERE person_id=:id ORDER BY l.movie_id,l.asin''',
'credits':'''SELECT * FROM p.credit_lineage WHERE movie_id=:id AND (:field='all' OR role=:field) ORDER BY role,credit_order,asin''',
'strict':'''SELECT m.imdb_id,count(distinct m.movie_id) AS local_clusters,count(*) AS asin_count,sum(a.dedup_valid_count) AS reviews,
 round(sum(coalesce(a.dedup_avg_score,0)*a.dedup_valid_count)/nullif(sum(a.dedup_valid_count),0),6) AS rating
 FROM movie m JOIN mapping x USING(movie_id) JOIN r.asin_stats a USING(asin) WHERE m.match_status='matched'
 AND m.imdb_id IS NOT NULL AND (m.earliest_review_time IS NULL OR m.release_year<=cast(substr(m.earliest_review_time,1,4) as int)+1)
 GROUP BY m.imdb_id ORDER BY reviews DESC''',
}
def params(id,field):return {'id':id,'record':(id or '').split(':')[-1],'field':field}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('query',choices=SQL)
    p.add_argument('id',nargs='?')
    p.add_argument('field',nargs='?',default='all')
    p.add_argument('--limit',type=int,default=20)
    args=p.parse_args()
    conn=connect()
    if args.query=='field':
        print(json.dumps(dict(conn.execute('select * from movie where movie_id=?',(args.id,)).fetchone() or {}),ensure_ascii=False))
        if args.field in ('actor','director','starring'): args.query='credits'
    for r in conn.execute(SQL[args.query]+' LIMIT :limit',{**params(args.id,args.field),'limit':args.limit}):
        print(json.dumps(dict(r),ensure_ascii=False))
