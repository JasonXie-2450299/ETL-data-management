"""Synchronous adapter for member A's FastAPI dispatcher."""
import json
import os
import re
import threading
from common import B, WORK, VERSIONS, catalog, check, read, release_pin, start_spark, measure

PERIOD = {'month':'month(review_date)', 'quarter':'quarter(review_date)', 'weekday':'weekday(review_date)+1'}


def query(qid, params, detail=False):
    p = catalog.validate(qid,params)
    if qid=='Q16':
        expr = {'month':'month(release_date)', 'quarter':'quarter(release_date)',
                'weekday':'weekday(release_date)+1'}[p['grain']]
        return (f'SELECT {expr} AS period_no, count(*) AS movie_count FROM dim_movie '
                "WHERE precision='day' AND year(release_date)=? GROUP BY 1 ORDER BY 1", [p['year']])
    if qid=='Q01' and not detail:
        return ('SELECT release_year,movie_count,product_count,review_count FROM ads_release_year '
                'WHERE release_year BETWEEN ? AND ? ORDER BY release_year',[p['start_year'],p['end_year']])
    if qid in ('Q02','Q07'):
        table, n = ('fact_review','count(*)') if detail else ('dws_score_day','sum(n)')
        if qid=='Q02':
            expr = PERIOD[p['grain']]
            avg = 'sum(score)/count(*)' if detail else 'sum(score*n)/sum(n)'
            cols = f'{expr} AS period_no, {n} AS review_count, round({avg},3) AS avg_score'
        else:
            cols = f'score, {n} AS review_count'
        return f'SELECT {cols} FROM {table} WHERE review_year=? GROUP BY 1 ORDER BY 1',[p['year']]
    # Use A's fixed SQL and escaping for the portable joins and filters.
    sql, args = catalog.bind(qid,p)
    if qid=='Q11' and not re.search(r'\bORDER BY\s+product_count\s+DESC\s*,',sql,re.I):
        sql += ', scope_audit.category ASC'
    return sql,args


def catalog_sql():
    """Review copy. Spark binds the parameters at runtime, including escaped LIKE values."""
    sections = []
    for qid,item in catalog.BY_ID.items():
        sql,args = query(qid,{})
        sections.append(f"-- {qid} {item['name']}\n-- args = {json.dumps(args,ensure_ascii=False)}\n{sql};\n")
    return '\n'.join(sections)


class Reader:
    def __init__(self,edition,events=False):
        pointer = read(WORK/(edition+'.json'))
        database = pointer['database']
        check(re.fullmatch('movies_b_'+edition+'_[a-f0-9]{10}',database),'Invalid database')
        if edition != 'demo':
            check(pointer['manifest_sha256']==release_pin(edition)['manifest_sha256'],'Unfrozen Hive release')
        self.spark,self.info = start_spark(events=events)
        self.spark.catalog.setCurrentDatabase(database)
        meta = self.spark.table('release_info').collect()
        check(len(meta)==1 and meta[0].dataset==edition and meta[0].version==VERSIONS[edition]
              and meta[0].manifest_sha256==pointer['manifest_sha256'],'Hive release mismatch')
        self.version = meta[0].version
        self.info.update(database=database,manifest_sha256=meta[0].manifest_sha256)

    def labels_ready(self):
        if not self.spark.catalog.tableExists('review_sentiment'):
            return False
        edition = next(e for e,v in VERSIONS.items() if v == self.version)
        if edition == 'demo':
            return False
        ref = read(B/'results'/edition/'labels.json')
        pin = release_pin(edition)
        if (ref['version'] != self.version or ref['manifest_sha256'] != pin['manifest_sha256']
                or ref['unique_ids'] != pin['reviews'] or ref['method_version'] != 'en-body-count-v1'):
            return False
        counts = self.spark.sql("""SELECT label,method_version,count(*) AS n FROM review_sentiment
                                    GROUP BY label,method_version""").collect()
        return {(r.label,r.method_version):r.n for r in counts} == {
            (k,ref['method_version']):v for k,v in ref['labels'].items()}

    def execute(self, req, group='api', detail=False):
        check(req['version']==self.version,'数据版本不同')
        qid = req['query_id']
        p = catalog.validate(qid,req['params'])
        if qid == 'Q16':
            check(self.version == VERSIONS['v3'], 'Q16 requires a movies-v3 warehouse')
        if qid == 'Q15' and not self.labels_ready():
            return dict(engine='spark',version=self.version,query_id=qid,params=p,
                        status='unavailable',rows=[],row_count=None,elapsed_ms=None,
                        error='Spark 缺少同版完整的评论情感标签。'), None
        sql,args = query(qid,p,detail)
        rows,ms,frame = measure(self.spark,lambda:self.spark.sql(sql,args=args),group,qid)
        return dict(engine='spark',version=self.version,query_id=qid,params=p,
                    status='ok',rows=rows,row_count=len(rows),elapsed_ms=ms,error=None),frame


_lock = threading.RLock()
_reader = None


def initialize():
    global _reader
    with _lock:
        if _reader is None:
            edition = os.environ.get('MOVIES_B_EDITION',os.environ.get('EDITION','sample'))
            check(edition in VERSIONS,'Unknown edition')
            _reader = Reader(edition)
        return _reader


def spark_reader(req):
    with _lock:
        return initialize().execute(req)[0]
