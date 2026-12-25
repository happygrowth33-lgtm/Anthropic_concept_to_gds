#!/bin/bash
# Turn a synthesised unit back into a module of the same name and ports that the simulator can use.
#   FLOW_ROOT=<folder of the runs> tb/vec/gates.sh <top> [clock ps]        PARAMS="K 32" as in the run
#   GATES=<file printed here>[:<file> ...] python tb/vec/run.py <kind> [the same parameters]
# The cell functions come from the Liberty files; the result is one flat module in a shell with the
# parameters and ports of the RTL. The parameters have to be those of the synthesis.
set -euo pipefail
block=$1 ps=${2:-1000}
root=$(cd "$(dirname "$0")/../.." && pwd)
work=${FLOW_ROOT:-$root/build/flow}/${block}_asap7_${ps}${PARAMS:+_${PARAMS// /}}
out=$work/gates
mkdir -p "$out"
docker run --rm --cpus 1 -v "$work:/work" "${ORFS_IMAGE:-openroad/orfs:latest}" bash -lc "
  cd /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM
  for f in asap7sc7p5t_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.lib.gz; do gunzip -c \$f > /tmp/\$(basename \$f .gz); done
  cp asap7sc7p5t_SEQ_RVT_TT_nldm_220123.lib /tmp/
  for f in /tmp/*.lib; do echo \"read_liberty -ignore_miss_func -overwrite \$f\"; done > /tmp/s.ys
  cat >> /tmp/s.ys <<EOT
read_verilog /work/results/asap7/$block/base/1_2_yosys.v
hierarchy -check -top $block
flatten
opt_clean -purge
rename $block ${block}_gl
write_verilog -noattr /work/gates/gl.v
EOT
  /OpenROAD-flow-scripts/tools/install/yosys/bin/yosys -q /tmp/s.ys"
python3 - "$root/rtl/vec/$block.sv" "$out/gl.v" "$out/$block.v" "$block" <<'EOT'
import re
import sys
rtl, net, out, block = sys.argv[1:]
head = re.search(r"^module %s\b.*?^\);" % block, open(rtl).read(), re.S | re.M).group(0)
ports = re.findall(r"^\s*(?:input|output)\b.*?(\w+)\s*(?:,|$)", re.sub(r"//.*", "", head.split(") (", 1)[1]), re.M)
text = open(net).read()
missing = [p for p in ports if not re.search(r"^\s*(?:input|output)\b.*\b%s;" % p, text, re.M)]
assert ports and not missing, f"ports without a counterpart in the netlist: {missing}"
with open(out, "w") as f:
    f.write("/* verilator lint_off WIDTHTRUNC */\n/* verilator lint_off WIDTHEXPAND */\n/* verilator lint_off UNDRIVEN */\n")
    f.write("%s\n    %s_gl u_gl (%s);\nendmodule\n\n" % (head, block, ", ".join(f".{p}({p})" for p in ports)) + text)
EOT
rm "$out/gl.v"
echo "$out/$block.v"
