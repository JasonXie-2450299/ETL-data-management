#!/usr/bin/env bash
set -euo pipefail
umask 077
source "$HOME/.local/movies-a/env.sh"
cd "$MOVIES_HOME"
case "${1:-status}" in
    start)
        if ! gs_ctl status -D "$PGDATA" >/dev/null 2>&1; then
            gs_ctl start -D "$PGDATA" -Z single_node -w -t 90 -l "$GAUSSLOG/gaussdb.log"
        fi
        gsql -d postgres -p "$PGPORT" -h "$PGHOST" -X -At -v ON_ERROR_STOP=1 -c 'SELECT version();'
        ;;
    stop)
        gs_ctl stop -D "$PGDATA" -m fast -w -t 90
        ;;
    status)
        gs_ctl status -D "$PGDATA"
        ;;
    sql)
        shift
        exec gsql -X -d "$PGDATABASE" -p "$PGPORT" -h "$PGHOST" -v ON_ERROR_STOP=1 "$@"
        ;;
    *) echo 'Use start, status, stop or sql' >&2; exit 2 ;;
esac

