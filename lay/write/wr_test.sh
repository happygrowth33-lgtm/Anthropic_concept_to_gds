#!/bin/sh
# Functional tests of the write path in our copy of the RTL. wr_test.sh <name of the log> [parameters of run.py ...]; the last line of the log is "exit <n>"
S=$(cd "$(dirname "$0")/../.." && pwd); n=$1; shift; d=$S/build/lay_write; mkdir -p $d; cd lay/rtl_write
PATH=$S/eda/bin:$PATH BUILD_ROOT=$d/$n JOBS=1 nice -n 5 python tb/hbf_wr/run.py "$@" > $d/$n.log 2>&1; echo "exit $?" >> $d/$n.log
