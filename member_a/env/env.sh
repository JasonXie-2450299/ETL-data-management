# shellcheck shell=bash
export MOVIES_HOME="$HOME/.local/movies-a"
export GAUSSHOME="$MOVIES_HOME/gauss"
export LD_LIBRARY_PATH="$GAUSSHOME/lib:$MOVIES_HOME/compat${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PATH="$GAUSSHOME/bin:$PATH"
export PGDATA="$MOVIES_HOME/data"
export GAUSSLOG="$MOVIES_HOME/log"
export PGHOST="$MOVIES_HOME/socket"
export PGUSER="$(id -un)"
export PGDATABASE="movies_a"
export PGPORT=15432
export PGPASSFILE="$MOVIES_HOME/pgpass"
export LANG=C.UTF-8
export LC_ALL=C.UTF-8
unset PGPASSWORD

