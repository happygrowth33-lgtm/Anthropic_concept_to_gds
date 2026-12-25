#!/bin/bash
# hbf_rd_lane alone.  tb/stage/lane.sh <hbf_rd_lane.sv> [+plusargs]        the cases stand in tb_lane.sv
#   Next to it stand its parts, hbf_rd_lane_*.sv and npu_ramfifo.sv, if it has been cut into macros.
#   SEEDS="1 2 3" several runs; P="-GLATER_LG=3" parameters. Ends with 1 if a run did not end with ok.
cd "$(dirname "$0")/../.." || exit 2
file=$1; shift
parts=$(ls "${file%.sv}"_*.sv "$(dirname "$file")/npu_ramfifo.sv" 2>/dev/null)
b=${BUILD_ROOT:-build}/lane_$(cat "$file" $parts tb/stage/tb_lane.sv <(echo "$P") | md5sum | cut -c1-8)
if [ ! -x "$b/sim" ]; then
    mkdir -p "$b"
    verilator --binary --timing --assert -O3 -Wno-fatal -Wno-lint -Wno-style --top-module tb_lane -Mdir "$b" -o sim -j "${JOBS:-1}" -CFLAGS "-O1 -std=gnu++20 -fcoroutines" $P "$file" $parts rtl/ram_1r1w.sv tb/stage/tb_lane.sv > "$b/build.log" 2>&1 || { tail -30 "$b/build.log"; exit 2; }
fi
bad=0
for s in ${SEEDS:-1}; do
    "$b/sim" +verilator+seed+$s "$@" | grep -v '^- ' | tee "$b/run.log"
    grep -q '^RESULT.*: ok,' "$b/run.log" || bad=1
done
exit $bad
