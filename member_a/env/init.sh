#!/usr/bin/env bash
set -euo pipefail
umask 077
dir="$(cd "$(dirname "$0")" && pwd)"
source "$HOME/.local/movies-a/env.sh"
if [[ $EUID -eq 0 ]]; then echo 'Run as a regular user.' >&2; exit 2; fi
install -m 700 "$dir/control.sh" "$MOVIES_HOME/control.sh"
cd "$MOVIES_HOME"
if [[ -e "$PGDATA/PG_VERSION" ]] && ! grep -q '^# Movies-A private instance' "$PGDATA/postgresql.conf"; then
    echo 'Existing unrecognized instance. No database settings were changed.' >&2
    exit 2
fi
if [[ ! -e "$PGDATA/PG_VERSION" ]]; then
    # A random local credential never appears in argv, stdout or a project file.
    python3 - <<'PY'
import os,secrets
from pathlib import Path
folder=Path(os.environ['MOVIES_HOME'])
secret='Aa7!'+secrets.token_hex(13)
with (folder/'init.secret').open('x') as f:f.write(secret+'\n')
with (folder/'pgpass').open('x') as f:f.write('*:'+os.environ['PGPORT']+':*:'+os.environ['PGUSER']+':'+secret+'\n')
PY
    gs_initdb -D "$PGDATA" -E UTF8 --locale=C --nodename=movies_a_node --auth-local=peer --auth-host=sha256 --pwfile="$MOVIES_HOME/init.secret"
    unlink "$MOVIES_HOME/init.secret"
fi
if ! grep -q '^# Movies-A private instance' "$PGDATA/postgresql.conf"; then
    cat >> "$PGDATA/postgresql.conf" <<CONF

# Movies-A private instance
port = $PGPORT
listen_addresses = '127.0.0.1'
unix_socket_directory = '$PGHOST'
unix_socket_permissions = 0700
password_encryption_type = 2
max_connections = 40
shared_buffers = 256MB
max_process_memory = 3GB
work_mem = 32MB
maintenance_work_mem = 128MB
standard_conforming_strings = on
timezone = 'UTC'
log_timezone = 'UTC'
CONF
fi
if ! gs_ctl status -D "$PGDATA" >/dev/null 2>&1; then
    gs_ctl start -D "$PGDATA" -Z single_node -w -t 90 -l "$GAUSSLOG/gaussdb.log"
fi
admin=(gsql -h "$PGHOST" -p "$PGPORT" -d postgres -X -v ON_ERROR_STOP=1 -At)
if ! probe=$("${admin[@]}" -c 'SELECT 1;' 2>&1); then
    if [[ "$probe" != *"Please use"*"ALTER ROLE"*"before other operations"* ]]; then
        printf '%s\n' "$probe" >&2
        exit 1
    fi
    python3 - <<'PY'
import os, secrets, subprocess
from pathlib import Path
folder=Path(os.environ['MOVIES_HOME'])
user=os.environ['PGUSER']
port=os.environ['PGPORT']
secret='Qk9!'+secrets.token_hex(13)
command='ALTER ROLE "'+user.replace('"','""')+'" PASSWORD \''+secret+'\';\n'
proc=subprocess.run(['gsql','-X','-v','ON_ERROR_STOP=1','-h',os.environ['PGHOST'],'-p',port,'-d','postgres'],
    text=True,input=command,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
if proc.returncode:
    raise SystemExit('Password initialization failed: '+proc.stderr.replace(secret,'[hidden]'))
with (folder/'pgpass').open('w') as f:f.write('*:'+port+':*:'+user+':'+secret+'\n')
PY
fi
if ! "${admin[@]}" -c "SELECT datname FROM pg_database WHERE datname='movies_a';" | grep -qx movies_a; then
    "${admin[@]}" -c "CREATE DATABASE movies_a ENCODING 'UTF8' DBCOMPATIBILITY 'PG';"
fi
"$MOVIES_HOME/control.sh" sql -At -c "SELECT current_database(),current_user,pg_encoding_to_char(encoding),datcompatibility FROM pg_database WHERE datname=current_database();"

