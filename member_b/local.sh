#!/usr/bin/env bash
# Optional WSL launcher for this computer's offline PySpark runtime.
set -eu
cd "$(dirname "$0")"
runtime="$PWD/work/linux/runtime"
if [ -d "$runtime/usr/lib/jvm/java-17-openjdk-amd64" ]; then
  export JAVA_HOME="$runtime/usr/lib/jvm/java-17-openjdk-amd64"
fi
if [ -d "$PWD/../../../warehouse/.runtime/pyspark" ]; then
  export PYTHONPATH="$PWD/../../../warehouse/.runtime${PYTHONPATH:+:$PYTHONPATH}"
  export SPARK_HOME="$PWD/../../../warehouse/.runtime/pyspark"
fi
export SPARK_LOCAL_IP=127.0.0.1
export PYSPARK_PYTHON=python3
export PYSPARK_SUBMIT_ARGS="--driver-memory 3g pyspark-shell"
exec python3 -Bu "$@"
