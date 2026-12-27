#!/usr/bin/env bash
# Optional WSL launcher for this computer's offline PySpark runtime.
set -eu
cd "$(dirname "$0")"
runtime="$PWD/work/linux/runtime"
if [ -z "${JAVA_HOME:-}" ] && [ -d "$runtime/usr/lib/jvm/java-17-openjdk-amd64" ]; then
  export JAVA_HOME="$runtime/usr/lib/jvm/java-17-openjdk-amd64"
fi
if [ -d "$PWD/../../../warehouse/.runtime/pyspark" ]; then
  export PYTHONPATH="$PWD/../../../warehouse/.runtime${PYTHONPATH:+:$PYTHONPATH}"
  export SPARK_HOME="${SPARK_HOME:-$PWD/../../../warehouse/.runtime/pyspark}"
fi
if [[ "${MOVIES_MASTER:-local[4]}" == local* ]]; then
  export SPARK_LOCAL_IP="${SPARK_LOCAL_IP:-127.0.0.1}"
fi
export PYSPARK_PYTHON=python3
export PYSPARK_SUBMIT_ARGS="${PYSPARK_SUBMIT_ARGS:---driver-memory 3g pyspark-shell}"
exec python3 -Bu "$@"
