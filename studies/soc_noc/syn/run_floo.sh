#!/bin/bash
# the published router with the settings of run_syn.sh, one after the other
cd $S/work_soc_noc/syn
FI="ext/axi/axi_pkg.sv ext/cc/cc_pkg.sv ext/floo/floo_pkg.sv $(ls ext/cc/*.sv | grep -v cc_pkg | tr '\n' ' ') $(ls ext/floo/*.sv | grep -v floo_pkg | tr '\n' ' ') rtl/floo_try.sv"
for p in "$@"; do
  s=$(date +%s)
  FLOW_ROOT=$PWD/out CPUS=1 PARAMS="$p" FILES="$FI" timeout 600 nice -n 10 flow/run_orfs.sh floo_try asap7 1000 60 synth
  rc=$?
  PARAMS="$p" FLOW_ROOT=$PWD/out timeout 300 flow/synth_sta.sh floo_try asap7 1000 > out/floo_try_${p// /}.sta.txt 2>&1
  echo "floo_try $p rc=$rc $(( $(date +%s) - s )) s" >> out/log.txt
done
