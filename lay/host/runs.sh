#!/bin/bash
# All layouts of the engineer `host`, from the RTL in lay/rtl_host: adds them to the queue again.   runs.sh [name ...]   (default: all)
# A run whose sources have not changed goes on from its last finished step; FRESH=--fresh starts it anew, MORE="--steps synth --tag syn"
# or any other option of lay.py add goes to every run.
# QUICK_MEM: MB of the first phase (synthesis to clock tree); blocks of 38,000 to 41,000 cells took 635 MB there and 765 MB in global routing
# IO_LATENCY = median delay of the clock tree at the registers, measured after the clock tree with tree.sh <run>
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); H=${SRC:-lay/rtl_host}; W=lay/host
P="rtl/hbf/hbf_pkg.sv rtl/hbf/hbf_mgt_pkg.sv"
h() { for f in $1; do echo -n "rtl/hbf/$f.sv "; done; }
# KV: more settings KEY=value for every run, for trials (with MORE="--tag name")
add() { local n=$1 ps=$2; shift 2; python3 lay/flow/lay.py add $n $ps $KV "$@" --src $H $FRESH $MORE; }
adapter() { local u=rtl/ucie/ucie_adapter
  add ucie_adapter_wrap 950 FILES="${u}_pkg.sv ${u}_tx.sv ${u}_rx.sv ${u}_sb.sv ${u}_lsm.sv $u.sv ${u}_wrap.sv" PARAMS="CNT_W 32" GATE=1 \
      HARD="435.456 86.4" IO_LATENCY=${LAT:-375} RAMS=$W/rams_adapter TOP_LAYER=M7 --prio ${PRIO:-85} --mem 1500; }
route() { add hbf_route 900 FILES="$P $(h "hbf_fifo hbf_tap hbf_adm_rt hbf_route_ord hbf_route_join hbf_route")" GATE=1 \
      HARD="627.264 45.36" IO_LATENCY=${LAT:-420} --prio ${PRIO:-80} --mem 1500; }
mgt() { add hbf_mgt 900 FILES="$P $(h "hbf_csr_pkg hbf_rr hbf_fifo hbf_way hbf_csr_job hbf_csr_regs hbf_csr_tmr hbf_csr hbf_therm hbf_log hbf_mgt")" \
      GATE=1 HARD="146.88 95.04" IO_LATENCY=${LAT:-205} RAMS=$W/rams_log TOP_LAYER=M7 QUICK_MEM=700 --prio ${PRIO:-85} --mem 1200; }
boot() { local e=rtl/hbf_ecc
  add hbf_boot 900 FILES="$P $e/bch_code_pkg.sv $e/bch_enc.sv $e/bch_dec_seq.sv $(h "hbf_fifo hbf_boot_pkg hbf_boot_io hbf_boot_tab hbf_boot")" \
      GATE=1 HARD="146.88 ${BOOT_H:-164.16}" IO_LATENCY=${LAT:-210} QUICK_MEM=800 --prio ${PRIO:-80} --mem 1400; }
sync() { add hbf_sync_all 900 FILES="$(h "hbf_sync hbf_sync_rst hbf_sync_iso hbf_sync_bus hbf_sync_req")tb/hbf_die/hbf_sync_all.sv" UTIL=45 IO_LATENCY=${LAT:-100} \
      TOP_LAYER=M7 --prio 85 --mem 700; }
# proof layouts: these stand flat in the strip (sbreg, fdi) or in hbf_dat (cmd), or on the other die (sbhost)
proof() { add $1 900 FILES="$2" GATE=1 UTIL=$3 IO_LATENCY=${LAT:-$4} TOP_LAYER=M7 --prio 75 --mem 700; }
sbreg()  { proof hbf_sbreg "$P $(h "hbf_csr_pkg hbf_sbreg_pkg hbf_sync_iso hbf_sbreg_mux hbf_sbreg")" 50 100; }
sbhost() { proof hbf_sbreg_host "$P $(h "hbf_csr_pkg hbf_sbreg_pkg hbf_sync_iso hbf_sbreg_mux hbf_sbreg_host")" 50 100; }
fdi()    { proof hbf_base_die_fdi "$(h "hbf_sync_iso hbf_base_die_fdi")" 40 40; }
cmd()    { proof hbf_cmd "$P $(h "hbf_fifo hbf_cmd")" 18 170; }
for n in ${@:-adapter route mgt boot sync sbreg sbhost fdi cmd}; do $n; done
