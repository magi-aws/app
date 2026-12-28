#!/usr/bin/env bash
# Single-use cluster. Only the build user and postgres can reach the socket.
set -euo pipefail
bin=${PG_BIN:-$(pg_config --bindir)}
base=$(mktemp -d /tmp/magi-pg-XXXXXXXX)
runner=()
if [[ $EUID == 0 ]]; then
  chown postgres "$base"
  runner=(runuser -u postgres --)
fi
cleanup() {
  if [[ -f $base/db/postmaster.pid ]]; then
    "${runner[@]}" "$bin/pg_ctl" -D "$base/db" -m fast -w stop || return 1
  fi
  rm -rf -- "$base"
}
trap cleanup EXIT
"${runner[@]}" "$bin/initdb" -D "$base/db" -U postgres --auth-local=trust --auth-host=reject --encoding=UTF8 --locale=C
"${runner[@]}" "$bin/pg_ctl" -D "$base/db" -l "$base/server.log" -o "-k $base -c listen_addresses=''" -w start
export IAC_TEST_POSTGRES_URL="postgresql://postgres@/postgres?host=$base"
bash "$(dirname "$0")/test.sh"
