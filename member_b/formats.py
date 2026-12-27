"""Run the same UTC review queries over four layouts of the upstream pool."""
import time
from common import B, WORK, read, save, start_spark, stages, measure, summarize, check, digest, catalog


def experiment():
    source = read(B/'results/upstream.json')
    out = B/'results/formats'
    out.mkdir(exist_ok=True,parents=True)
    spark, env = start_spark(hive=False,events=True)
    env.update(scope=source['scope'], manifest_sha256=source['manifest_sha256'], rows=source['dedup'])
    base = (WORK/'layouts').as_posix()
    raw = (spark.read.schema('time_unix LONG, score DECIMAL(3,1)').option('header',True)
           .option('mode','FAILFAST').csv((WORK/'upstream').as_posix()+'/*.csv'))
    raw.createOrReplaceTempView('source_csv')
    for name in ('flat','partitioned'):
        w = raw.selectExpr('time_unix','score','year(timestamp_seconds(time_unix)) AS review_year')
        if name=='partitioned':
            writer = w.repartition(16,'review_year').write.partitionBy('review_year')
        else:
            writer = w.repartition(8).write
        writer.mode('overwrite').parquet(base+'/'+name)
        spark.read.parquet(base+'/'+name).createOrReplaceTempView(name)
    spark.sql("""SELECT review_year, month(timestamp_seconds(time_unix)) period_no, score, count(*) n
                 FROM partitioned GROUP BY 1,2,3""").coalesce(1).write.mode('overwrite').parquet(base+'/dws')
    spark.read.parquet(base+'/dws').createOrReplaceTempView('dws')
    for name in ('flat','partitioned','dws'):
        n = spark.sql('SELECT '+('sum(n)' if name=='dws' else 'count(*)')+' FROM '+name).first()[0]
        check(n==source['dedup'], name)
    records = []
    for qid in ('Q02','Q07'):
        params = catalog.validate(qid,{})
        year = params['year']
        queries = {}
        for name in ('source_csv','flat','partitioned','dws'):
            dws = name=='dws'
            freq = 'sum(n)' if dws else 'count(*)'
            where = 'year(timestamp_seconds(time_unix))' if name=='source_csv' else 'review_year'
            cols = 'score' if qid=='Q07' else ('period_no' if dws else 'month(timestamp_seconds(time_unix)) AS period_no')
            cols += ', '+freq+' AS review_count'
            if qid=='Q02':
                score = 'sum(n*score)/sum(n)' if dws else 'avg(score)'
                cols += f', round({score},3) AS avg_score'
            queries[name] = f'SELECT {cols} FROM {name} WHERE {where} = {year} GROUP BY 1 ORDER BY 1'
        times = {name:[] for name in queries}
        expected = None
        for i in range(6):
            # Rotate order to spread the effect of operating system caching.
            order = list(queries)
            j = i % len(order)
            for name in order[j:]+order[:j]:
                rows, ms, frame = measure(spark,lambda:spark.sql(queries[name]),f'{qid}-{name}-{i}',qid)
                if expected is None:
                    expected = rows
                    check(sum(x['review_count'] for x in rows)==source[f'year_{year}'],qid)
                    save(out/(qid+'.json'), rows)
                check(expected==rows, (qid,name,rows))
                times[name].append(ms)
                if not i:
                    (out/f'{qid}_{name}.txt').write_text(frame._jdf.queryExecution().executedPlan().toString(),encoding='utf8')
            print(qid, i,flush=True)
        for name, values in times.items():
            records.append(dict(query_id=qid,params=params,layout=name,sql=queries[name],rows=len(expected),
                                result_sha256=digest(expected),warmup_ms=values[0],**summarize(values[1:])))
    spark.stop()
    save(out/'stages.json',stages(env['app_id']))
    save(out/'comparison.json',dict(environment=env,records=records))


if __name__ == '__main__':
    experiment()
