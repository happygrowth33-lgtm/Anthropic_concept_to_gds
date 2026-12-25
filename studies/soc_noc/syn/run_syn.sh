#!/bin/bash
# one study block after the other, one processor, a time limit for each
cd $S/work_soc_noc/syn
for j in "noc_ss_tx W 128" "noc_ss_rx W 128" "noc_gray_fifo W 128" "noc_router W 128" "noc_router W 256"; do
  set -- $j
  s=$(date +%s)
  FLOW_ROOT=$PWD/out CPUS=1 PARAMS="$2 $3" FILES="rtl/$1.sv" timeout 900 nice -n 10 flow/run_orfs.sh $1 asap7 1000 60 synth
  rc=$?
  PARAMS="$2 $3" FLOW_ROOT=$PWD/out timeout 300 flow/synth_sta.sh $1 asap7 1000 > out/$1_$2$3.sta.txt 2>&1
  echo "$j rc=$rc $(( $(date +%s) - s )) s" >> out/log.txt
done
