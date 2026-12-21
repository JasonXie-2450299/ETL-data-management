#!/usr/bin/env bash
set -euo pipefail
umask 077
dir="$(cd "$(dirname "$0")" && pwd)"
source "$dir/env.sh"
if [[ $EUID -eq 0 || "$(uname -m)" != x86_64 ]]; then echo 'Requires x86_64 Linux, regular account.' >&2; exit 2; fi
mkdir -p "$MOVIES_HOME"/{compat,packages,log,socket} "$GAUSSHOME"
chmod 700 "$MOVIES_HOME" "$PGHOST"
install -m 600 "$dir/env.sh" "$MOVIES_HOME/env.sh"
cd "$MOVIES_HOME/packages"
echo '954f1d790b0479fccfe60b64418cb4fb385830e729670ba1949e69a359ac90ed  verified.deb' | sha256sum -c -
if ! [[ -x "$GAUSSHOME/bin/gs_initdb" ]]; then
    dpkg-deb -x verified.deb payload
    tar -xf payload/usr/opengauss/openGauss* -C "$GAUSSHOME" --no-same-owner
fi
if [[ ! -e /usr/lib/x86_64-linux-gnu/libaio.so.1 && -e /usr/lib/x86_64-linux-gnu/libaio.so.1t64 ]]; then
    ln -snf /usr/lib/x86_64-linux-gnu/libaio.so.1t64 "$MOVIES_HOME/compat/libaio.so.1"
fi
for database_program in gaussdb gs_initdb gsql gs_ctl; do
    file="$GAUSSHOME/bin/$database_program"
    ldd "$file" | grep -E 'not found' || true
done
gs_initdb --version
gsql --version

