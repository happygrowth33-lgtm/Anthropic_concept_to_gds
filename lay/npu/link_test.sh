#!/bin/bash
# Tests of the compute die's link end against the base die's:   link_test.sh <name of the log> <func|bw|lanes> [VAR=value ...]
S=$S; N=lay/npu; cd $N/link; log=$N/sim/$1.log; kind=$2; shift 2
env PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/lay_npu JOBS=1 SIM_OPT=-O1 RESULTS=$S/build/lay_npu/results HOST=model "$@" timeout 5000 python tb/link/run.py $kind > $log 2>&1; echo "rc $?"
grep -E "^  *\*\* test_link.*(FAIL)|AssertionError|%Error|error:|test functions" $log | cut -c30-220 | awk '!s[$0]++' | tail -30
