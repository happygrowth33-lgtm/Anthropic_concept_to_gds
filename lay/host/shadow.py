#!/usr/bin/env python3
"""A finished netlist in the shadow of its RTL: shadow.py <run> <out.sv>

The netlist of the run (gates/<block>_gl.v.gz) is bound into every instance of the module <block> of a test bench, gets the same inputs,
and all outputs are compared at every falling edge of clk. Any test of the block or of something around it then tests the netlist as well:
SHADOW=<out.sv> python tb/hbf_csr/run.py ... (runners that know it add the file and let all registers start at 0).
The flip-flops of the library keep the inverted value, so those of the netlist start at 1. Memories get the behaviour of ram_1r1w,
clock gates that of a latch and an AND. An asynchronous reset is seen as an edge or at a tick of the own, gated clock only: a bench that starts
in the reset gives neither, so the netlist gets an edge at the first falling clock (found by `write`).
A netlist has the parameters it was laid out with: the bench has to use the same."""
import gzip
import re
import sys
from pathlib import Path

run, out = Path(sys.argv[1]), Path(sys.argv[2])
block = re.match(r"(.+?)_asap7_", run.name)[1]
net = gzip.open(run / f"gates/{block}_gl.v.gz", "rt").read()
ports = [(d, int(hi or 0) + 1, n) for d, hi, n in re.findall(r"^  (input|output) (?:\[(\d+):0\] )?(\S+) ?;", net[:net.index("\n  wire \\") if "\n  wire \\" in net else None], re.M)]
assert ports and any(n == "clk" for _, _, n in ports)
net, n_reg = re.subn(r"^  reg ((?:\[\d+:\d+\] )?)(\\\S+ |\w+) ?;", r"  reg \1\2 = '1;", net, flags=re.M)
rams = ""
for name, words, bits in sorted(set(re.findall(r"^  (ram2p_(\d+)x(\d+))\b", net, re.M))):
    a = (int(words) - 1).bit_length()
    rams += (f"module {name} (input wire clk, we, re, input wire [{a-1}:0] waddr, raddr, input wire [{int(bits)-1}:0] wdata, output logic [{int(bits)-1}:0] rdata);\n"
             f"    logic [{int(bits)-1}:0] mem [{words}];\n    always_ff @(posedge clk) begin if (we) mem[waddr] <= wdata; if (re) rdata <= mem[raddr]; end\nendmodule\n")
for name in sorted(set(re.findall(r"^  (ICGx\w+) ", net, re.M))):
    rams += (f"module {name} (input wire CLK, ENA, SE, output wire GCLK);\n    logic on;\n    always_latch if (!CLK) on = ENA || SE;\n"
             "    assign GCLK = CLK && on;\nendmodule\n")
outs = [(w, n) for d, w, n in ports if d == "output"]
resets = [n for d, w, n in ports if d == "input" and w == 1 and re.fullmatch(r"(a|po)?rst_n|por_n", n)]
nl = "\n"
out.write_text(f"""// made by lay/host/shadow.py from {run.name}
/* verilator lint_off MULTITOP */
module {block}_shadow (
{("," + nl).join(f"    input wire [{w-1}:0] {n}" for _, w, n in ports)}
);
{nl.join(f"    wire [{w-1}:0] g_{n};" for w, n in outs)}
    logic first = 1'b1;
    always @(negedge clk) first <= 1'b0;
    {block}_gl u_gl ({", ".join(f".{n}({'g_' if d == 'output' else ''}{n}{' || first' if n in resets else ''})" for d, _, n in ports)});
    int cycles = 0, bad = 0;
    always @(negedge clk) begin
        cycles++;
{nl.join(f'''        if (cycles > 4 && g_{n} !== {n}) begin bad++; if (bad < 20) $display("%0t SHADOW {block}: {n} is %h in the netlist, %h in the RTL", $time, g_{n}, {n}); end''' for w, n in outs)}
        if (bad > 0) $fatal(1, "netlist and RTL differ");
    end
    final $display("SHADOW {block}: {len(outs)} outputs, {sum(w for w, _ in outs)} bits compared in %0d cycles, %0d differences", cycles, bad);
endmodule
bind {block} {block}_shadow u_shadow ({", ".join(f".{n}({n})" for _, _, n in ports)});
{rams}
""" + net)
print(f"{block}: {len(ports)} ports, {n_reg} registers")
