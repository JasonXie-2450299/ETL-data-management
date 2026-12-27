"""Offline Q15 API replay with a real SQLite release and optional local Spark / Neo4j."""
import argparse
from pathlib import Path
import sys
from urllib.parse import unquote
from fastapi.testclient import TestClient
from member_c import api
from member_c.graph.reader import Neo4jReader
from fastapi_adapter import create_app
from serve import Service
from sentiment import handoff

sys.path.append(str(api.MEMBER_B))
from common import B, VERSIONS, check, digest, read, save, start_spark
from spark_reader import Reader
from warehouse import REVIEW, statements, verify


def spark_adapter(spark, edition):
    """Execute B's actual label SQL on the release, auditing each rebuilt label."""
    folder, _, manifest = verify(edition)
    src, receipt = handoff(edition)
    # Hadoop Path takes literal Unicode file names and escapes them internally.
    def uri(path):
        return unquote(path.resolve().as_uri())

    paths = [uri(folder / name) for name in manifest['files'] if name.startswith('reviews/')]
    facts = spark.read.schema(REVIEW).option('mode', 'FAILFAST').json(paths)
    facts.select('work_id', 'logical_review_id', 'text').createOrReplaceTempView('fact_review')
    csv = spark.read.options(header=True, multiLine=True, escape='"', mode='FAILFAST')
    csv.csv(uri(folder/'movies.csv')).createOrReplaceTempView('dim_movie')
    prefix = 'CREATE TABLE review_sentiment USING PARQUET AS'
    stmt, = [sql for sql in statements('model.sql') if sql.startswith(prefix)]
    spark.sql(stmt[len(prefix):]).createOrReplaceTempView('review_sentiment')
    spark.catalog.cacheTable('review_sentiment')
    spark.read.options(header=True,mode='FAILFAST').csv(uri(src)).createOrReplaceTempView('handoff')
    n, distinct, errors = spark.sql("""
        SELECT count(*), count(DISTINCT a.logical_review_id),
               sum(CASE WHEN a.label=b.label AND a.method_version=b.method_version THEN 0 ELSE 1 END)
        FROM review_sentiment a FULL OUTER JOIN handoff b ON a.logical_review_id=b.logical_review_id
    """).first()
    check(n == distinct == receipt['unique_ids'] and errors == 0, 'Spark CSV label mismatch')
    # Use the production execute() against isolated temporary views, without a Hive pointer.
    reader = Reader.__new__(Reader)
    reader.spark, reader.version = spark, VERSIONS[edition]
    return (lambda req: reader.execute(req)[0]), dict(version=spark.version, master=spark.sparkContext.master,
            labels=n, distinct_keys=distinct, label_mismatches=errors, csv_sha256=receipt['sha256'],
            storage='local temporary views, cached review_sentiment')


def replay(edition, graph, spark):
    service = Service('sqlite', edition)
    ref = read(B/'results'/edition/'positive.json')
    adapters = {}
    report = dict(version=service.version, reference=f'member_b/results/{edition}/positive.json',
                  reference_source=read(B/'results'/edition/'labels.json').get('source','Spark SQL review_sentiment'),
                  stats=service.stats, queries=[])
    if spark:
        adapters['spark'], report['spark'] = spark_adapter(spark, edition)
    if graph:
        adapters['neo4j'] = graph.execute
    with TestClient(create_app(service, adapters)) as client:
        cat = client.get('/api/catalog').json()
        check(client.get('/').status_code == 200 and any(q['id']=='Q15' for q in cat['queries']), 'Web catalog')
        request = dict(version=service.version, query_id='Q15')
        invalid = [dict(request,params={'min_positive':0}), dict(request,version='unfrozen')]
        check(all(client.post('/api/query',json=q).status_code == 400 for q in invalid), 'Invalid payload')
        report['invalid_requests_rejected'] = len(invalid)
        for params in [{}, {'min_positive':ref[2]['positive_reviews'],'limit':3}, {'min_positive':2000000}]:
            res = client.post('/api/query',json=dict(request, params=params)).json()
            expected = [r for r in ref if r['positive_reviews']>=params.get('min_positive',1)][:params.get('limit',20)]
            check(res['status']=='partial' and res['consistent'] is None, 'No openGauss in offline replay')
            successes = {r['engine']:r for r in res['results'] if r['status']=='ok'}
            check(set(successes)==set(adapters)|{'sqlite'}, [(r['engine'],r['status'],r['error']) for r in res['results']])
            check(all(r['rows']==expected for r in successes.values()),'Result mismatch')
            report['queries'].append(dict(params=res['params'],status=res['status'],row_count=len(expected),
                result_sha256=digest(expected), elapsed_ms={k:r['elapsed_ms'] for k,r in successes.items()}))
            print(report['queries'][-1],flush=True)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('edition', choices=['sample','v1','v2','v3'])
    p.add_argument('--neo4j', action='store_true')
    p.add_argument('--spark', action='store_true')
    p.add_argument('--output',type=Path,required=True)
    a = p.parse_args()
    graph = spark = None
    try:
        if a.neo4j:
            graph = Neo4jReader(version=VERSIONS[a.edition])
        if a.spark:
            spark, _ = start_spark(hive=False)
        save(a.output, replay(a.edition, graph, spark))
    finally:
        if graph:
            graph.close()
        if spark:
            spark.stop()


if __name__ == '__main__':
    main()
