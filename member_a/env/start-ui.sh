#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
"$HOME/.local/movies-a/control.sh" start
exec bash "$here/warehouse.sh" serve --edition v1 --port "${1:-8765}"

