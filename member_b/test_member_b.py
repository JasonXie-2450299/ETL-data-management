"""Contract and negative tests. Network and JVM are unnecessary."""
import csv
import sqlite3
import unittest

from common import A,B,WORK,catalog, equal, read, summarize
from spark_reader import query, catalog_sql
from team_bench import group
from warehouse import TABLES, verify


class ContractTests(unittest.TestCase):
    def test_query_catalog(self):
        self.assertEqual(len(catalog.BY_ID),14)
        self.assertEqual((B/'sql/queries.sql').read_text(encoding='utf8'),catalog_sql())
        for q in catalog.BY_ID:
            sql,values = query(q,{})
            self.assertEqual(sql.count('?'),len(values))
        sql,args = query('Q03',{'title':"O'Brien_%!"})
        self.assertNotIn("O'Brien",sql)
        self.assertEqual(args[0],"%O'Brien!_!%!!%")
        self.assertEqual(query('Q14',{'size':'3'})[1][0],'3')
        self.assertIn('weekday(review_date)+1',query('Q02',{'grain':'weekday'})[0])

    def test_invalid_params(self):
        for q,x in [('Q00',{}),('Q01',{'start_year':2011,'end_year':2000}),
                    ('Q07',{'year':2020}),('Q14',{'size':3}),('Q03',{'limit':True}),
                    ('Q01',{'sql':'x'}),('Q02',{'grain':'year'})]:
            with self.assertRaises(ValueError):
                query(q,x)

    def test_benchmark(self):
        req = dict(query_id='Q01',version='unit',params=catalog.validate('Q01',{}))
        def invoke(r):
            results = [dict(**r,engine=k,row_count=0,rows=[],status='ok',elapsed_ms=2.0,error=None)
                       for k in ('spark','neo4j','opengauss')]
            return dict(**r,status='matched',consistent=True,results=results)
        raw,stats = group(invoke,req)
        self.assertEqual((len(raw),len(stats),stats[0]['runs']),(6,3,5))
        self.assertEqual(summarize([9,2,1,8,4])['median_ms'],4)
        for bad in [dict(status='unavailable'),dict(version='other'),dict(elapsed_ms=None),
                    dict(row_count=1),dict(elapsed_ms=float('nan'))]:
            def failed(r):
                resp = invoke(r)
                resp['results'][0].update(bad)
                return resp
            self.assertEqual(group(failed,req)[1],[])

    def test_published_reference_shape(self):
        for edition in ['sample','v1']:
            ref=read(A/'results/opengauss'/edition/'reference_results.json')
            self.assertEqual(set(ref),set(catalog.BY_ID))
            self.assertEqual(sum(x['review_count'] for x in ref['Q02']),887 if edition=='sample' else 114985)
            self.assertEqual(sum(x['review_count'] for x in ref['Q07']),1939 if edition=='sample' else 126722)
            self.assertEqual(sum(x['page_count'] for x in ref['Q12']),20)

    @unittest.skipUnless((B/'results/demo/reference_results.json').exists() and (WORK/'demo').exists(),'Run local demo first')
    def test_local_sql_oracle(self):
        # A separate in-memory SQL execution for the small local fixture only.
        # The temporary database is never one of the engines in performance reports.
        import gzip,json
        from datetime import datetime,timezone
        input_dir,_,manifest=verify('demo')
        result=read(B/'results/demo/reference_results.json')
        db=sqlite3.connect(':memory:')
        db.row_factory=sqlite3.Row
        for file,(name,_) in TABLES.items():
            if file in ('product_audit','harry_potter_evidence','product_page'):
                continue
            with (input_dir/(file+'.csv')).open(encoding='utf8',newline='') as f:
                reader = csv.reader(f)
                header = ['credit_role' if k=='role' else k for k in next(reader)]
                spec = ','.join('"'+k+'" '+('NUMERIC' if k.endswith(('_year','_count','_reviews','_score','_snapshots','_refs')) else 'TEXT') for k in header)
                db.execute(f'CREATE TABLE {name} ({spec})')
                db.executemany(f"INSERT INTO {name} VALUES ({','.join('?' for _ in header)})",reader)
        db.execute('CREATE TABLE fact_review(day_id INTEGER,score REAL)')
        db.execute('CREATE TABLE dim_day(day_id INTEGER PRIMARY KEY, calendar_year, month_no, quarter_no, iso_weekday)')
        with gzip.open(input_dir/'reviews/part-000.jsonl.gz') as f:
            for row in map(json.loads,f):
                d = datetime.fromtimestamp(row['time_unix'],timezone.utc)
                k = int(d.strftime('%Y%m%d'))
                db.execute('INSERT INTO fact_review VALUES (?,?)',(k,row['score']))
                db.execute('INSERT OR IGNORE INTO dim_day VALUES (?,?,?,?,?)',(k,d.year,d.month,(d.month-1)//3+1,d.isoweekday()))
        for q in catalog.BY_ID:
            sql,values = catalog.bind(q,{})
            if q=='Q11':
                sql += ',scope_audit.category'
            rows = catalog.normalize(q,db.execute(sql,values).fetchall())
            self.assertTrue(equal(q,rows,result[q]),q)
        db.close()


if __name__=='__main__':
    unittest.main()
