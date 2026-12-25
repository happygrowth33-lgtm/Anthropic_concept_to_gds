#!/bin/bash
# All tests of my RTL, one after the other, one processor: tests.sh [<step> ...]   steps: rst aon chain func real
# Straight on the machine: the scheduler gives what builds under build/lay_* its share, a container of my own gets next to nothing.
S=$S; cd lay/die; mkdir -p tests
for t in ${*:-rst aon chain func}; do
  case $t in
    rst)   c="python tb/hbf_die/run.py rst NCH=3" ;;
    aon)   c="SEEDS='1 2' tb/hbf_die_parts/run.sh aon rtl; SEEDS=1 tb/hbf_die_parts/run.sh aon fault" ;;
    chain) c="SEEDS='1 2 3' tb/hbf_die_parts/run.sh chain" ;;
    func)  c="SIM_OPT=-O1 python tb/hbf_die/run.py func NCH=3" ;;
    real)  c="SIM_OPT=-O1 python tb/hbf_die/run.py real NCH=1 PL_LG=4 BLK_LG=4 LB_W=2 SPARES=2 AREA_LG=10 BOOT_LIMIT=200000 STAGES=4" ;;
  esac
  date -u +"%H:%M:%S start $t" >> tests/log; (cd lay/rtl_die; PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/lay_die JOBS=1 bash -c "$c") > tests/$t.log 2>&1; date -u +"%H:%M:%S end $t, exit code $?" >> tests/log
done
