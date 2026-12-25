#!/bin/bash
# run.sh <name> <command ...>: one run on merge/repo (REPO=<folder> another state of it, merge/runs/<name>), alone (all runs of this script wait for each other), nice 10, log in merge/log/<name>.log.
# BUILD_ROOT=build/merge_<first part of the name up to the first dot>. Adds a row to merge/results/runs.tsv (rows.py makes the rows of evidence out of it).
S=$S; n=$1; shift
export PATH=$S/eda/bin:$PATH JOBS=${JOBS:-1} BUILD_ROOT=${BUILD_ROOT:-$S/build/merge_${n%%.*}}
exec 9> merge/log/lock; flock 9
while [ $(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo) -lt ${NEED:-2500} ]; do sleep 20; done
cd ${REPO:-merge/repo}; t0=$(date -u +%d-%H:%M); s=$(date +%s); c=$(git rev-parse --short HEAD); d=$(git status --short rtl tb | wc -l)
nice -n 10 "$@" > merge/log/$n.log 2>&1; r=$?
echo -e "$n\t$c\t$d\t$t0\t$(( $(date +%s) - s ))\t$r\t$*\t$(env | grep -E '^(DEC|CASE|SEED|SEEDS|MGT|DAT|HOLD|HOST|HBF|NPU|FUNC|MODEL|LAYERS|EXPERTS|ATT|STAGE|RING|TOK|NAME|TR|PACK|SEQ|HRATE|LONG|COCOTB_TEST_FILTER|BUILD_ONLY|PLUS|MINUTES)=' | tr '\n' ' ')\t$(grep -a -o 'TESTS=[0-9]* PASS=[0-9]* FAIL=[0-9]* SKIP=[0-9]*' merge/log/$n.log | tr '\n' ';')" >> merge/results/runs.tsv
echo "rc $r $(date -u +%H:%M)" >> merge/log/$n.log
case $BUILD_ROOT in $S/build/merge_*) find $BUILD_ROOT \( -name '*.o' -o -name '*.gch' -o -name '*__pch*' \) -delete;; esac     # the disk is small, ccache has them
