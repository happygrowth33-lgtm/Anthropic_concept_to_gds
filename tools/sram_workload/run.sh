#!/usr/bin/env bash
# Run in the repository root with the project's Python/cocotb/Verilator environment.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 JOBS=${JOBS:-1}
export SIM_OPT=-O1 MAKEFLAGS='OPT_FAST=-O1 OPT_SLOW=-O0 OPT_GLOBAL=-O1'
scratch=$(realpath -m "${1:?supply a new directory for generated simulation files}")
python3 tools/sram_workload/prepare.py "$scratch"
mkdir -p "$scratch/logs"
run() (
    tag=$1
    shift
    export BUILD_ROOT="$scratch/out/${tag%%-*}"
    mkdir -p "$BUILD_ROOT"
    if [[ "$tag" == one-* ]]; then cd "$scratch/single"; else cd "$scratch/work"; fi
    echo "$tag"
    "$@" > "$scratch/logs/$tag.log" 2>&1
)
rd_cases=$(jq -r '.hbf_rd_core.read | split(" ")[0] | ltrimstr("CASE=")' flow/plan/sims.json)
wr_cases=$(jq -r '.hbf_dat.read | split("CASE=")[1]' flow/plan/sims.json)
run engine-m4 env MODEL=m4 ROUTE=even python3 tb/engine/run.py speed
run engine-v41f env REUSE=1 MODEL=v41f ROUTE=zipf1 python3 tb/engine/run.py speed
run rd-tests env CASE="$rd_cases" python3 tb/hbf/run.py read PL_LG=7
run rd-throughput env KEEP=1 CASE='throttle_light|throttle_severe|anything' python3 tb/hbf/run.py read PL_LG=7
wr_params=(PL_LG=7 BLK_LG=10 LB_W=6 DAT=1)
run wr-rate python3 tb/hbf_wr/run.py rate "${wr_params[@]}"
run wr-tests env KEEP=1 python3 tb/hbf_wr/run.py write "${wr_params[@]}" CASE="$wr_cases"
run wr-stress env KEEP=1 python3 tb/hbf_wr/run.py write "${wr_params[@]}" 'CASE=storm_reads|storm_faults'
run attn-perf python3 tb/attn/run.py perf ROWS=128 BANK_LG=6 NR=64
patterns=gap_0.235,gap_0.45,gap_0.235_blocks,gap_0.45_blocks
for prefix in hbm one; do
    run "$prefix-trace" env ONLY="$patterns" python3 tb/hbm/run.py eff N_PC=8 RATE=9375
    run "$prefix-controls" env NOBUILD=1 python3 tb/hbm/run.py ctrl N_PC=8 RATE=9375
done
soak() {
    run "$1" env NOBUILD=1 US=200 SEED=123 python3 tb/hbm/run.py soak N_PC=8 RATE="$2" PRESET="$3"
}
for rate in 11000 9375 9600 8000; do
    for preset in 2 0 1; do soak "hbm-burst-$rate-$preset" "$rate" "$preset"; done
done
run hbm-fasttrace env NOBUILD=1 ONLY="$patterns" python3 tb/hbm/run.py eff N_PC=8 RATE=11000 PRESET=2
run hbm-ccdltrace env NOBUILD=1 ONLY="$patterns" python3 tb/hbm/run.py eff N_PC=8 RATE=9375 PRESET=1
soak one-default 9375 0
for pair in 8000-0 8000-1 8000-2 9600-0 11000-0; do soak "one-verify-$pair" "${pair%-*}" "${pair#*-}"; done
# Negative control. Only the assertion about an actual port collision counts.
if soak one-soak 11000 2; then
    echo "Re-evaluate the high-rate counterexample, it did not reproduce" >&2
    exit 1
fi
grep -F 'simultaneous read/write in tb_hbm.u_dut.g_lane' "$scratch/logs/one-soak.log"
