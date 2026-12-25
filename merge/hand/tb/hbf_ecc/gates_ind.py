#!/usr/bin/env python3
"""The finished netlist of hbf_ecc_dec in the place of bch_dec.sv and bch_enc.sv, for tb_power.sv (power_layout.py calls this).

  python3 tb/hbf_ecc/gates_ind.py <run folder> <output folder> [<number of a gate to invert>]

bch_dec.v is a module bch_dec with the ports of the RTL that holds only hbf_ecc_dec_gl, then the netlist and a model of the
clock gates (a latch and an AND); bch_enc.v is the encoder's RTL with the same tag width. The bench starts with the reset low:
that is no edge, and a register "posedge clk or negedge rst" behind a shut clock gate would keep what no chip has. So the
netlist's reset is held high until the first clock; from then on it is the bench's own, without any delay. With a number, that
gate of the netlist (counted over all gates with an operator) is inverted: the bench must see it.
"""
import gzip
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
run, out = Path(sys.argv[1]), Path(sys.argv[2])
fault = int(sys.argv[3]) if len(sys.argv) > 3 else None
TAG_W = 7                                                       # the layouts are made with 7 tag bits

net = gzip.open(run / "gates/hbf_ecc_dec_gl.v.gz", "rt").read()
if fault is not None:
    lines = net.splitlines()
    at = [i for i, l in enumerate(lines) if re.match(r"\s*assign (\\\S+ |\w+) = .*[&|^~].*;$", l)]
    i = at[fault % len(at)]
    a, b = lines[i].split(" = ", 1)
    lines[i] = f"{a} = ~({b.rstrip().rstrip(';')});"
    print(f"gate {fault % len(at)} of {len(at)} inverted: {lines[i].strip()[:150]}")
    net = "\n".join(lines) + "\n"
icg = "".join(f"""module {n} (input wire CLK, input wire ENA, input wire SE, output wire GCLK);
    logic q;
    always_latch if (!CLK) q = ENA | SE;
    assign GCLK = CLK & q;
endmodule
""" for n in sorted(set(re.findall(r"^\s*(ICG\w+) ", net, re.M))))
out.mkdir(parents=True, exist_ok=True)
(out / "bch_dec.v").write_text(f"""module bch_dec (
    input  wire          clk, rst_n, i_valid,
    input  wire  [{TAG_W-1}:0]   i_tag,
    input  wire  [575:0] i_code,
    output wire          o_valid,
    output wire  [{TAG_W-1}:0]   o_tag,
    output wire  [511:0] o_data,
    output wire  [2:0]   o_ncorr,
    output wire          o_uecc, o_erased
);
    logic started = 1'b0;
    always_ff @(posedge clk) started <= 1'b1;
    wire  rst_g = rst_n | ~started;
    hbf_ecc_dec_gl u_gl (.clk, .rst_n(rst_g), .v(i_valid), .tag(i_tag), .code(i_code), .o_v(o_valid), .o_tag, .o_data,
                         .o_ncorr, .o_uecc, .o_erased);
endmodule
{icg}{net}""")
enc = (ROOT / "rtl/hbf_ecc/bch_enc.sv").read_text()
assert enc.count("parameter int TAG_W = 8") == 1
(out / "bch_enc.v").write_text(enc.replace("parameter int TAG_W = 8", f"parameter int TAG_W = {TAG_W}"))
gates = len(re.findall(r"^\s*ICG", net, re.M))
print(f"{out}: netlist of {run.name}, {net.count(chr(10))} lines, {gates} clock gates")
