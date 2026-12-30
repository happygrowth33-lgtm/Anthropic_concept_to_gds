#!/bin/bash
# From the repository root, with the ORFS Yosys and Slang plugin on PATH.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
base=${LAY_HOME:-$PWD/build/lay}/runs/pe_group_fp4_asap7_1000_v2/results/asap7/pe_group_fp4/base/pe_group_fp4_typ.lib
dest=${1:?pass a new work directory}
mkdir "$dest"
dest=$(realpath "$dest")
for w in 5 8;do
  cat > "$dest/tile$w.ys" <<YS
plugin -i slang
read_liberty -lib $base
read_slang -D SYNTHESIS --keep-hierarchy --compat=vcs --ignore-assertions --top mac_tile_fp4_core --blackboxed-module pe_group_fp4 -G ROWS=32 -G XA_W=12 -G TAG_W=$w rtl/mac_tile_fp4.sv
proc
write_json $dest/tile$w.json
YS
  yosys -Q -T -s "$dest/tile$w.ys" >"$dest/tile$w.log" 2>&1
done
python3 "$here/project_outline.py" lay/npu/outl/mac_tile_fp4_core "$dest/mac_tile_fp4_core" "$dest/tile5.json"
cd "$dest"
python3 "$here/compare_tags.py" .
yosys -Q -T -s "$here/check.ys" > check.log 2>&1
grep -F 'SAT proof finished - no model found: SUCCESS!' check.log
mv step.json valid.json
python3 "$here/compare_tags.py" . --negative
if yosys -Q -T -s "$here/check.ys" > negative.log 2>&1;then
  echo 'The swapped-bit test should have failed.'
  exit 1
fi
grep -F 'SAT proof finished - model found: FAIL!' negative.log
mv step.json swapped.json
