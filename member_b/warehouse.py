import argparse
import os
import re
import sys
import time
from uuid import uuid4

from common import A, B, WORK, RESULTS, VERSIONS, read, save, check, release_pin, start_spark, elapsed, public_path
from source_check import sha

TABLES = {
    'movies': ('dim_movie','work_id'), 'product_edition': ('dim_edition','asin'),
    'product_page': ('product_page','asin'), 'identity': ('dim_person','identity_key'),
    'work_credit': ('work_credit','work_id,identity_key,credit_role'),
    'movie_genre': ('movie_genre','work_id,genre'), 'audit': ('scope_audit','category'),
    'product_audit': ('product_audit','asin'), 'harry_potter': ('hp_work','work_id'),
    'harry_potter_evidence': ('hp_evidence','asin')
}
REVIEW = """work_id STRING, record_number LONG, asin STRING, user_id STRING, profile_name STRING,
helpfulness STRING, helpful_votes LONG, total_votes LONG, score DECIMAL(3,1), time_unix LONG,
summary STRING, text STRING, movie_id STRING, edition_id STRING, source_review_id STRING,
logical_review_id STRING, review_time_utc STRING, helpfulness_ratio DOUBLE, source_part STRING, source_line LONG"""


def verify(edition):
    folder = WORK/'demo' if edition=='demo' else A/'release'/edition
    manifest = folder/'manifest.json'
    check(manifest.is_file(),f'Missing {manifest}')
    checksum = sha(manifest)
    if edition!='demo':
        sys.path.insert(0,str(A/'tools'))
        from release import verify as verify_files
        check(release_pin(edition)['manifest_sha256']==checksum,'Unfrozen manifest')
        verify_files(folder, edition=edition, manifest_sha256=checksum)
    m = read(manifest)
    check(m['dataset']==edition and m['version']==('movies-v1' if edition=='sample' else VERSIONS[edition]),'Wrong dataset')
    if edition=='demo':
        check(all(sha(folder/k)==v['sha256'] for k,v in m['files'].items()),'Changed demo')
    return folder,checksum,m


def statements(name):
    sql = (B/'sql'/name).read_text(encoding='utf8')
    return [s.strip() for s in re.sub(r'(?m)^--.*','',sql).split(';') if s.strip()]


def ods(spark, folder, db, m):
    base = 'file:'+folder.as_posix()
    remote = os.getenv('MOVIES_HDFS_ROOT')
    if remote:
        check(remote.startswith('hdfs://'),'Expected hdfs:// URI')
        base = remote.rstrip('/')+'/'+db+'/ods'
        path = spark._jvm.org.apache.hadoop.fs.Path
        target = path(base)
        fs = target.getFileSystem(spark._jsc.hadoopConfiguration())
        check(not fs.exists(target), 'Destination exists')
        fs.mkdirs(target.getParent())
        fs.copyFromLocalFile(False,False,path('file:'+folder.as_posix()),target)
    else:
        check(spark.sparkContext.master.startswith('local['),'Cluster mode requires MOVIES_HDFS_ROOT')
    reader = spark.read.options(header=True,multiLine=True,quote='"',escape='"',mode='FAILFAST',
                                inferSchema=False,encoding='UTF-8',maxCharsPerColumn=16777216)
    for name in TABLES:
        filename = name+'.csv'+('.gz' if name=='product_audit' else '')
        frame = reader.csv(base+'/'+filename)
        check(frame.columns==m['files'][filename]['columns'],filename)
        frame.createOrReplaceTempView('ods_'+name)
    reviews = [base+'/'+k for k in m['files'] if k.startswith('reviews/') and k.endswith('.jsonl.gz')]
    spark.read.schema(REVIEW).option('mode','FAILFAST').json(reviews).createOrReplaceTempView('ods_reviews')
    return base


