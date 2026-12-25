#!/bin/bash
# Tests of the strip's RTL with all real parts: test.sh <new|keep> <hbf_top|hbf_die> <arguments of its run.py>; environment as described there (CASE, SEED ...)
# B=<folder>: another build folder than build/lay_chan, so that two builds do not disturb each other. new: takes the sources as they are now; keep: those of the last time. Log: <build folder>/<bench>_<first argument>.log
S=@ROOT@ B=${B:-$S/build/lay_chan}; mkdir -p $B/repo
if [ "$1" = new ]; then lay/chan/sync.sh > /dev/null || exit 1; rm -rf $B/repo/rtl $B/repo/tb; cp -rp rtl tb $B/repo/; ln -sfn third_party $B/repo/third_party; mkdir -p $B/repo/results; fi
b=$2; shift 2; cd $B/repo; export PATH=$S/eda/bin:$PATH BUILD_ROOT=$B/$b JOBS=1
nice python3 tb/$b/run.py "$@" > $B/${b}_$1.log 2>&1; echo "rc $? $(date -u +%H:%M)" >> $B/${b}_$1.log
