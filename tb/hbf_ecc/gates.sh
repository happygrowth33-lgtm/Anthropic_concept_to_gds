#!/bin/bash
# The netlists of bch_enc and bch_dec after synthesis as plain Verilog, so that the second bench can
# run them in place of the RTL:
#   FLOW_ROOT=<runs of flow/run_orfs.sh> bash tb/hbf_ecc/gates.sh <new folder>
#   GATES=<new folder> python tb/hbf_ecc/run.py ind
# Cell functions come from the Liberty files. (flow/gates.sh does the same for blocks that are one
# file directly in rtl/.)
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$1"
out=$(cd "$1" && pwd)
for block in bch_enc bch_dec; do
  work=${FLOW_ROOT:-$root/build/flow}/${block}_asap7_1000
  docker run --rm --cpus 1 -v "$work:/work:ro" -v "$out:/out" "${ORFS_IMAGE:-openroad/orfs:latest}" bash -lc "
    cd /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM
    for f in asap7sc7p5t_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.lib.gz; do
      gunzip -c \$f > /tmp/\${f%.gz}
    done
    cp asap7sc7p5t_SEQ_RVT_TT_nldm_220123.lib /tmp/
    for f in /tmp/*.lib; do echo \"read_liberty -ignore_miss_func -overwrite \$f\"; done > /tmp/s.ys
    cat >> /tmp/s.ys <<EOF
read_verilog /work/results/asap7/$block/base/1_2_yosys.v
hierarchy -check -top $block
flatten
opt_clean -purge
write_verilog -noattr /out/$block.v
EOF
    /OpenROAD-flow-scripts/tools/install/yosys/bin/yosys -q /tmp/s.ys"
done
ls -l "$out"
