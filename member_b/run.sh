#!/usr/bin/env bash
# Run from WSL or Linux. This script reads but never rewrites A's data.
set -euo pipefail
cd "$(dirname "$0")"
edition=${1:?Usage: bash run.sh demo|sample|v1|v2|v3|formats}
run() { bash local.sh "$@"; }
case "$edition" in
 demo|formats)
   if [ ! -f results/upstream.json ] || [ "$(find work/upstream -name '*.jsonl' 2>/dev/null | wc -l)" != 50 ]; then
     run source_check.py
   fi
   if [ "$edition" = formats ]; then
     run formats.py
     run charts.py formats
     exit
   fi
   run demo.py ;;
 sample|v1|v2|v3) ;;
 *) echo 'Use demo, formats, sample, v1, v2 or v3' >&2; exit 2 ;;
esac
run warehouse.py "$edition"
run bench.py "$edition"
run charts.py "$edition"
if [ "$edition" != demo ]; then
  run export_labels.py "$edition"
  run verify_results.py "$edition"
fi
run -m unittest -v test_member_b
