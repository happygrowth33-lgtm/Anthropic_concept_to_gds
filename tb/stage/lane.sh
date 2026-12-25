#!/bin/bash
# hbf_rd_lane alone.  tb/stage/lane.sh <hbf_rd_lane.sv> [+plusargs]
set -e
cd "$(dirname "$0")/../.."
file=$1; shift
b=${BUILD_ROOT:-build}/lane_$(md5sum "$file" | cut -c1-8)
if [ ! -x "$b/sim" ]; then
    mkdir -p "$b"
    verilator --binary --timing --assert -O3 -Wno-fatal -Wno-lint -Wno-style --top-module tb_lane -Mdir "$b" -o sim -j "${JOBS:-1}" -CFLAGS "-O1 -std=gnu++20 -fcoroutines" $P "$file" rtl/ram_1r1w.sv tb/stage/tb_lane.sv > "$b/build.log" 2>&1 || { tail -30 "$b/build.log"; exit 1; }
fi
"$b/sim" "$@" | grep -v '^- '
