#!/bin/bash
# go.sh <log name> [VAR=value ...] <command ...>: runs a command in my copy (two/) and writes all of it into logs/<name>.log
W="$(cd "$(dirname "$0")" && pwd)"; S="$(cd "$W/../../../.." && pwd)"
export PATH=$S/eda/bin:$PATH CCACHE_DIR=$S/ccache JOBS=${JOBS:-1} BUILD_ROOT=${BUILD_ROOT:-$W/build} RESULTS=${RESULTS:-$W/results}
name=$1; shift
cd ${TREE:-$W/two} || exit 9
{
echo "START $(date -u +%FT%TZ)  $(uptime)"; echo "COMMAND $*"
TIMEFORMAT='TIMES real %R s, user %U s, sys %S s'
time env "$@"; rc=$?
echo "END $(date -u +%FT%TZ)  $(uptime)"; echo "RETURN CODE $rc"
} > $W/logs/$name.log 2>&1
exit $rc
