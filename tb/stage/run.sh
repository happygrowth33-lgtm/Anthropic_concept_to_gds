#!/bin/bash
# weight_stage alone.  tb/stage/run.sh [-r] [-f <weight_stage.sv>] [+plusargs]
#   -r   with the HBM4 controller and one pseudo-channel of the device model instead of the simple memory
#   -f   another version of the circuit; SEEDS="1 2 3" several runs; P="-GHA_W=15" parameters
set -e
cd "$(dirname "$0")/../.."
real=; file=rtl/weight_stage.sv
while getopts rf: o; do case $o in r) real=1;; f) file=$OPTARG;; *) exit 2;; esac; done
shift $((OPTIND - 1))
tag=ring${real:+_real}_$(echo "$file $P" | md5sum | cut -c1-8)
b=${BUILD_ROOT:-build}/$tag
src="$file tb/stage/tb_stage.sv"
[ -n "$real" ] && src="rtl/hbm/hbm_pkg.sv tb/hbm/hbm4_pkg.sv tb/hbm/hbm4_cfg_pkg.sv tb/hbm/hbm4_pc.sv tb/hbm/hbm4_phy.sv rtl/hbm/hbm_front.sv rtl/hbm/hbm_rows.sv rtl/hbm/hbm_cols.sv rtl/hbm/hbm_ret.sv rtl/hbm/hbm_ctrl.sv rtl/hbm/hbm_ctrl_ram.sv rtl/ram_1r1w.sv tb/stage/slice1.sv $src -DREAL"
if [ ! -x "$b/sim" ] || [ -n "$REBUILD" ]; then
    mkdir -p "$b"
    verilator --binary --timing --assert -O3 -Wno-fatal -Wno-lint -Wno-style -Wno-MULTIDRIVEN --top-module tb_stage -Mdir "$b" -o sim -j "${JOBS:-1}" -CFLAGS "-O1 -std=gnu++20 -fcoroutines" $P $src > "$b/build.log" 2>&1 || { tail -30 "$b/build.log"; exit 1; }
fi
for s in ${SEEDS:-1}; do echo "seed $s: $("$b/sim" +verilator+seed+$s "$@" | grep -v '^- ' | tail -${TAIL:-3})"; done
