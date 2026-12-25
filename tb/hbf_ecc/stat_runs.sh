#!/bin/bash
# The statistics runs behind results/ecc_stat.json, one simulation after the other, each of
# one million words (well under two minutes). Seeds 101, 102, ... in this order; then
#   python tb/hbf_ecc/strength.py
# compares them with theory and pools runs of the same kind into results/ecc_strength.json.
# Needs PATH, BUILD_ROOT and JOBS=1 as for tb/hbf_ecc/run.py; run from the repository root.
set -u
runs=(
  "w8a W=8" "w8b W=8" "w8c W=8" "w8d W=8" "w8e W=8" "w8f W=8"
  "w7a W=7" "w7b W=7" "w7m3 W=7 MW=3" "w6m2a W=6 MW=2" "w6m2b W=6 MW=2"
  "w9a W=9" "w9b W=9" "w10 W=10" "w12 W=12" "w20 W=20" "w21 W=21"
  "p2e3a MODE=1 P=2e-3" "p2e3b MODE=1 P=2e-3" "p3e3 MODE=1 P=3e-3" "p5e3 MODE=1 P=5e-3" "p1e2 MODE=1 P=1e-2"
)
rm -f results/ecc_stat.json
seed=100
for spec in "${runs[@]}"; do
  seed=$((seed + 1))
  set -- $spec
  name=$1; shift
  NAME=$name nice -n 10 python tb/hbf_ecc/run.py stat "$@" WORDS=1000000 SEED=$seed > /dev/null 2>&1 \
    || { echo "$name failed"; exit 1; }
  echo "$name done"
done
