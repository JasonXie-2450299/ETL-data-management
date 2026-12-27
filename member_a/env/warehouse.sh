#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source "$HOME/.local/movies-a/env.sh"
export PYTHONIOENCODING=utf-8
export MOVIES_DSN="host=$PGHOST port=$PGPORT dbname=$PGDATABASE connect_timeout=10"
if [[ "${1:-}" == "ping" ]]; then
  python3 -B -c "import sys;sys.path.insert(0,'app');from db import *;d=database('opengauss','sample');print(d.sql('select version() as engine, current_database() as db, cast(? as int) as parameter',(42,)));d.close()"
  exit
fi
case "${1:-}" in
  pair) exec python3 -B app/pair_experiment.py ;;
  load|qa|bench|serve|sentiment) job="$1"; shift; exec python3 -B "app/$job.py" --engine opengauss "$@" ;;
  *) echo 'Use ping, load, qa, bench, pair, sentiment, or serve' >&2; exit 2;;
esac

