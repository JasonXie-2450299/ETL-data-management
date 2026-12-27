"""Contract and negative tests. Network and JVM are unnecessary."""
import asyncio
from contextlib import asynccontextmanager
import csv
import gzip
import os
import sqlite3
import unittest
from unittest.mock import Mock, patch
import json
import tempfile
from pathlib import Path

from common import A,B,WORK,catalog, compare, equal, measure, read, save, stages, summarize
from export_labels import export
from source_check import sha
from spark_reader import query, catalog_sql
from team_bench import check_history, execute, group, probe
from warehouse import TABLES, verify


class ContractTests(unittest.TestCase):
    def test_page_does_not_fill_from_another_run(self):
        from benchmark_history import read_benchmarks
        data = read(B/'results/team/sample/benchmarks.json')
        data.update(run_id='test-run',phase='optimized')
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            save(d/'exchange/benchmarks.json',data)
            web = read_benchmarks(d,'opengauss','sample',data['version'])
            self.assertEqual(check_history(data,web)['exchange_matches'],42)
            web['records'].reverse()
            self.assertEqual(check_history(data,web)['exchange_matches'],42)
            for changed in (dict(source='local'),dict(run_id='other'),dict(phase='baseline'),dict(runs=4)):
                tampered = dict(web,records=[dict(web['records'][0],**changed),*web['records'][1:]])
                with self.assertRaises(ValueError):
                    check_history(data,tampered)

    def test_team_lifespan(self):
        import team_api
        events = []

        @asynccontextmanager
        async def graph_lifespan(app):
            events.append('graph start')
            try:
                yield {'graph': 'ready'}
            finally:
                events.append('graph close')

        async def use_app(app):
            async with app.router.lifespan_context(app) as state:
                self.assertEqual(state,{'graph':'ready'})

        with patch.dict(os.environ,{'MOVIES_B_EDITION':'sample','EDITION':'sample'}), \
             patch('team_api.initialize') as init,patch('member_c.api.create_app') as create:
            reader = init.return_value
            reader.version = 'movies-v1-sample'
            reader.spark.stop.side_effect = lambda:events.append('spark stop')
            create.return_value.router.lifespan_context = graph_lifespan
            with self.assertRaises(ValueError):
                team_api.create_app('v1')
            init.assert_not_called()
            asyncio.run(use_app(team_api.create_app('sample')))
            self.assertEqual(events,['graph start','graph close','spark stop'])

    def test_phase_required_before_query(self):
        with patch('team_bench.request') as request:
            for phase in (None,'','unspecified'):
                with self.assertRaisesRegex(ValueError,'phase'):
                    execute('http://localhost','v1',dict(phase=phase),{})
            request.assert_not_called()

    def test_export_label_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root/'release/sample'
            part = source/'reviews/part-000.jsonl.gz'
            part.parent.mkdir(parents=True)
            with gzip.open(part,'wt',encoding='utf8') as f:
                for key in ('id1','id2'):
                    f.write(json.dumps({'logical_review_id':key})+'\n')
            save(source/'manifest.json',{'files':{'reviews/part-000.jsonl.gz':{'sha256':sha(part)}}})
            pointer = dict(database='test',manifest_sha256=sha(source/'manifest.json'))
            save(root/'sample.json',pointer)
            save(root/'sample/quality.json',dict(**pointer,counts={'fact_review':2},method_version='v1',
                 labels={'positive':1,'unknown':1},stats={'coverage':0.5}))
            file = root/'labels/test/part-000.csv'
            file.parent.mkdir(parents=True)
            with patch.multiple('export_labels',A=root,WORK=root,RESULTS=root),patch('builtins.print'):
                header = 'logical_review_id,label,method_version\nid1,positive,v1\n'
                file.write_text(header+'id2,unknown,v1\n',encoding='utf8')
                export('sample')
                receipt = read(root/'sample/labels.json')
                self.assertEqual(receipt['unique_ids'],2)
                for row in ('id1,unknown,v1','id3,unknown,v1','id2,unknown,v2',''):
                    file.write_text(header+row,encoding='utf8')
                    with self.assertRaises(ValueError):
                        export('sample')
                    self.assertEqual(sha(root/'exchange/movies-v1-sample/review_sentiment.csv'),receipt['sha256'])

    def test_probe_results(self):
        with patch('team_bench.request') as request,patch('team_bench.save') as save_probe,patch('builtins.print'):
            for name in ('Q01','outage'):
                request.return_value = read(B/'results/team/sample'/(name+'.json'))
                probe('http://localhost','sample',name)
                self.assertEqual(save_probe.call_args.args[1],request.return_value)
            missing = next(r for r in request.return_value['results'] if r['status']!='ok')
            missing['elapsed_ms']=0
            with self.assertRaises(ValueError):
                probe('http://localhost','sample','outage')

    def test_team_run_metadata(self):
        config = dict(hardware='unit',cache='warm',spark='test',neo4j='test',opengauss='test',extra='private',phase='optimized')
        cat = dict(version='movies-v1-sample',mode='compare',queries=[{'id':'Q01'}],
                   stats=dict(movies=8,products=20,reviews=8285))
        response = read(B/'results/team/sample/Q01.json')
        with tempfile.TemporaryDirectory() as directory, patch('team_bench.B',Path(directory)), \
             patch('team_bench.request',side_effect=[cat]+[response]*6),patch('builtins.print'):
            execute('http://localhost','sample',config,{'Q01':{}},custom=True)
            out = Path(directory)/'results/team/sample/custom'
            env = read(out/'environment.json')
            summary = read(out/'benchmarks.json')
            self.assertEqual(env['started_utc'],summary['started_utc'])
            self.assertEqual(summary['phase'],'optimized')
            self.assertEqual(env['run_id'],summary['run_id'])
            self.assertTrue(summary['run_id'].startswith('team-sample-'))
            self.assertEqual(read(out/'exchange.json')['records'],[])
            self.assertEqual(env['started_utc'],read(out/'raw.json')[0]['started_utc'])
            self.assertNotIn('extra',env['configuration'])
            self.assertFalse(summary['all_defaults_matched'])
            self.assertFalse((out.parent/'benchmarks.json').exists())
        cat['stats']['reviews']=5810
        with patch('team_bench.request',return_value=cat),patch('team_bench.save') as write:
            with self.assertRaisesRegex(ValueError,'release counts'):
                execute('http://localhost','sample',config,{'Q01':{}})
            write.assert_not_called()

    def test_collect_before_timer_stop(self):
        calls = []
        row = Mock()
        row.asDict.side_effect = lambda: calls.append('asDict') or {}
        frame = Mock()
        frame.collect.side_effect = lambda: calls.append('collect') or [row]
        with patch('common.time.perf_counter_ns',side_effect=lambda:calls.append('clock') or 0), \
             patch.object(catalog,'normalize',side_effect=lambda q,r:calls.append('normalize')):
            measure(Mock(),lambda:calls.append('sql') or frame,'group','Q01')
        self.assertEqual(calls,['clock','sql','collect','clock','asDict','normalize'])

    def test_event_log_attempt(self):
        def event(tag, **fields):
            return json.dumps(dict(Event='SparkListener'+tag, **fields))
        log = [event('ApplicationStart',**{'App ID':'a1'}),
               event('JobStart', **{'Stage IDs':[7],'Properties':{'spark.jobGroup.id':'Q02'}}),
               event('StageSubmitted',**{'Stage Info':{'Stage ID':7,'Submission Time':14}}),
               event('TaskStart',**{'Stage ID':7,'Task Info':{'Executor ID':'2','Host':'h','Launch Time':19}}),
               event('StageCompleted',**{'Stage Info':{'Stage ID':7,'Completion Time':45}})]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'a1_1').write_text('\n'.join(log),encoding='utf8')
            row, = stages('a1',root)
            self.assertEqual((row['stage'],row['first_task_delay_ms'],row['stage_wall_ms']),(7,5,31))
            (root/'a2').write_text(log[0],encoding='utf8')
            with self.assertRaises(ValueError):
                stages('a2',root)
            (root/'a1_2.inprogress').write_text('',encoding='utf8')
            self.assertEqual(stages('a1',root),[row])
            (root/'a1_2').write_text('\n'.join(log),encoding='utf8')
            with self.assertRaises(ValueError):
                stages('a1',root)

    def test_q11_reference_order(self):
        sql,args=query('Q11',{})
        self.assertEqual(sql.count('scope_audit.category ASC'),1)
        rows = read(A/'results/opengauss/sample/reference_results.json')['Q11']
        self.assertEqual([x['category'] for x in rows if x['product_count']==1],['明确非电影','其他'])
        db=sqlite3.connect(':memory:')
        db.execute('CREATE TABLE scope_audit(category,product_count,raw_reviews,valid_reviews,dedup_reviews,quarantine_reviews)')
        db.executemany('INSERT INTO scope_audit VALUES (?,1,1,1,1,0)',[('other',),('non_movie',)])
        self.assertEqual([r[0] for r in db.execute(sql,args)],['明确非电影','其他'])
        db.close()

    def test_outage(self):
        req=dict(query_id='Q01',version='unit',params=catalog.validate('Q01',{}))
        engines=['spark','opengauss','neo4j']
        for missing in engines:
            present=[dict(**req,engine=k,status='ok',elapsed_ms=1,rows=[],row_count=0,error=None)
                     for k in engines if k!=missing]
            result=compare(req,present)
            self.assertEqual(result['status'],'partial')
            self.assertIsNone(result['consistent'])
            missing_row=next(r for r in result['results'] if r['engine']==missing)
            self.assertIsNone(missing_row['elapsed_ms'])
            self.assertIsNone(missing_row['row_count'])
            self.assertFalse(group(lambda _:result,req)[1])

    def test_query_catalog(self):
        self.assertEqual(set(catalog.BY_ID),{f'Q{i:02}' for i in range(1,17)})
        self.assertEqual((B/'sql/queries.sql').read_text(encoding='utf8'),catalog_sql())
        for q in catalog.BY_ID:
            sql,values = query(q,{})
            self.assertEqual(sql.count('?'),len(values))
        sql,args = query('Q03',{'title':"O'Brien_%!"})
        self.assertNotIn("O'Brien",sql)
        self.assertEqual(args[0],"%O'Brien!_!%!!%")
        self.assertEqual(query('Q14',{'size':'3'})[1][0],'3')
        self.assertIn('weekday(review_date)+1',query('Q02',{'grain':'weekday'})[0])

    def test_q16_release_date_groups(self):
        # Exercise the production Spark query shape against an independent calendar.
        from datetime import date
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE dim_movie(release_year INTEGER, release_date TEXT, precision TEXT);
            INSERT INTO dim_movie VALUES (2000,'2001-01-01','day'),(2001,'2001-04-01','day'),
              (2001,'2001-04-02','day'),(2001,NULL,'year'),(2001,'2002-01-01','day');
        """)
        for key, fn in [('year',lambda d:d.year),('month',lambda d:d.month),
                        ('quarter',lambda d:(d.month-1)//3+1),('weekday',lambda d:d.weekday())]:
            db.create_function(key,1,lambda s, fn=fn:fn(date.fromisoformat(s)) if s else None)
        for grain, rows in [('month',[(1,1),(4,2)]), ('quarter',[(1,1),(2,2)]), ('weekday',[(1,2),(7,1)])]:
            sql,args = query('Q16',dict(year=2001,grain=grain))
            self.assertEqual(db.execute(sql,args).fetchall(),rows)
        with self.assertRaises(ValueError):
            query('Q16',dict(grain='year'))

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
            self.assertEqual(set(ref),set(catalog.BASE_IDS))
            self.assertEqual(sum(x['review_count'] for x in ref['Q02']),887 if edition=='sample' else 114985)
            self.assertEqual(sum(x['review_count'] for x in ref['Q07']),1939 if edition=='sample' else 126722)
            self.assertEqual(sum(x['page_count'] for x in ref['Q12']),20)

    def test_v3_frozen_reference_and_date_totals(self):
        from common import release_pin
        pin = release_pin('v3')
        self.assertEqual(pin['version'],'movies-v3')
        manifest = A/'results/manifests/v3/manifest.json'
        self.assertEqual(sha(manifest),pin['manifest_sha256'])
        quality = read(manifest)['quality']
        self.assertEqual(pin['reviews'],quality['reviews']['review_rows'])
        self.assertGreater(quality['films_with_release_date'],0)
        self.assertGreater(quality['role_rows']['starring'],0)
        labels = read(B/'results/v3/labels.json')
        self.assertEqual((labels['version'],labels['manifest_sha256'],labels['unique_ids']),
                         (pin['version'],pin['manifest_sha256'],pin['reviews']))
        ref = read(A/'results/opengauss/v3/reference_results.json')
        self.assertEqual(set(ref),set(catalog.BASE_IDS))
        self.assertTrue(all(row['starring_count'] is None or 0 < row['starring_count'] <= row['movie_count']
                            for row in ref['Q05']))
        movie, = (r for r in ref['Q11'] if r['category']=='电影')
        self.assertEqual(movie['product_count'],quality['products'])
        self.assertEqual(movie['dedup_reviews'],quality['reviews']['source_rows'])
        self.assertEqual(sum(r['review_count'] for r in ref['Q12']),quality['reviews']['potter_reviews'])
        self.assertEqual(sum(r['page_count'] for r in ref['Q12']),quality['potter_pages'])
        dates = read(A/'results/opengauss/v3/release_dates.json')
        totals = set()
        for grain, bound in [('month',12),('quarter',4),('weekday',7)]:
            periods = [row['period_no'] for row in dates[grain]]
            self.assertEqual(periods, sorted(set(periods)))
            self.assertTrue(all(1 <= x <= bound for x in periods))
            totals.add(sum(row['movie_count'] for row in dates[grain]))
        self.assertEqual(len(totals),1)
        self.assertTrue(0 < totals.pop() <= quality['films_with_release_date'])

    def test_v2_reference_grains_and_missing_starring(self):
        from common import release_pin
        pin = release_pin('v2')
        self.assertEqual((pin['version'],pin['reviews']),('movies-v2',645264))
        manifest = A/'results/manifests/v2/manifest.json'
        self.assertEqual(sha(manifest),pin['manifest_sha256'])
        labels = read(B/'results/v2/labels.json')
        self.assertEqual((labels['version'],labels['manifest_sha256'],labels['unique_ids']),
                         (pin['version'],pin['manifest_sha256'],pin['reviews']))
        ref = read(A/'results/opengauss/v2/reference_results.json')
        self.assertEqual(set(ref),set(catalog.BASE_IDS))
        self.assertTrue(ref['Q05'])
        self.assertTrue(all(row['starring_count'] is None for row in ref['Q05']))
        movies, = (r for r in ref['Q11'] if r['category']=='电影')
        self.assertEqual((movies['product_count'],movies['dedup_reviews']),(21918,1291792))
        self.assertEqual(sum(r['review_count'] for r in ref['Q12']),3325)

    def test_q05_partial_starring_evidence(self):
        # Execute the exact portable statement used by the Spark reader.
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE dim_person(identity_key TEXT, canonical_name TEXT);
            CREATE TABLE work_credit(work_id TEXT, identity_key TEXT, credit_role TEXT);
            INSERT INTO dim_person VALUES ('p1','Same Name'),('p2','Same Name');
            INSERT INTO work_credit VALUES ('w1','p1','actor'),('w2','p1','actor'),
                ('w1','p1','starring'),('w1','p2','actor');
        """)
        sql, args = query('Q05',{'actor':'Same Name'})
        self.assertEqual(db.execute(sql,args).fetchall(),
                         [('Same Name',2,1,'p1'),('Same Name',1,None,'p2')])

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
        for q in catalog.BASE_IDS:
            sql,values = catalog.bind(q,{})
            if q=='Q11':
                sql,args=query(q,{})
            rows = catalog.normalize(q,db.execute(sql,values).fetchall())
            self.assertTrue(equal(q,rows,result[q]),q)
        db.close()


if __name__=='__main__':
    unittest.main()
