#!/bin/bash
# mgrun.sh <log name> <run.py arguments>: my copy of the merged form
W=$S/work_hbf_boot
export PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/hbf_boot/mg JOBS=1 PYTHONDONTWRITEBYTECODE=1
cd $W/mg; n=$1; shift
echo "start $(date -u +%H:%M:%S) $*" > $W/$n.time
nice -n 10 python tb/hbf_boot/run.py "$@" > $W/$n.log 2>&1
echo "exit $? $(date -u +%H:%M:%S)" >> $W/$n.time
