#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
b="${BUILD_ROOT:-build}/peer"
phy=(tb/ucie/adapter/rdi_model.sv)
case "${PHY:-model}" in
  model) ;;
  real)
    b="${b}_phy"
    phy=(rtl/ucie/ucie_{phy_pkg,logphy_tx,logphy_rx,logphy_align,logphy_ltsm,sideband_tx,sideband_rx,logphy}.sv
         tb/ucie/lane_model.sv tb/ucie/phy/rdi_phy.sv)
    ;;
  *) echo 'Set PHY to model or real' >&2; exit 2 ;;
esac
mkdir -p "$b"
verilator --binary -j "${JOBS:-2}" --Mdir "$b" --timing -CFLAGS "-std=gnu++20 -fcoroutines" --assert --timescale 1ns/1ps -Wno-fatal -DASSERTION_ON \
  rtl/ram_1r1w.sv rtl/ucie/ucie_adapter{_pkg,_tx,_rx,_sb,_lsm,,_wrap}.sv \
  "${phy[@]}" tb/ucie/adapter/{link_rules,d2d_adapter}.sv rtl/soc/bridge*.sv \
  tb/soc/distributed/{peer,tb_peer}.sv --top tb_peer > "$b/build.log" 2>&1
"$b/Vtb_peer" +verilator+rand+reset+2 +verilator+seed+1
"$b/Vtb_peer" +verilator+rand+reset+2 +verilator+seed+2 +bridge_errors=12000000
