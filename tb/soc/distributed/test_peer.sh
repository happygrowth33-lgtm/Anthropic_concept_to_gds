#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
b="${BUILD_ROOT:-build}/peer"
mkdir -p "$b"
verilator --binary -j "${JOBS:-2}" --Mdir "$b" --timing -CFLAGS "-std=gnu++20 -fcoroutines" --assert --timescale 1ns/1ps -Wno-fatal -DASSERTION_ON \
  rtl/ram_1r1w.sv rtl/ucie/ucie_adapter{_pkg,_tx,_rx,_sb,_lsm,,_wrap}.sv \
  tb/ucie/adapter/{link_rules,rdi_model,d2d_adapter}.sv rtl/soc/bridge*.sv \
  tb/soc/distributed/{peer,tb_peer}.sv --top tb_peer > "$b/build.log" 2>&1
"$b/Vtb_peer" +verilator+rand+reset+2 +verilator+seed+1
"$b/Vtb_peer" +verilator+rand+reset+2 +verilator+seed+2 +bridge_errors=12000000
