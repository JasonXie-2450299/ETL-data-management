"""One-host HDFS + Spark local-cluster integration check. All services are temporary."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from py4j.java_gateway import JavaGateway, GatewayParameters, launch_gateway

ROOT = Path(__file__).resolve().parent
JAR = ROOT/'work/cluster/hadoop-client-minicluster-3.3.4.jar'
JAR_SHA256 = 'cd8a1703393946c302bb3a52d0fcd23f6f8ded4554bc0dac5d2ee673dbe2b40e'


def run(tmp, edition):
    import pyspark
    if not JAR.is_file():
        raise FileNotFoundError(f'Missing {JAR.name}. See README.md for the test runtime download.')
    home = Path(os.getenv('SPARK_HOME',Path(pyspark.__file__).parent))
    # Use a private Spark home so worker logs and app files never go into the installation.
    tmp_home = tmp/'spark'
    for part in ['bin','jars','sbin']:
        if (home/part).exists():
            shutil.copytree(home/part,tmp_home/part)
    with JAR.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=JAR_SHA256:
            raise ValueError('Unexpected Hadoop test runtime')
    java = str(Path(os.environ['JAVA_HOME'])/'bin/java')
    port,proc = launch_gateway(classpath=f'{JAR}:{tmp_home}/jars/*', java_path=java,
        javaopts=['-Xmx640m','-XX:ActiveProcessorCount=3',f'-Dtest.build.data={tmp}',
                  '--add-opens=java.base/java.lang=ALL-UNNAMED'],
        die_on_exit=True, return_proc=True,redirect_stderr=sys.stderr,redirect_stdout=sys.stdout,cwd=str(tmp))
    gateway = JavaGateway(gateway_parameters=GatewayParameters(port=port))
    cluster = None
    try:
        h = gateway.jvm.org.apache.hadoop
        conf = h.hdfs.HdfsConfiguration()
        conf.set('hdfs.minidfs.basedir',str(tmp/'hdfs'))
        for k in ['dfs.namenode.http-address','dfs.datanode.http.address','dfs.datanode.address','dfs.datanode.ipc.address']:
            conf.set(k,'127.0.0.1:0')
        conf.setInt('dfs.replication',2)
        cluster = h.hdfs.MiniDFSCluster.Builder(conf).numDataNodes(2).build()
        cluster.waitActive()
        uri = cluster.getFileSystem().getUri().toString()
        print('HDFS',uri,'DataNodes',cluster.getDataNodes().size())
        env = dict(os.environ,SPARK_HOME=str(tmp_home),SPARK_LOCAL_IP='127.0.0.1',
                   MOVIES_WORK=str(tmp/'driver'),MOVIES_EXTERNAL_HIVE='',MOVIES_CLUSTER_LAB='1',
                   MOVIES_MASTER='local-cluster[2,1,1024]',MOVIES_HDFS_ROOT=uri+'/movies',
                   PYSPARK_SUBMIT_ARGS=(
                       f'--driver-memory 1500m --conf spark.executor.memory=640m --conf spark.hadoop.fs.defaultFS={uri} '
                       '--conf spark.hadoop.dfs.replication=2 --conf spark.executor.cores=1 '
                       '--conf spark.rpc.netty.dispatcher.numThreads=2 --conf spark.driver.bindAddress=127.0.0.1 '
                       '--conf spark.executor.extraJavaOptions=-XX:ActiveProcessorCount=2 '
                       '--conf spark.driver.extraJavaOptions=-XX:ActiveProcessorCount=4 pyspark-shell'))
        for name in ('warehouse','bench','export_labels'):
            subprocess.run([sys.executable,'-Bu',str(ROOT/(name+'.py')),edition],env=env,
                           cwd=tmp,check=True,timeout=1200)
        out = ROOT/'results/cluster'/edition
        stages = json.loads((out/'stages.json').read_bytes())
        workers = {w['executor'] for s in stages for w in s['workers']}
        if len(workers-{'driver'})!=2:
            raise RuntimeError(f'Not all executors ran tasks: {workers}')
        storage = json.loads((out/'storage.json').read_bytes())
        blocks = [b for t in storage['tables'].values() for f in t['files'] for b in f['block_nodes']]
        if not blocks or any(len(set(b))<2 for b in blocks):
            raise RuntimeError('Expected two DataNodes per non-empty Parquet block')
        print('Verified',len(blocks),'replicated blocks and executors',sorted(workers))
    finally:
        if cluster is not None:
            cluster.shutdown()
        gateway.shutdown()
        proc.terminate()
        proc.wait(timeout=15)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('edition',choices=['sample','v1','v2','v3'],nargs='?',default='sample')
    with tempfile.TemporaryDirectory(prefix='movies-b-') as folder:
        run(Path(folder),parser.parse_args().edition)
