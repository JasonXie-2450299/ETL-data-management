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
WORK = B/'work'
sys.path.insert(0, str(A/'app'))
import catalog
from fastapi_adapter import compare, _same

VERSIONS = {'demo':'local-hp14', 'sample':'movies-v1-sample', 'v1':'movies-v1'}


def read(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = path.with_suffix('.tmp')
    stage.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)+'\n', encoding='utf8')
    stage.replace(path)


def check(condition, msg):
    if not condition:
        raise ValueError(msg)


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
    if hive:
        if not os.getenv('MOVIES_EXTERNAL_HIVE'):
            builder = (builder.config('spark.sql.warehouse.dir',(WORK/'hive').as_posix())
                       .config('spark.hadoop.javax.jdo.option.ConnectionURL',
                               f"jdbc:derby:;databaseName={WORK/'metastore'};create=true"))
        builder = builder.enableHiveSupport()
    if events:
        (WORK/'events').mkdir(exist_ok=True)
        builder = (builder.config('spark.eventLog.enabled','true')
                   .config('spark.eventLog.compress','false')
                   .config('spark.eventLog.dir',(WORK/'events').as_posix()))
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel('ERROR')
    if hive:
        spark.sql('SHOW DATABASES').collect()
    info = dict(started_utc=datetime.now(timezone.utc).isoformat(), startup_ms=elapsed(t),
                spark=spark.version, java=spark._jvm.java.lang.System.getProperty('java.version'),
                python=platform.python_version(), os=platform.platform(), cpus=os.cpu_count(),
                master=spark.sparkContext.master, app_id=spark.sparkContext.applicationId,
                driver_memory=spark.sparkContext.getConf().get('spark.driver.memory','default'),
                cache='No persist/cache. OS page cache retained.', warmup=1, repeats=5,
                settings={k:spark.conf.get('spark.sql.'+k) for k in
                          ['session.timeZone','shuffle.partitions','catalogImplementation',
                           'adaptive.enabled','parquet.compression.codec']})
    print('Spark ready',info,flush=True)
    return spark,info


def stages(app_id):
    """First task delay per submitted stage, kept separate from driver wall time."""
    group, submitted, end, first = {}, {}, {}, {}
    with (WORK/'events'/app_id).open(encoding='utf8') as f:
        for line in f:
            evt = json.loads(line)
            tag = evt.get('Event')
            if tag == 'SparkListenerJobStart':
                name = (evt.get('Properties') or {}).get('spark.jobGroup.id')
                if name:
                    for k in evt['Stage IDs']:
                        group.setdefault(k,name)
            elif tag in ('SparkListenerStageSubmitted','SparkListenerStageCompleted'):
                s = evt['Stage Info']
                k = s['Stage ID']
                if tag.endswith('Submitted'):
                    submitted[k] = s['Submission Time']
                else:
                    end[k] = s['Completion Time']
            elif tag=='SparkListenerTaskStart':
                first.setdefault(evt['Stage ID'],evt['Task Info']['Launch Time'])
    return [dict(group=group[k], stage=k, first_task_delay_ms=first[k]-v,
                 stage_wall_ms=end[k]-v) for k,v in submitted.items() if k in group and k in first and k in end]


def measure(spark, frame_fn, name, qid):
    spark.sparkContext.setJobGroup(name,name)
    t = time.perf_counter_ns()
    frame = frame_fn()
    result = catalog.normalize(qid,[r.asDict() for r in frame.collect()])
    ms = elapsed(t)
    return result,ms,frame
