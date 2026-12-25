#!/bin/bash
# the same bring-ups with the builds that exist: RTL and netlist of the synthesis front end
. "$(dirname "$(readlink -f "$0")")"/../env.sh
W=$(dirname "$(readlink -f "$0")")/..
rm -rf $W/steps/rtl $W/steps/read; mkdir -p $W/steps/rtl/tb/ucie $W/steps/rtl/rtl
cp -r $S/ucie_repo/tb/ucie/adapter $W/steps/rtl/tb/ucie/; cp -r $S/ucie_repo/rtl/ucie $W/steps/rtl/rtl/; cp $S/ucie_repo/rtl/ram_1r1w.sv $W/steps/rtl/rtl/
cp -r $W/asread/tree $W/steps/read
for k in rtl read; do
  cat $W/steps/same_steps.py >> $W/steps/$k/tb/ucie/adapter/test_ucie_adapter.py
  [ $k = rtl ] && B=$S/build/ucie_a || B=$S/build/ucie_a_read
  sed -i "s/+verilator+rand+reset+2/+verilator+rand+reset+0/" $W/steps/$k/tb/ucie/adapter/run.py; grep -c "rand+reset+0" $W/steps/$k/tb/ucie/adapter/run.py
  ( cd $W/steps/$k; BUILD_ROOT=$B RESULTS=$W/steps/res_$k REUSE=1 TESTCASE=${T:-same_steps} nice -n 10 python3 -B tb/ucie/adapter/run.py func > $W/steps/$k.log 2>&1 )
  grep -h "^ucie_adapter_\|made from\|rror" $W/steps/$k.log | cut -c1-200 | head -5
  grep -h "STEPS" $W/steps/$k.log > $W/steps/$k.txt
done
wc -l $W/steps/rtl.txt $W/steps/read.txt; diff $W/steps/rtl.txt $W/steps/read.txt && echo "no difference"
