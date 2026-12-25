#!/bin/bash
# Tests of the macros of the die, RTL or finished netlist (lay/runs/<run>/gates/<block>_gl.v.gz).
#   run.sh chain [<hbf_die_pins_gl.v.gz>]     hbf_die_chain, built of the macros hbf_die_pins, against hbf_pins. Four macros one below the
#                                             other as on the die; with a netlist only one per channel, because two take minutes to compile
#   run.sh band <hbf_die_band_gl.v.gz>|rtl|fault    the band, ODD=1 for the odd one
#   run.sh aon <hbf_die_aon_gl.v.gz>|rtl|fault    the always-on part against its netlist; rtl, fault: proof of the bench itself
set -euo pipefail
S=$S; root=$(cd "$(dirname "$0")/../.." && pwd); export PATH=$S/eda/bin:$PATH; R=$root/rtl/hbf
what=$1; gl=${2:-}; b=${BUILD_ROOT:-$S/build/lay_die}/$what${gl:+_$(basename "$gl" _gl.v.gz)}; mkdir -p "$b"; def=(--assert)
case $what in
chain) src=("$R"/hbf_{fifo,pins,die_chain}.sv); def+=(-GSTAGES=${STAGES:-$([ -n "$gl" ] && echo 1 || echo 4)})
       if [ -n "$gl" ]; then gunzip -c "$gl" > "$b/gl.v"; src+=("$b/gl.v"); def+=(-DGATES); else src+=("$R/hbf_die_pins.sv"); fi ;;
aon)   src=("$R"/hbf_{pkg,csr_pkg,sbreg_pkg,die_pkg,sync,sync_rst,rst,aon,die_aon}.sv)
       if [ -f "$gl" ]; then gunzip -c "$gl" > "$b/gl.v"
       else sed "s/^module hbf_die_aon/module hbf_die_aon_gl/$([ "$gl" = fault ] && echo '; s/T_ANSWER   = 400/T_ANSWER = 401/')" "$R/hbf_die_aon.sv" > "$b/gl.v"; fi
       src+=("$b/gl.v") ;;
band)  src=("$R"/hbf_{pkg,csr_pkg,sbreg_pkg,die_pkg,die_band}.sv); def+=(-GODD=${ODD:-0})
       if [ -f "$gl" ]; then gunzip -c "$gl" > "$b/gl.v"
       else sed "s/^module hbf_die_band/module hbf_die_band_gl/; s/parameter int ODD = 0/parameter int ODD = ${ODD:-0}/$([ "$gl" = fault ] && echo '; s/s_pl_data = p_pl_data;/s_pl_data = {p_pl_data[1], p_pl_data[0][2047:2], p_pl_data[0][0], p_pl_data[0][1]};/')" "$R/hbf_die_band.sv" > "$b/gl.v"; fi
       src+=("$b/gl.v") ;;
esac
# Clock gates are still cells of the kit in the netlist: a latch and an AND, as in flow/gate_test.py.
if [ -f "$b/gl.v" ]; then
  for c in $(grep -oE "^ *ICG\w+ " "$b/gl.v" | sort -u); do
    echo "module $c (input wire CLK, input wire ENA, input wire SE, output wire GCLK); logic q; always_latch if (!CLK) q = ENA | SE; assign GCLK = CLK & q; endmodule"
  done >> "$b/gl.v"
fi
verilator --binary --timing -j 1 -O3 -CFLAGS "-O1 -std=c++20 -fcoroutines" -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTITOP -Wno-SYNCASYNCNET \
  --x-assign unique --x-initial unique ${def[@]+"${def[@]}"} --top-module tb_$what --Mdir "$b" "${src[@]}" "$root/tb/hbf_die_parts/tb_$what.sv" > "$b/build.log" 2>&1 || { grep -A6 "%Error" "$b/build.log" | head -20; exit 1; }
for s in ${SEEDS:-1 2}; do "$b/Vtb_$what" +verilator+seed+$s +verilator+rand+reset+2 ${ARGS:-} | grep -v "^- "; done
