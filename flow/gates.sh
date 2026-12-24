#!/bin/bash
# Turn a finished run into a module <block>_gates that the simulator can use.
#   flow/gates.sh <block> <asap7|gt3|gt2n> <clock ps> [netlist, default 6_final.v]
# Cell functions come from the Liberty files; the result is one flat module.
set -euo pipefail
block=$1 node=$2 ps=$3 net=${4:-6_final.v}
root=$(cd "$(dirname "$0")/.." && pwd)
work=${FLOW_ROOT:-$root/build/flow}/${block}_${node}_${ps}
out=$work/gates
mkdir -p "$out"
case $node in
  asap7) libs='lib/NLDM/asap7sc7p5t_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz lib/NLDM/asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.lib.gz lib/NLDM/asap7sc7p5t_SEQ_RVT_TT_nldm_220123.lib' ;;
  gt3)   libs='/proj/flow/platforms/gt3/lib/*.lib' ;;
  gt2n)  libs='lib/gt2_6t_*_tt_0p7v25c.lib' ;;
esac
docker run --rm -v "$root:/proj:ro" -v "$work:/work" "${ORFS_IMAGE:-openroad/orfs:latest}" bash -lc "
  cd /OpenROAD-flow-scripts/flow/platforms/$node 2>/dev/null || cd /tmp
  for f in $libs; do case \$f in *.gz) gunzip -c \$f > /tmp/\$(basename \$f .gz);; *) cp \$f /tmp/;; esac; done
  for f in /tmp/*.lib; do echo \"read_liberty -ignore_miss_func -overwrite \$f\"; done > /tmp/s.ys
  cat >> /tmp/s.ys <<EOF
read_verilog /work/results/$node/$block/base/$net
hierarchy -top $block
flatten
opt_clean -purge
rename $block ${block}_gl
write_verilog -noattr /work/gates/gl.v
EOF
  /OpenROAD-flow-scripts/tools/install/yosys/bin/yosys -q /tmp/s.ys"
python3 - "$root/rtl/$block.sv" "$out/gl.v" "$out/${block}_gates.v" "$block" <<'E2'
import re, sys
rtl, net, out, block = sys.argv[1:]
head = re.search(r"module %s\b.*?\n\);" % block, open(rtl).read(), re.S).group(0)
head = head.replace("module %s " % block, "module %s_gates " % block, 1)
open(out, "w").write("%s\n    %s_gl u_gl (.*);\nendmodule\n\n" % (head, block) + open(net).read())
E2
rm "$out/gl.v"
echo "$out"