def audit(spark,m):
    counts, violations = {}, {}
    for k,(table,key) in TABLES.items():
        expected = m['files'][k+'.csv'+('.gz' if k=='product_audit' else '')]['rows']
        n, unique = spark.sql(f'SELECT count(*), count(DISTINCT {key}) FROM {table}').first()
        check(n==unique==expected,(table,n,unique,expected))
        counts[table] = n
    expected = sum(v['rows'] for k,v in m['files'].items() if k.startswith('reviews/'))
    counts['fact_review'] = spark.table('fact_review').count()
    check(expected==counts['fact_review'],'Fact count')
    for stmt in statements('checks.sql'):
        bad = spark.sql(stmt).first().asDict()
        violations.update(bad)
        check(all(n==0 for n in bad.values()),bad)
    stats = spark.sql("""SELECT min(review_year) first_year,max(review_year) last_year,
       sum(if(total_votes=0,1,0)) zero_votes, sum(if(trim(text)='',1,0)) blank_body,
       count(DISTINCT asin) reviewed_asins, count(DISTINCT work_id) reviewed_works
       FROM fact_review""").first().asDict()
    if m['dataset']=='v3':
        stats['dated_works'] = spark.sql('SELECT count(release_date) FROM dim_movie').first()[0]
        stats['starring_links'] = spark.sql("SELECT count(*) FROM work_credit WHERE credit_role='starring'").first()[0]
        check(stats['dated_works']==m['quality']['films_with_release_date'], 'Day-level dates')
        check(stats['starring_links']==m['quality']['role_rows']['starring'], 'Starring links')
    stats['unreviewed_works'] = counts['dim_movie']-stats['reviewed_works']
    stats['leading_zero_asin'] = spark.sql("SELECT count(*) FROM dim_edition WHERE asin LIKE '0%'").first()[0]
    labels = dict(spark.sql('SELECT label,count(*) FROM review_sentiment GROUP BY label').collect())
    unique, wrong = spark.sql("""SELECT count(DISTINCT logical_review_id),
        count_if(NOT (method_version <=> 'en-body-count-v1'))
        FROM review_sentiment""").first()
    check(sum(labels.values())==unique==expected and wrong==0 and
          set(labels)<={'unknown','positive','negative','neutral'},'Label key or version mismatch')
    stats['coverage'] = round(1-labels.get('unknown',0)/expected,6)
    return dict(counts=counts,violations=violations,stats=stats,labels=labels,method_version='en-body-count-v1')


def storage(spark, base):
    """Record actual catalog locations and the files visible through Hadoop."""
    def files(uri):
        path = spark._jvm.org.apache.hadoop.fs.Path(uri)
        fs = path.getFileSystem(spark._jsc.hadoopConfiguration())
        listing = fs.listFiles(path,True)
        rows = []
        while listing.hasNext():
            item = listing.next()
            row = dict(file=public_path(item.getPath().toString()),bytes=item.getLen(),
                       replicas=item.getReplication())
            if uri.startswith('hdfs://'):
                row['block_nodes'] = [list(block.getNames()) for block in item.getBlockLocations()]
            rows.append(row)
        return sorted(rows,key=lambda r:r['file'])

    tables = {}
    for table in sorted([t for t,_ in TABLES.values()]+['fact_review','dws_score_day',
                         'ads_release_year','review_sentiment','release_info']):
        desc = {r.col_name:r.data_type for r in spark.sql('DESCRIBE TABLE EXTENDED '+table).collect()}
        location = desc['Location']
        if base.startswith('hdfs://'):
            check(location.startswith('hdfs://'),f'{table} is outside HDFS')
        tables[table] = dict(location=public_path(location),provider=desc['Provider'],files=files(location))
    return dict(ods_uri=public_path(base),ods_files=files(base),tables=tables)


def load(edition):
    folder, checksum, m = verify(edition)
    db = 'movies_b_'+edition+'_'+uuid4().hex[:10]
    spark,info = start_spark()
    start = time.perf_counter_ns()
    out = RESULTS/edition
    try:
        spark.sql('CREATE DATABASE '+db)
        spark.catalog.setCurrentDatabase(db)
        base = ods(spark,folder,db,m)
        for stmt in statements('model.sql'):
            print(stmt.splitlines()[0],flush=True)
            spark.sql(stmt)
        qa = audit(spark,m)
        version = VERSIONS[edition]
        spark.sql("""CREATE TABLE release_info USING PARQUET AS SELECT :v version, :e dataset,
                  :h manifest_sha256, :src ods_uri, :n review_rows, :w works, current_timestamp() loaded_at""",
                  args=dict(v=version,e=edition,h=checksum,src=base,n=qa['counts']['fact_review'],w=qa['counts']['dim_movie']))
        check(spark.table('release_info').first().version==version,'release info')
        labels_path = (base.rsplit('/',1)[0]+'/labels' if base.startswith('hdfs://') else (WORK/'labels'/db).as_posix())
        spark.table('review_sentiment').coalesce(1).write.option('header',True).csv(labels_path)
        if labels_path.startswith('hdfs://'):
            path = spark._jvm.org.apache.hadoop.fs.Path
            source = path(labels_path)
            fs = source.getFileSystem(spark._jsc.hadoopConfiguration())
            dest = WORK/'labels'/db
            dest.parent.mkdir(parents=True,exist_ok=True)
            fs.copyToLocalFile(False,source,path('file:'+dest.as_posix()),True)
        save(out/'storage.json',dict(database=db,**storage(spark,base)))
        save(out/'quality.json',dict(version=version,dataset=edition,manifest_sha256=checksum,
             database=db,load_ms=elapsed(start),environment=info, **qa))
        save(WORK/(edition+'.json'),dict(database=db,manifest_sha256=checksum,labels=labels_path))
        print('Ready',db,qa)
        print('Labels',labels_path)
    finally:
        spark.stop()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('edition',choices=VERSIONS)
    load(parser.parse_args().edition)
