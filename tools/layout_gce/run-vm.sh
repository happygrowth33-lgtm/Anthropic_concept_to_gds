#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
case "$1" in route|check) mode=$1;; *) exit 2;; esac
case "$2" in attn_group|hbm_ctrl_ram) blocks=("$2");; both) blocks=(attn_group hbm_ctrl_ram);; *) exit 2;; esac
exec 9>"$HOME/.openroad-asap7.lock"
flock -n 9 || { echo 'An ASAP7 worker is already active'; exit 4; }
sha256sum --quiet --check INPUTS.sha256
python3 runtime.py
mkdir -p results
for block in "${blocks[@]}"; do
  mkdir -p "results/$block"
  bash worker.sh "$block" check 2>&1 | tee "results/$block/check.log"
  grep -q "^LAYOUT_CHECKED $block " "results/$block/check.log"
done
[[ "$mode" == check ]] && exit 0
for block in "${blocks[@]}"; do
  echo "Routing $block at $(date -u)"
  bash worker.sh "$block" route 2>&1 | tee "results/$block/route.log"
  test -s "results/$block/5_2_route.odb"
  grep -q "^LAYOUT_CHECKPOINT $block " "results/$block/route.log"
done
