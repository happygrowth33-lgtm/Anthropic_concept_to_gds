#!/bin/bash
# run_tile.sh <build folder> [ROWS] [SEED] [segments]: the fast tile beside the circuit, every output in every cycle
set -e
here=$(cd "$(dirname "$0")" && pwd); root=$here/../../..; b=$1; rows=${2:-16}; seed=${3:-1}
mkdir -p $b
sed 's/\bmac_tile_fp4_core\b/mac_tile_fp4_rtl/g' $root/rtl/mac_tile_fp4.sv > $b/mac_tile_fp4_rtl.sv
printf '`verilator_config\nno_inline -module "pe_row_fp4"\nno_inline -module "pe_group_fp4"\n' > $b/s.vlt
[ -x $b/tb_tile_$rows ] || { verilator --binary --assert -j 1 -Wno-fatal -Wno-WIDTH --top-module tb_tile -GROWS=$rows --Mdir $b/o_$rows -o tb_tile -CFLAGS "-fcoroutines -O3 -march=native" -MAKEFLAGS "OPT_FAST=-O1 OPT_SLOW=-O0" \
    $b/s.vlt $root/rtl/ram_1r1w.sv $root/rtl/pe_row_fp4.sv $root/rtl/pe_group_fp4.sv $b/mac_tile_fp4_rtl.sv $here/tile_fast.sv $here/tb_tile.sv $here/tile_fast.cpp; mv $b/o_$rows/tb_tile $b/tb_tile_$rows; }
$b/tb_tile_$rows +verilator+seed+$seed +segs=${4:-400}
