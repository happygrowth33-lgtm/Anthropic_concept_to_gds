#!/bin/bash
# Copy of the adapter's sources whose bench gives the adapter the parameters of the layout (32-bit counters); the times of the sideband
# come from the command line of run.py. For gate_test.py --src and for the same tests on the RTL.   ucie_src.sh <folder> [gates]
# gates: the bench damages words in the 16 memories of the netlist, 127 bits each, instead of the one memory of the RTL
set -e
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); T=$1; [ -n "$T" ] || exit 1
rm -rf "$T"; mkdir -p "$T/rtl" "$T/tb" "$T/results"
cp -r rtl/ucie $S/ucie_repo/rtl/ram_1r1w.sv "$T/rtl/"; cp -r $S/ucie_repo/tb/ucie "$T/tb/"; [ -d $S/ucie_repo/tb/link ] && cp -r $S/ucie_repo/tb/link "$T/tb/"
python3 - "$T/tb/ucie/adapter/tb_ucie_adapter.sv" $2 <<'PY'
import re, sys
p = sys.argv[1]; t = open(p).read()
def sub(a, b):
    global t
    assert t.count(a) == 1, (t.count(a), a); t = t.replace(a, b)
sub(".NUM_IN_CRC(NUM != 0)\n", ".NUM_IN_CRC(NUM != 0), .CNT_W(32)\n")
i = t.index(") u_dut ("); j = t.index(".*);", i)
t = t[:i] + re.sub(r"\(count\[(\d)\]\)", r"(cnt[\1])", t[i:j]) + t[j:]
sub("    ucie_adapter_wrap #(\n", "    logic [9:0][31:0] cnt;\n    always_comb for (int i = 0; i < 10; i++) count[i] = 48'(cnt[i]);\n    ucie_adapter_wrap #(\n")
if "gates" in sys.argv[2:]:
    sub("for (int i = 0; i < (1 << RETRY_LG); i++) u_dut.u_retry.mem[i][mem_bit] = !u_dut.u_retry.mem[i][mem_bit];",
        "case (mem_bit / 127)\n" + "".join(f"            {c}: for (int i = 0; i < (1 << RETRY_LG); i++) {m}[i][mem_bit % 127] = !{m}[i][mem_bit % 127];\n"
        for c in range(16) for m in [f"u_dut.u_gl.\\u_retry.m.col[{c}].u_ram .u.mem"]) + "            default: ;\n        endcase")
open(p, "w").write(t)
PY
