#!/bin/bash
# Pins of my cores without waiting for a layout: ports only, supplies, pin places -> try/<run>/pins.txt. Then joints.py says whether neighbours meet.
cd lay/npu
for b in ${*:-npu_act_seg npu_edge_a npu_edge_b npu_mid_core}; do
  run=${b}_asap7_1000_cg; st=1; [ -s try/$run/stub.v ] && [ -z "$NEW" ] && st=2
  STUB=$st NICE=3 SHARES=16384 MAX=1500 python3 try.py $run > try/$b.out 2>&1; echo "$b: $(grep -c pins: try/$run/flow.log) windows, $(grep -c '^ERROR\|^\[ERROR' try/$run/flow.log) errors, $(date -u +%H:%M)"
done
