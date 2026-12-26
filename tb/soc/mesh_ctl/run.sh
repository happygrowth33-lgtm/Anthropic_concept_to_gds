#!/bin/bash
# The packet interface of the controller (pkt_if) at the network: one model of a node (tb/soc/mesh/tb_node.sv, words of 576 bits in the second plane), one of pkt_if, join.cpp.
#   tb/soc/mesh_ctl/run.sh ["seeds"] [name=value ...]        e.g.  run.sh "1 2 3" ops=1000 nx=2 ny=5 dx=500 dy=300
# Environment: BUILD folder for the programs; PKT_IF the file pkt_if.sv; NODE folder of a node model that is built already (as run.py mesh .. SD=576 SLICE=1024 leaves it); MD bits
# of the memory plane, which is idle here (64); JOBS for the compiler (1)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); root=$(cd "$here/../../.." && pwd); B=${BUILD:-$root/build/mesh_ctl}; P=${PKT_IF:-$root/rtl/soc/pkt_if.sv}; N=${NODE:-$B/node}; mkdir -p "$B"
V="verilator --cc --build -j ${JOBS:-1} --assert --no-timing -O3 --x-assign unique --x-initial unique --output-split 0 --output-split-cfuncs 5000 --timescale 1ps/1ps +define+SOC_CDC_RANDOM -Wno-fatal"
quiet() { "$@" > "$B/build.log" 2>&1 || { tail -20 "$B/build.log"; exit 1; }; }
O=(-MAKEFLAGS "OPT_FAST=-O1 OPT_SLOW=-O0 OPT_GLOBAL=-O1" -CFLAGS "-std=c++20 -DVL_USER_STOP")
R=$root/rtl/soc
[ -s "$N/Vtb_node__ALL.a" ] || quiet $V "${O[@]}" --top-module tb_node -GMD=${MD:-64} -GSD=576 -GSLICE=1024 --Mdir "$N" \
  "$R"/{soc_rec_pkg,mesh_pkg,soc_sync,link_hello,link_word,ss_port,own_port,mesh_router,mesh_node}.sv "$root/tb/soc/mesh/tb_node.sv"
[ "$B/pkt/Vpkt_if__ALL.a" -nt "$P" ] || quiet $V "${O[@]}" --top-module pkt_if -GSEND_LIMIT=20000 -GREAD_LIMIT=20000 --Mdir "$B/pkt" "$P"
I=$(verilator --getenv VERILATOR_ROOT)/include
quiet g++ -O1 -std=c++20 -DVL_USER_STOP -DVERILATOR=1 -DVM_COVERAGE=0 -DVM_SC=0 -DVM_TIMING=0 -DVM_TRACE=0 -DVM_TRACE_FST=0 -DVM_TRACE_VCD=0 -DVM_TRACE_SAIF=0 -DVM_VPI=0 \
  -I"$I" -I"$I/vltstd" -I"$N" -I"$B/pkt" -I"$root/tb/soc/mesh" "$here/join.cpp" "$N/Vtb_node__ALL.a" "$B/pkt/Vpkt_if__ALL.a" "$B/pkt/libverilated.a" -o "$B/join"
seeds=${1:-1 2 3}; shift || true; rc=0
for s in $seeds; do "$B/join" seed=$s "$@" || rc=1; done
exit $rc
