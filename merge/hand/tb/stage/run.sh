#!/bin/bash
# weight_stage alone.  tb/stage/run.sh [-r] [-f <weight_stage.sv>] [+plusargs]        the plusargs stand in tb_stage.sv
#   -r   with the HBM4 controller and one pseudo-channel of the device model instead of the simple memory
#   -f   another version of the circuit, with its parts weight_stage_*.sv, npu_ramfifo.sv and engine/eng_fifo.sv beside it if it has been cut into macros; SEEDS="1 2 3" several runs; P="-GHA_W=15" parameters
# The program is built anew when a source or P has changed. Ends with 1 if a run did not end with ok.
#   the last word of a group waits at a closed write port while the group is fetched:
#        P="-GHA_W=6 -GPART_LG=2 -GFIFO_LG=4" tb/stage/run.sh +shape=4 +close_pm=0 +late=20 +hold=20
#   the same for a group that goes to tile A as well:             ... +shape=4 +close_pm=0 +early=1 +lots=2 +hold=60
set -e
cd "$(dirname "$0")/../.."
real=; file=rtl/weight_stage.sv
while getopts rf: o; do case $o in r) real=1;; f) file=$OPTARG;; *) exit 2;; esac; done
shift $((OPTIND - 1))
d=$(dirname "$file"); src="$(ls "$d/engine/eng_fifo.sv" "$d/npu_ramfifo.sv" "${file%.sv}"_*.sv 2>/dev/null | tr '\n' ' ') $file tb/stage/tb_stage.sv"
[ -n "$real" ] && src="rtl/hbm/hbm_pkg.sv tb/hbm/hbm4_pkg.sv tb/hbm/hbm4_cfg_pkg.sv tb/hbm/hbm4_pc.sv tb/hbm/hbm4_phy.sv rtl/hbm/hbm_front.sv rtl/hbm/hbm_rows.sv rtl/hbm/hbm_cols.sv rtl/hbm/hbm_ret.sv rtl/hbm/hbm_ctrl.sv rtl/hbm/hbm_ctrl_ram.sv rtl/ram_1r1w.sv tb/stage/slice1.sv $src"
opt="$P${real:+ -DREAL}"
grep -q tk_tag "$file" && opt="$opt -DNAMED"
b=${BUILD_ROOT:-build}/ring${real:+_real}_$( (cat $src; echo "$opt") | md5sum | cut -c1-8)
if [ ! -x "$b/sim" ]; then
    mkdir -p "$b"
    verilator --binary --timing --assert -O3 -Wno-fatal -Wno-lint -Wno-style -Wno-MULTIDRIVEN --top-module tb_stage -Mdir "$b" -o sim -j "${JOBS:-1}" -CFLAGS "-O1 -std=gnu++20 -fcoroutines" $opt $src > "$b/build.log" 2>&1 || { tail -30 "$b/build.log"; exit 1; }
fi
bad=0
for s in ${SEEDS:-1}; do
    out=$("$b/sim" +verilator+seed+$s "$@" | grep -v '^- ' | tail -${TAIL:-3}) || true
    echo "seed $s: $out"
    grep -q '^RESULT ok:' <<< "$out" || bad=1
done
exit $bad
