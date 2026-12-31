#!/usr/bin/env bash
# Single-use cluster. Only the build user and postgres can reach the socket.
set -euo pipefail
bin=${PG_BIN:-/usr/lib/postgresql/17/bin}
export PATH="$bin:$PATH"
base=$(mktemp -d /tmp/magi-pg-XXXXXXXX)
runner=()
if [[ $EUID == 0 ]]; then
  chown postgres "$base"
  runner=(runuser -u postgres --)
fi
cleanup() {
  for cluster in db restore; do
    if [[ -f $base/$cluster/postmaster.pid ]]; then
      "${runner[@]}" "$bin/pg_ctl" -D "$base/$cluster" -m fast -w stop || return 1
    fi
  done
  rm -rf -- "$base"
}
trap cleanup EXIT
for cluster in db restore; do
  "${runner[@]}" "$bin/initdb" -D "$base/$cluster" -U postgres --auth-local=trust --auth-host=reject --encoding=UTF8 --locale=C
  "${runner[@]}" "$bin/pg_ctl" -D "$base/$cluster" -l "$base/$cluster.log" -o "-k $base/$cluster -c listen_addresses=''" -w start
done
export IAC_TEST_POSTGRES_URL="postgresql://postgres@/postgres?host=$base/db"
export IAC_TEST_RESTORE_URL="postgresql://postgres@/postgres?host=$base/restore"
bash "$(dirname "$0")/test.sh"
