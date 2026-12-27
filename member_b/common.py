import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import sys
import time
from datetime import datetime, timezone

B = Path(__file__).resolve().parent
A = B.parent/'member_a'
WORK = Path(os.environ.get('MOVIES_WORK', B/'work')).resolve()
RESULTS = B/'results'
if os.getenv('MOVIES_CLUSTER_LAB')=='1':
    RESULTS = RESULTS/'cluster'
sys.path.insert(0, str(A/'app'))
import catalog
from fastapi_adapter import compare, _same

VERSIONS = {'demo':'local-hp14', 'sample':'movies-v1-sample', 'v1':'movies-v1', 'v2':'movies-v2', 'v3':'movies-v3'}
TIMER = 'spark.sql submission through collect() return, excluding Row.asDict and catalog.normalize'


def read(path):
    return json.loads(path.read_bytes())


def public_path(text):
    return text.replace(B.parent.as_posix(),'<repo>').replace(B.parent.as_uri()[7:],'<repo>')


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = path.with_suffix('.tmp')
    stage.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)+'\n', encoding='utf8')
    stage.replace(path)


def check(condition, msg):
    if not condition:
        raise ValueError(msg)


def release_pin(edition):
    pins = read(A/'deliverables/release_verification.json')
    packages = [p for p in pins['packages'] if p['edition']==edition]
    expected = 'movies-v1' if edition=='sample' else VERSIONS[edition]
    check(len(packages)==1 and packages[0].get('version',pins['version'])==expected,
          'Missing or ambiguous release pin')
    return packages[0]


def elapsed(start):
    return round((time.perf_counter_ns() - start)/1e6, 4)


def digest(rows):
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()).hexdigest()


def summarize(values):
    check(len(values)==5, 'Need five measurements')
    return dict(runs=5, times_ms=values, median_ms=statistics.median(values),
                mean_ms=round(statistics.mean(values),5),min_ms=min(values),max_ms=max(values))


def equal(qid, left, right):
    return len(left)==len(right) and all(
        _same(col['type'], a[col['key']], b[col['key']])
        for a,b in zip(left,right) for col in catalog.BY_ID[qid]['columns'])


def start_spark(hive=True, events=False):
    from pyspark.sql import SparkSession
    t = time.perf_counter_ns()
    WORK.mkdir(exist_ok=True)
    master = os.getenv('MOVIES_MASTER','local[4]')
    builder = (SparkSession.builder.appName('Movies-B').master(master)
               .config('spark.ui.enabled','false').config('spark.ui.showConsoleProgress','false')
               .config('spark.sql.session.timeZone','UTC').config('spark.sql.ansi.enabled','true')
               .config('spark.sql.shuffle.partitions',os.getenv('MOVIES_SHUFFLE','8'))
               .config('spark.sql.parquet.compression.codec','snappy'))
    remote = os.getenv('MOVIES_HDFS_ROOT')
    if hive:
        if remote:
            check(remote.startswith('hdfs://'), 'MOVIES_HDFS_ROOT must be hdfs://')
            builder = builder.config('spark.sql.warehouse.dir',remote.rstrip('/')+'/hive')
        if not os.getenv('MOVIES_EXTERNAL_HIVE'):
            if not remote:
                builder = builder.config('spark.sql.warehouse.dir',(WORK/'hive').as_posix())
            builder = builder.config('spark.hadoop.javax.jdo.option.ConnectionURL',
                                     f"jdbc:derby:;databaseName={WORK/'metastore'};create=true")
        builder = builder.enableHiveSupport()
    if events:
        (WORK/'events').mkdir(exist_ok=True)
        builder = (builder.config('spark.eventLog.enabled','true')
                   .config('spark.eventLog.compress','false')
                   .config('spark.eventLog.rolling.enabled','false')
                   .config('spark.eventLog.dir',(WORK/'events').resolve().as_uri()))
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel('ERROR')
    if hive:
        spark.sql('SHOW DATABASES').collect()
    info = dict(started_utc=datetime.now(timezone.utc).isoformat(), startup_ms=elapsed(t),
                spark=spark.version, java=spark._jvm.java.lang.System.getProperty('java.version'), timer=TIMER,
                event_log='file://<driver>/work/events' if events else None,
                fs_default=spark._jsc.hadoopConfiguration().get('fs.defaultFS'),
                python=platform.python_version(), os=platform.platform(), cpus=os.cpu_count(),
                master=spark.sparkContext.master, app_id=spark.sparkContext.applicationId,
                driver_memory=spark.sparkContext.getConf().get('spark.driver.memory','default'),
                cache='No persist/cache. OS page cache retained.', warmup=1, repeats=5,
                settings={k:spark.conf.get('spark.sql.'+k) for k in
                          ['session.timeZone','shuffle.partitions','catalogImplementation',
                           'adaptive.enabled','parquet.compression.codec']})
    print('Spark ready',info,flush=True)
    return spark,info


def stages(app_id, directory=None):
    """Read the driver's completed event file. YARN may append an attempt ID."""
    root = directory or WORK/'events'
    paths = [p for p in root.iterdir() if p.is_file() and
             (p.name==app_id or p.name.startswith(app_id+'_')) and not p.name.endswith('.inprogress')]
    check(len(paths)==1, f'{app_id}: expected one completed Spark event file, got {len(paths)}')
    group, submitted, end, first, tasks = {}, {}, {}, {}, {}
    actual = None
    with paths[0].open(encoding='utf8') as f:
        for line in f:
            evt = json.loads(line)
            tag = evt.get('Event')
            if tag == 'SparkListenerApplicationStart':
                actual = evt.get('App ID')
            elif tag == 'SparkListenerJobStart':
                name = (evt.get('Properties') or {}).get('spark.jobGroup.id')
                if name:
                    for k in evt['Stage IDs']:
                        group.setdefault(k,name)
            elif tag in ('SparkListenerStageSubmitted','SparkListenerStageCompleted'):
                s = evt['Stage Info']
                k = s['Stage ID'],s.get('Stage Attempt ID',0)
                if tag.endswith('Submitted'):
                    submitted[k] = s['Submission Time']
                else:
                    end[k] = s['Completion Time']
            elif tag=='SparkListenerTaskStart':
                k = evt['Stage ID'],evt.get('Stage Attempt ID',0)
                t = evt['Task Info']
                first.setdefault(k,t['Launch Time'])
                worker = (t['Executor ID'],t['Host'])
                counts = tasks.setdefault(k,{})
                counts[worker] = counts.get(worker,0)+1
    check(actual==app_id,f'Unexpected Spark application {actual}, expected {app_id}')
    result = [dict(app_id=app_id,group=group[k[0]],stage=k[0],attempt=k[1],
                   first_task_delay_ms=first[k]-v,stage_wall_ms=end[k]-v,
                   workers=[dict(executor=e,host=h,tasks=n) for (e,h),n in sorted(tasks[k].items())])
              for k,v in submitted.items() if k[0] in group and k in first and k in end]
    check(result,f'{app_id}: no completed grouped stages')
    return result


def measure(spark, frame_fn, name, qid):
    spark.sparkContext.setJobGroup(name,name)
    t = time.perf_counter_ns()
    frame = frame_fn()
    rows = frame.collect()
    ms = elapsed(t)
    result = catalog.normalize(qid,[r.asDict() for r in rows])
    return result,ms,frame
